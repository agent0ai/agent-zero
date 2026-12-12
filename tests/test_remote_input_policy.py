import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from helpers import responses_tools, tool_policy
from helpers.errors import RepairableException
from plugins._a0_connector.helpers import ws_runtime
from plugins._a0_connector.helpers import host_execution
from plugins._code_execution.tools import code_execution_tool
from plugins._code_execution.helpers.destinations import ExecutionDestination
from plugins._code_execution.tools.input import Input
from plugins._tool_access.extensions.python.tool_execute_before._10_enforce_tool_policy import EnforceToolPolicy


PLUGIN_ROOT = Path(__file__).resolve().parents[1] / "plugins/_code_execution"
INPUT_ID = "plugin:_code_execution:input"
LEGACY_INPUT_ID = "plugin:_a0_connector:input_remote"
EXEC_ID = "plugin:_code_execution:code_execution_tool"
LEGACY_EXEC_ID = "plugin:_a0_connector:code_execution_remote"


class RecordingManager:
    def __init__(self):
        self.calls = []

    async def emit_to(self, namespace, sid, event, payload, **kwargs):
        self.calls.append((event, payload))
        assert namespace == "/ws" and event == "connector_exec_op"
        assert ws_runtime.resolve_pending_exec_op(
            payload["op_id"], sid=sid,
            payload={"ok": True, "result": {"output": "input sent"}},
        )


async def async_noop(*args, **kwargs):
    return None


@pytest.fixture
def remote_input(monkeypatch):
    context_id, sid = f"ctx-{uuid.uuid4()}", f"sid-{uuid.uuid4()}"
    agent = SimpleNamespace(
        config=SimpleNamespace(profile="restricted-input"),
        context=SimpleNamespace(id=context_id, get_data=lambda *args, **kwargs: None),
        get_data=lambda key: None,
        handle_intervention=async_noop,
        read_prompt=lambda name, **kwargs: (PLUGIN_ROOT / "prompts" / name).read_text(),
    )
    policy = tool_policy.normalize_policy({
        "mode": "custom", "default": "block", "allowed": [INPUT_ID, EXEC_ID],
    })
    monkeypatch.setattr(tool_policy, "get_policy", lambda _agent: policy)
    monkeypatch.setattr(tool_policy.subagents, "get_paths", lambda _agent, *parts, **kwargs: [str(PLUGIN_ROOT.joinpath(*parts))])
    monkeypatch.setattr(host_execution, "build_exec_config", lambda **kwargs: {})
    monkeypatch.setattr(responses_tools, "_mcp_tools", lambda _agent: [])
    monkeypatch.setattr(responses_tools, "_vision_tool_prompt", lambda _agent: "")
    manager = RecordingManager()
    monkeypatch.setattr(host_execution, "get_shared_ws_manager", lambda: manager)
    ws_runtime.register_sid(sid)
    ws_runtime.subscribe_sid_to_context(sid, context_id)
    ws_runtime.store_sid_remote_exec_metadata(sid, {"enabled": True})
    ws_runtime.store_sid_remote_file_metadata(sid, {"enabled": True, "write_enabled": True})
    async def resolve(_agent, destination):
        assert destination == "host"
        return ExecutionDestination("host", "host", "Host", "")
    monkeypatch.setattr(code_execution_tool, "resolve_code_execution_destination", resolve)
    tool = Input(agent=agent, name="input", method=None,
                 args={"session": 3, "destination": "host"}, message="", loop_data=None)
    try:
        yield SimpleNamespace(agent=agent, policy=policy, manager=manager, sid=sid, tool=tool)
    finally:
        ws_runtime.unregister_sid(sid)


@pytest.mark.asyncio
@pytest.mark.parametrize("custom", [False, True])
async def test_default_remote_input_needs_no_editor_grants(remote_input, custom):
    state = remote_input
    state.policy.update(tool_policy.normalize_policy(
        tool_policy.plugins.get_default_plugin_config(tool_policy.PLUGIN_NAME)
    ))
    if custom:
        state.policy["mode"] = "custom"
    assert state.policy["allowed"] == state.policy["blocked"] == []
    assert tool_policy.resolve_tool(state.agent, "input").allowed
    assert tool_policy.resolve_tool(state.agent, "code_execution_tool", action="terminal").allowed

    prompts = [(path.name, path.read_text()) for path in (PLUGIN_ROOT / "prompts").glob("agent.system.tool.*.md")]
    prompt = "\n".join(tool_policy.filter_tool_prompts(state.agent, prompts))
    assert '"tool_name": "input"' in prompt
    tools, _ = responses_tools.build_responses_function_tools(state.agent)
    assert "input" in {tool["name"] for tool in tools}

    await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    assert (await state.tool.execute(keyboard="yes")).message == "input sent"
    assert len(state.manager.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit", [False, True])
async def test_remote_input_cannot_dispatch_without_execution_permission(remote_input, explicit):
    state = remote_input
    state.policy.update(allowed=[INPUT_ID], blocked=[EXEC_ID] if explicit else [])
    assert not tool_policy.resolve_tool(state.agent, "code_execution_tool").allowed

    with pytest.raises(RepairableException, match='"code_execution_tool" is blocked'):
        await state.tool.execute(keyboard="printf policy-bypass")

    assert state.manager.calls == []
    assert state.tool.args == {"session": 3, "destination": "host"}


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked_id", [INPUT_ID, EXEC_ID])
async def test_remote_input_execution_hook_requires_both_permissions(remote_input, blocked_id):
    state = remote_input
    state.policy["blocked"] = [blocked_id]
    with pytest.raises(RepairableException, match='"input" is blocked'):
        await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    assert state.manager.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit", [False, True])
async def test_remote_input_requires_terminal_permission(remote_input, explicit):
    state = remote_input
    state.policy.update(allowed=[INPUT_ID, f"{EXEC_ID}:output"],
                        blocked=[f"{EXEC_ID}:terminal"] if explicit else [])
    assert tool_policy.resolve_tool(state.agent, "code_execution_tool").allowed
    with pytest.raises(RepairableException):
        await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    with pytest.raises(RepairableException):
        await state.tool.execute(keyboard="printf policy-bypass")
    assert state.manager.calls == []


@pytest.mark.parametrize("grant", ["blocked", "missing", "output_only"])
def test_remote_input_is_hidden_from_text_and_native_tools_when_execution_is_blocked(remote_input, grant):
    state = remote_input
    state.policy.update(allowed=[INPUT_ID], blocked=[EXEC_ID] if grant == "blocked" else [])
    if grant == "output_only":
        state.policy["allowed"].append(f"{EXEC_ID}:output")
    prompts = [(path.name, path.read_text()) for path in (PLUGIN_ROOT / "prompts").glob("agent.system.tool.*.md")]
    prompt = "\n".join(tool_policy.filter_tool_prompts(state.agent, prompts))
    assert '"tool_name": "input"' not in prompt
    tools, _ = responses_tools.build_responses_function_tools(state.agent)
    assert "input" not in {tool["name"] for tool in tools}


@pytest.mark.asyncio
async def test_remote_input_checks_the_bundled_execution_capability_even_when_shadowed(remote_input, monkeypatch, tmp_path):
    state = remote_input
    state.policy.update(default="allow", blocked=[LEGACY_EXEC_ID])
    shadow = tmp_path / "code_execution_tool.py"
    shadow.write_text("")
    monkeypatch.setattr(tool_policy.subagents, "get_paths", lambda _agent, *parts, **kwargs:
                        [str(shadow if parts == ("tools", "code_execution_tool.py") else PLUGIN_ROOT.joinpath(*parts))])
    assert tool_policy.resolve_tool(state.agent, "code_execution_tool").allowed
    assert tool_policy.resolve_tool(state.agent, "input").allowed
    with pytest.raises(RepairableException, match="blocks input_remote on the connected host"):
        await state.tool.execute(keyboard="printf policy-bypass")
    assert state.manager.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["custom", "inherit"])
@pytest.mark.parametrize("keyboard", ["yes  \n", ""])
async def test_authorized_remote_input_preserves_terminal_transport(remote_input, mode, keyboard):
    state = remote_input
    state.policy["mode"] = mode
    await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": keyboard})
    result = await state.tool.execute(keyboard=keyboard, code="ignored", runtime="python", reset=True)
    assert result.message == "input sent"
    [(event, payload)] = state.manager.calls
    assert event == "connector_exec_op"
    assert (payload["runtime"], payload["code"], payload["session"], payload["allow_running"]) == ("terminal", keyboard.rstrip(), 3, True)
    assert "reset" not in payload


@pytest.mark.asyncio
async def test_terminal_permission_does_not_grant_input_permission(remote_input):
    state = remote_input
    state.policy["allowed"] = [f"{EXEC_ID}:terminal"]
    with pytest.raises(RepairableException):
        await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    assert state.manager.calls == []
    state.policy["allowed"].extend((INPUT_ID, LEGACY_INPUT_ID, LEGACY_EXEC_ID))
    await EnforceToolPolicy(agent=state.agent).execute(tool_name="input", tool_args={"keyboard": "yes"})
    assert (await state.tool.execute(keyboard="yes")).message == "input sent"


@pytest.mark.asyncio
@pytest.mark.parametrize("gate", ["disconnected", "disabled", "read_only"])
async def test_remote_input_still_requires_host_grants(remote_input, gate):
    state = remote_input
    if gate == "disconnected":
        ws_runtime.unregister_sid(state.sid)
    elif gate == "disabled":
        ws_runtime.store_sid_remote_exec_metadata(state.sid, {"enabled": False})
    else:
        ws_runtime.store_sid_remote_file_metadata(state.sid, {"enabled": True, "write_enabled": False})
    result = await state.tool.execute(keyboard="yes")
    assert state.manager.calls == []
    assert {"disconnected": "no CLI client", "disabled": "press F4", "read_only": "Press F3"}[gate] in result.message


@pytest.mark.asyncio
@pytest.mark.parametrize("denied", [LEGACY_EXEC_ID, f"{LEGACY_EXEC_ID}:reset"])
async def test_host_output_with_reset_checks_saved_execution_permissions(remote_input, denied):
    state = remote_input
    args = {"runtime": "output", "reset": True, "destination": "host"}
    tool = code_execution_tool.CodeExecution(state.agent, "code_execution_tool", None, args, "", None)
    await EnforceToolPolicy(state.agent).execute(tool_name=tool.name, tool_args=args)
    await tool.execute()
    state.policy["blocked"].append(denied)
    with pytest.raises(RepairableException, match="blocks code_execution_remote"):
        await tool.execute()
    [(event, payload)] = state.manager.calls
    assert event == "connector_exec_op" and payload["runtime"] == "output" and payload["reset"] is True


@pytest.mark.asyncio
async def test_remote_execution_ignores_model_supplied_allow_running(remote_input):
    state = remote_input
    tool = code_execution_tool.CodeExecution(
        agent=state.agent, name="code_execution_tool", method=None,
        args={"runtime": "terminal", "code": "printf allowed", "allow_running": True, "destination": "host"},
        message="", loop_data=None,
    )
    await tool.execute()
    assert "allow_running" not in state.manager.calls[0][1]


@pytest.mark.asyncio
async def test_host_execution_streams_output_from_the_executing_host_only(remote_input, monkeypatch):
    class StreamingManager:
        async def emit_to(self, namespace, sid, event, payload, **kwargs):
            assert payload["stream"] is True
            for sender, output, append in (("another-sid", "forged", True), (sid, "collec", True), (sid, "ting", True), (sid, "redrawn", False)):
                ws_runtime.notify_pending_exec_output(payload["op_id"], sid=sender, output=output, append=append)
            ws_runtime.resolve_pending_exec_op(payload["op_id"], sid=sid, payload={"ok": True, "result": {"output": "done"}})

    monkeypatch.setattr(host_execution, "get_shared_ws_manager", lambda: StreamingManager())
    seen = []

    async def on_output(output):
        seen.append(output)

    response = await host_execution.HostExecution(
        remote_input.agent, {"runtime": "output", "session": 3}, on_output=on_output
    ).execute()

    assert seen == ["collec", "collecting", "redrawn"] and response.message == "done"


def test_host_exit_code_is_optional_and_only_applies_to_finished_commands(remote_input):
    tool = host_execution.HostExecution(remote_input.agent, {})

    def result(**fields):
        return tool._extract_result({"ok": True, "result": {"output": "log", **fields}}, "terminal", 0)

    assert result() == result(exit_code=0) == result(running=True, exit_code=1) == "log"
    assert result(exit_code=2) == "log\n\n[SYSTEM: Command exited with code 2.]"
