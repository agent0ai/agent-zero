from pathlib import Path
from types import SimpleNamespace

import pytest

from helpers import responses_tools, tool_policy
from helpers.errors import RepairableException
from helpers.tool import Response
from plugins._code_execution.tools import input as local_input
from plugins._tool_access.extensions.python.tool_execute_before._10_enforce_tool_policy import EnforceToolPolicy


PLUGIN_ROOT = Path(__file__).resolve().parents[1] / "plugins/_code_execution"
INPUT_ID = "plugin:_code_execution:input"
EXEC_ID = "plugin:_code_execution:code_execution_tool"


class RecordingCodeExecution:
    calls: list[dict] = []

    def __init__(self, agent, name, method, args, message, loop_data):
        self.log = None
        self.args = args
        RecordingCodeExecution.calls.append({
            "name": name,
            "method": method,
            "args": dict(args),
            "message": message,
            "loop_data": loop_data,
        })

    async def execute(self, **kwargs):
        RecordingCodeExecution.calls[-1]["execute_args"] = kwargs
        return Response(message="input sent", break_loop=False)


@pytest.fixture
def local_input_tool(monkeypatch):
    RecordingCodeExecution.calls = []
    agent = SimpleNamespace(
        config=SimpleNamespace(profile="restricted-input"),
        context=SimpleNamespace(id="ctx", get_data=lambda *args, **kwargs: None),
        get_data=lambda key: None,
        read_prompt=lambda name, **kwargs: (PLUGIN_ROOT / "prompts" / name).read_text(encoding="utf-8"),
    )
    policy = tool_policy.normalize_policy({
        "mode": "custom", "default": "block", "allowed": [INPUT_ID, EXEC_ID],
    })
    monkeypatch.setattr(tool_policy, "get_policy", lambda _agent: policy)
    monkeypatch.setattr(tool_policy.subagents, "get_paths", lambda _agent, *parts, **kwargs: [str(PLUGIN_ROOT.joinpath(*parts))])
    monkeypatch.setattr(responses_tools, "_mcp_tools", lambda _agent: [])
    monkeypatch.setattr(responses_tools, "_vision_tool_prompt", lambda _agent: "")
    monkeypatch.setattr(local_input, "CodeExecution", RecordingCodeExecution)
    tool = local_input.Input(agent=agent, name="input", method=None, args={"session": 3}, message="", loop_data=None)
    tool.log = SimpleNamespace(id="log")
    return SimpleNamespace(agent=agent, policy=policy, tool=tool, calls=RecordingCodeExecution.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit", [False, True])
async def test_local_input_cannot_dispatch_without_execution_permission(local_input_tool, explicit):
    state = local_input_tool
    state.policy.update(allowed=[INPUT_ID], blocked=[EXEC_ID] if explicit else [])
    assert not tool_policy.resolve_tool(state.agent, "input").allowed

    with pytest.raises(RepairableException, match='"code_execution_tool" is blocked'):
        await state.tool.execute(keyboard="printf policy-bypass")

    assert state.calls == []
    assert state.tool.args == {"session": 3}


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked_id", [INPUT_ID, EXEC_ID])
async def test_local_input_execution_hook_requires_both_permissions(local_input_tool, blocked_id):
    state = local_input_tool
    state.policy["blocked"] = [blocked_id]
    with pytest.raises(RepairableException, match='"input" is blocked'):
        await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    assert state.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit", [False, True])
async def test_local_input_requires_terminal_permission(local_input_tool, explicit):
    state = local_input_tool
    state.policy.update(allowed=[INPUT_ID, f"{EXEC_ID}:output"],
                        blocked=[f"{EXEC_ID}:terminal"] if explicit else [])
    assert tool_policy.resolve_tool(state.agent, "code_execution_tool").allowed
    with pytest.raises(RepairableException):
        await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    with pytest.raises(RepairableException):
        await state.tool.execute(keyboard="printf policy-bypass")
    assert state.calls == []


@pytest.mark.parametrize("grant", ["blocked", "missing", "output_only"])
def test_local_input_is_hidden_from_text_and_native_tools_when_execution_is_blocked(local_input_tool, grant):
    state = local_input_tool
    state.policy.update(allowed=[INPUT_ID], blocked=[EXEC_ID] if grant == "blocked" else [])
    if grant == "output_only":
        state.policy["allowed"].append(f"{EXEC_ID}:output")
    prompts = [(path.name, path.read_text(encoding="utf-8")) for path in (PLUGIN_ROOT / "prompts").glob("agent.system.tool.*.md")]
    assert '"tool_name": "input"' not in "\n".join(tool_policy.filter_tool_prompts(state.agent, prompts))
    tools, _ = responses_tools.build_responses_function_tools(state.agent)
    assert "input" not in {tool["name"] for tool in tools}


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["custom", "inherit"])
@pytest.mark.parametrize("keyboard", ["yes  \n", ""])
async def test_authorized_local_input_preserves_terminal_transport(local_input_tool, mode, keyboard):
    state = local_input_tool
    state.policy["mode"] = mode
    await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": keyboard})
    result = await state.tool.execute(keyboard=keyboard, code="ignored", runtime="python", reset=True)
    assert result.message == "input sent"
    [call] = state.calls
    assert call["name"] == "code_execution_tool"
    assert call["args"] == {"runtime": "terminal", "code": keyboard.rstrip(), "session": 3, "allow_running": True}
    assert call["execute_args"] == call["args"]


@pytest.mark.asyncio
async def test_terminal_permission_does_not_grant_input_permission(local_input_tool):
    state = local_input_tool
    state.policy["allowed"] = [f"{EXEC_ID}:terminal"]
    with pytest.raises(RepairableException):
        await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    assert state.calls == []
    state.policy["allowed"].append(INPUT_ID)
    await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    assert (await state.tool.execute(keyboard="yes")).message == "input sent"


@pytest.mark.asyncio
async def test_local_input_checks_the_bundled_execution_capability_even_when_shadowed(local_input_tool, monkeypatch, tmp_path):
    state = local_input_tool
    state.policy.update(default="allow", blocked=[EXEC_ID])
    shadow = tmp_path / "code_execution_tool.py"
    shadow.write_text("", encoding="utf-8")
    monkeypatch.setattr(tool_policy.subagents, "get_paths", lambda _agent, *parts, **kwargs: [
        str(shadow if parts == ("tools", "code_execution_tool.py") else PLUGIN_ROOT.joinpath(*parts))
    ])
    assert tool_policy.resolve_tool(state.agent, "code_execution_tool").allowed
    assert not tool_policy.resolve_tool(state.agent, "input").allowed
    with pytest.raises(RepairableException, match='"code_execution_tool" is blocked'):
        await state.tool.execute(keyboard="printf policy-bypass")
    assert state.calls == []
