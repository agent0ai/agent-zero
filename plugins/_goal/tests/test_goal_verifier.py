from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from agent import Agent, LoopData
from plugins._goal.helpers import verifier
from plugins._goal.tools import goal
from plugins._goal.tools.goal import GoalTool


@pytest.fixture()
def context_id():
    context_id = f"goal-verifier-test-{uuid.uuid4().hex}"
    yield context_id
    goal.delete_goal(context_id)


def _complete(context_id: str):
    agent = SimpleNamespace(context=SimpleNamespace(id=context_id))
    return GoalTool(agent, "goal", None, {}, "", None).execute(action="update", status="complete")


def test_parse_verdict_uses_last_tag_and_fails_without_one():
    assert verifier.parse_verdict("ok <pass/>") == (True, "")
    assert verifier.parse_verdict("<pass/> then <fail>tests fail</fail>") == (False, "tests fail")
    assert verifier.parse_verdict("<fail>x</fail> <pass />")[0] is True
    assert verifier.parse_verdict("looks fine")[0] is False


@pytest.mark.asyncio
async def test_completion_passes_through_when_verification_is_off(context_id, monkeypatch):
    goal.create_goal(context_id, "Ship it")
    monkeypatch.setattr(verifier, "get_config", lambda agent: {"verifier": "off", "check_command": ""})

    response = await _complete(context_id)

    assert "Status: complete" in response.message


@pytest.mark.asyncio
async def test_rejections_keep_goal_active_then_block(context_id, monkeypatch):
    goal.create_goal(context_id, "Ship it")
    notified = []
    monkeypatch.setattr(verifier, "get_config", lambda agent: {"verifier": "utility", "max_rejections": 2})

    async def reject(*args):
        return False, "tests fail"

    monkeypatch.setattr(verifier, "verify_completion", reject)
    monkeypatch.setattr(goal, "_notify_blocked", notified.append)

    first = await _complete(context_id)
    assert "rejected it (1/2)" in first.message and "tests fail" in first.message
    assert goal.get_goal(context_id)["status"] == "active"
    assert goal.get_goal(context_id)["rejections"] == 1

    second = await _complete(context_id)
    current = goal.get_goal(context_id)
    assert second.message.startswith("Goal blocked")
    assert current["status"] == "blocked"
    assert "tests fail" in current["note"]
    assert notified == ["tests fail"]

    assert goal.update_goal(context_id, status="active")["rejections"] == 0


@pytest.mark.asyncio
async def test_verified_completion_completes_with_snapshots(context_id, monkeypatch):
    snapshots = []
    monkeypatch.setattr(goal, "_snapshot", lambda *args: snapshots.append(args))
    goal.create_goal(context_id, "Ship it")
    monkeypatch.setattr(verifier, "get_config", lambda agent: {"check_command": "true"})

    async def accept(*args):
        return True, ""

    monkeypatch.setattr(verifier, "verify_completion", accept)

    assert "Status: complete" in (await _complete(context_id)).message
    assert snapshots == [
        (context_id, "Goal started", "Ship it"),
        (context_id, "Goal verified", "Ship it"),
    ]


@pytest.mark.asyncio
async def test_check_command_polls_until_exit_marker(monkeypatch):
    calls = []
    outputs = iter(["bash> ( pytest\n); echo \"A0_GOAL_CHECK_EXIT=$?\"\nrunning", "1 failed\nA0_GOAL_CHECK_EXIT=1"])

    async def terminal(agent: Agent, loop_data: LoopData | None, *, title: str, **args: object) -> str:
        calls.append((args["action"], args.get("reset", False)))
        return next(outputs)

    monkeypatch.setattr(verifier, "_terminal", terminal)

    exit_code, output = await verifier.run_check_command(None, None, "pytest", 60)

    assert (exit_code, output) == (1, "1 failed")
    assert calls == [("terminal", False), ("output", False)]


@pytest.mark.asyncio
async def test_check_command_timeout_resets_and_fails(monkeypatch):
    calls = []

    async def terminal(agent: Agent, loop_data: LoopData | None, *, title: str, **args: object) -> str:
        calls.append((args["action"], args.get("reset", False)))
        return "still running"

    monkeypatch.setattr(verifier, "_terminal", terminal)
    clock = iter([0, 0, 5])
    monkeypatch.setattr(verifier, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    exit_code, _ = await verifier.run_check_command(None, None, "sleep 99", 1)

    assert exit_code is None
    assert calls == [("terminal", False), ("output", False), ("terminal", True)]


@pytest.mark.asyncio
async def test_check_command_dispatches_through_real_code_execution_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import AsyncMock, Mock

    from helpers import files
    from helpers import plugins as plugins_helper
    from plugins._code_execution.helpers.destinations import ExecutionDestination
    from plugins._code_execution.tools.code_execution_tool import CodeExecution

    seen_args = []
    outputs = iter(["running\nA0_GOAL_CHECK_EXIT=0"])

    class _Log:
        def update(self, **_kwargs: object) -> None:
            pass

    class _Context:
        data: dict[str, Any] = {}
        log = None

        def get_data(self, *_args: object, **_kwargs: object) -> None:
            return None

    class _Agent:
        context = _Context()
        agent_name: str = "Test"

        async def handle_intervention(self) -> None:
            return None

        def read_prompt(self, name: str, **kwargs: object) -> str:
            root = Path(__file__).resolve().parents[3]
            return files.read_prompt_file(
                name,
                _directories=[str(root / "plugins/_code_execution/prompts"), str(root / "prompts")],
                **kwargs,
            )

        def get_tool(self, name: str, method: str | None, args: dict[str, Any], message: str, loop_data: LoopData | None) -> CodeExecution:
            _ = (method, message, loop_data)
            assert name == "code_execution_tool"
            seen_args.append(dict(args))
            tool = object.__new__(CodeExecution)
            tool.agent = agent
            tool.args = args
            tool.name = "code_execution_tool"
            tool.log = _Log()
            tool.allow_running = False
            async def _noop_before(**_kwargs: object) -> None:
                return None
            tool.before_execution = _noop_before
            tool.execute_terminal_command = AsyncMock(return_value="running")
            tool.get_terminal_output = AsyncMock(side_effect=lambda *a, **k: next(outputs))
            return tool

    agent = _Agent()
    monkeypatch.setattr(
        "plugins._code_execution.tools.code_execution_tool.resolve_code_execution_destination",
        AsyncMock(return_value=ExecutionDestination("default", "sandbox", "Default sandbox", "")),
    )
    monkeypatch.setattr(plugins_helper, "get_plugin_config", Mock(return_value={}))

    exit_code, output = await verifier.run_check_command(agent, None, "true", 5)

    assert (exit_code, output) == (0, "running")
    assert [a.get("action") for a in seen_args] == ["terminal", "output"]
    assert all("runtime" not in a for a in seen_args)


@pytest.mark.asyncio
async def test_check_command_timeout_resets_real_tool_session(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import AsyncMock, Mock

    from helpers import files
    from helpers import plugins as plugins_helper
    from plugins._code_execution.helpers.destinations import ExecutionDestination
    from plugins._code_execution.tools.code_execution_tool import CodeExecution

    seen_args = []

    class _Log:
        def update(self, **_kwargs: object) -> None:
            pass

    class _Context:
        data: dict[str, Any] = {}
        log = None

        def get_data(self, *_args: object, **_kwargs: object) -> None:
            return None

    class _Agent:
        context = _Context()
        agent_name: str = "Test"

        async def handle_intervention(self) -> None:
            return None

        def read_prompt(self, name: str, **kwargs: object) -> str:
            root = Path(__file__).resolve().parents[3]
            return files.read_prompt_file(
                name,
                _directories=[str(root / "plugins/_code_execution/prompts"), str(root / "prompts")],
                **kwargs,
            )

        def get_tool(self, name: str, method: str | None, args: dict[str, Any], message: str, loop_data: LoopData | None) -> CodeExecution:
            _ = (name, method, message, loop_data)
            seen_args.append(dict(args))
            tool = object.__new__(CodeExecution)
            tool.agent = agent
            tool.args = args
            tool.name = "code_execution_tool"
            tool.log = _Log()
            tool.allow_running = False
            async def _noop_before(**_kwargs: object) -> None:
                return None
            tool.before_execution = _noop_before
            tool.execute_terminal_command = AsyncMock(return_value="still running")
            tool.get_terminal_output = AsyncMock(return_value="still running")
            return tool

    agent = _Agent()
    monkeypatch.setattr(
        "plugins._code_execution.tools.code_execution_tool.resolve_code_execution_destination",
        AsyncMock(return_value=ExecutionDestination("default", "sandbox", "Default sandbox", "")),
    )
    monkeypatch.setattr(plugins_helper, "get_plugin_config", Mock(return_value={}))
    clock = iter([0, 0, 5])
    monkeypatch.setattr(verifier, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    exit_code, _ = await verifier.run_check_command(agent, None, "sleep 99", 1)

    assert exit_code is None
    assert [a.get("action") for a in seen_args] == ["terminal", "output", "terminal"]
    assert all("runtime" not in a for a in seen_args)
    assert seen_args[-1].get("reset") is True and isinstance(seen_args[-1].get("code"), str)
