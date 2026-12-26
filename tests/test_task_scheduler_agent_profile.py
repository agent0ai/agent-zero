import asyncio
import json
from types import SimpleNamespace

import pytest

from agent import AgentConfig, AgentContext
from helpers import task_scheduler as scheduler, tool_policy
from helpers.errors import RepairableException
from plugins._scheduler.helpers import scheduler_handler
from test_task_scheduler_recovery import runtime

CODE_EXECUTION_ID = "plugin:_code_execution:code_execution_tool"
CREATE_ACTIONS = {
    "create_scheduled_task": {"schedule": "0 9 * * *"},
    "create_adhoc_task": {},
    "create_planned_task": {"plan": ["2099-01-01T10:01:00"]},
}


@pytest.fixture
def scheduler_tool(runtime, monkeypatch):
    def initialize_agent(override_settings=None):
        return AgentConfig(mcp_servers="", profile=(override_settings or {}).get("agent_profile", "agent0"))

    def get_policy(agent):
        blocked = [CODE_EXECUTION_ID] if agent.config.profile == "restricted" else []
        return tool_policy.normalize_policy({"mode": "custom", "blocked": blocked})

    monkeypatch.setattr(scheduler, "initialize_agent", initialize_agent)
    monkeypatch.setattr(tool_policy, "get_policy", get_policy)

    def run(action, profile="restricted", **args):
        context = AgentContext(initialize_agent({"agent_profile": profile}))
        tool = scheduler_handler.SchedulerTool(
            agent=context.agent0, name="scheduler", method=None,
            args={"action": action, **args}, message="", loop_data=None,
        )
        response = asyncio.run(tool.execute(action=action, **args))
        return context, response.message

    return SimpleNamespace(engine=runtime.engine, run=run)


def check_code_execution(agent):
    tool_policy.ensure_tool_allowed(
        agent, "code_execution_tool", canonical_id=CODE_EXECUTION_ID, action="terminal"
    )


@pytest.mark.parametrize("action", CREATE_ACTIONS)
def test_dedicated_task_keeps_its_creators_tool_policy(scheduler_tool, action):
    scheduler_tool.run(action, name="sync", prompt="Run it", **CREATE_ACTIONS[action])
    task = scheduler_tool.engine.get_task_by_name("sync")
    # The chat is rebuilt from the saved task when it is missing.
    AgentContext.remove(task.context_id)
    asyncio.run(scheduler_tool.engine.reload())
    task = scheduler_tool.engine.get_task_by_uuid(task.uuid)
    context = asyncio.run(scheduler_tool.engine._get_chat_context(task))
    assert task.is_dedicated()
    assert context.agent0.config.profile == "restricted"
    with pytest.raises(RepairableException):
        check_code_execution(context.agent0)


@pytest.mark.parametrize("recorded, expected", [(None, "restricted"), ("developer", "developer")])
def test_moving_a_task_to_a_dedicated_chat_keeps_a_profile(scheduler_tool, recorded, expected):
    task = scheduler.AdHocTask(name="shared", system_prompt="", prompt="Run it", context_id="shared-chat")
    task.agent_profile = recorded
    asyncio.run(scheduler_tool.engine.add_task(task))
    _, message = scheduler_tool.run("update_task", uuid=task.uuid, dedicated_context=True)
    assert json.loads(message)["dedicated_context"] is True
    task = scheduler_tool.engine.get_task_by_uuid(task.uuid)
    context = asyncio.run(scheduler_tool.engine._get_chat_context(task))
    assert context.agent0.config.profile == expected


def test_editing_a_dedicated_task_does_not_change_its_profile(scheduler_tool):
    scheduler_tool.run("create_adhoc_task", profile="developer", name="report", prompt="Write it")
    task = scheduler_tool.engine.get_task_by_name("report")
    scheduler_tool.run("update_task", uuid=task.uuid, name="renamed", dedicated_context=True)
    assert scheduler_tool.engine.get_task_by_uuid(task.uuid).agent_profile == "developer"


def test_task_saved_without_a_profile_uses_the_default(scheduler_tool):
    task = scheduler.AdHocTask(name="legacy", system_prompt="", prompt="Run it")
    data = scheduler.serialize_task(task)
    data.pop("agent_profile", None)
    context = asyncio.run(scheduler_tool.engine._get_chat_context(scheduler.deserialize_task(data)))
    assert context.agent0.config.profile == "agent0"
