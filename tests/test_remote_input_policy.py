import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from agent import Agent
from helpers import plugins as plugins_helper
from helpers import responses_tools, tool_policy
from helpers.errors import RepairableException
from plugins._a0_connector.helpers import host_execution, ws_runtime
from plugins._code_execution.helpers.destinations import ExecutionDestination
from plugins._code_execution.tools import code_execution_tool
from plugins._tool_access.extensions.python.tool_execute_before._10_enforce_tool_policy import (
    EnforceToolPolicy,
)

PLUGIN_ROOT = Path(__file__).resolve().parents[1] / "plugins/_code_execution"
INPUT_ID = "plugin:_code_execution:input"
LEGACY_INPUT_ID = "plugin:_a0_connector:input_remote"
EXEC_ID = "plugin:_code_execution:code_execution_tool"
INPUT_ACTION_ID = f"{EXEC_ID}:input"
LEGACY_EXEC_ID = "plugin:_a0_connector:code_execution_remote"


class RecordingManager:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def emit_to(self, namespace: str, sid: str, event: str, payload: dict[str, Any], **_kwargs: object) -> None:
        assert namespace == "/ws" and event == "connector_exec_op"
        self.calls.append((event, payload))
        ws_runtime.resolve_pending_exec_op(
            payload["op_id"], sid=sid,
            payload={"ok": True, "result": {"output": "input sent"}},
        )


async def async_noop(*_args: object, **_kwargs: object) -> None:
    return None


def make_input_tool(agent: Agent, **overrides: object) -> code_execution_tool.CodeExecution:
    args: dict[str, Any] = {"action": "input", "session": 3, "destination": "host", **overrides}
    return code_execution_tool.CodeExecution(agent, "code_execution_tool", None, args, "", None)


def input_args(code: str = "yes") -> dict[str, Any]:
    return {"action": "input", "code": code, "session": 3, "destination": "host"}


def set_policy(state: SimpleNamespace, **raw: object) -> None:
    state.policy.clear()
    state.policy.update(tool_policy.normalize_policy(raw))


@pytest.fixture
def remote_input(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    context_id, sid = f"ctx-{uuid.uuid4()}", f"sid-{uuid.uuid4()}"
    agent = SimpleNamespace(
        config=SimpleNamespace(profile="restricted-input"),
        context=SimpleNamespace(id=context_id, get_data=lambda *args, **kwargs: None),
        get_data=lambda key: None,
        handle_intervention=async_noop,
        read_prompt=lambda name, **kwargs: (PLUGIN_ROOT / "prompts" / name).read_text(),
    )
    policy = tool_policy.normalize_policy({
        "mode": "custom", "default": "block", "allowed": [INPUT_ACTION_ID, EXEC_ID],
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

    async def resolve(_agent: Agent, destination: str) -> ExecutionDestination:
        assert destination == "host"
        return ExecutionDestination("host", "host", "Host", "")

    monkeypatch.setattr(code_execution_tool, "resolve_code_execution_destination", resolve)
    try:
        yield SimpleNamespace(agent=agent, policy=policy, manager=manager, sid=sid)
    finally:
        ws_runtime.unregister_sid(sid)


@pytest.mark.asyncio
@pytest.mark.parametrize("custom", [False, True])
async def test_default_remote_input_needs_no_editor_grants(remote_input: SimpleNamespace, custom: bool) -> None:
    state = remote_input
    policy = tool_policy.normalize_policy(plugins_helper.get_default_plugin_config(tool_policy.PLUGIN_NAME))
    if custom:
        policy["mode"] = "custom"
    state.policy.clear()
    state.policy.update(policy)
    assert state.policy["allowed"] == state.policy["blocked"] == []
    assert tool_policy.resolve_tool(state.agent, "code_execution_tool", action="input").allowed
    assert tool_policy.resolve_tool(state.agent, "code_execution_tool", action="terminal").allowed

    prompts = [(path.name, path.read_text()) for path in (PLUGIN_ROOT / "prompts").glob("agent.system.tool.*.md")]
    prompt = "\n".join(tool_policy.filter_tool_prompts(state.agent, prompts))
    assert "code_execution_tool" in prompt and "input" in prompt
    assert '"tool_name": "input"' not in prompt and "### input\n" not in prompt
    tools, _ = responses_tools.build_responses_function_tools(state.agent)
    names = {tool["name"] for tool in tools}
    assert "code_execution_tool" in names and "input" not in names
    schema = next(tool for tool in tools if tool["name"] == "code_execution_tool")["parameters"]
    assert "input" in schema["properties"]["action"]["enum"]

    await EnforceToolPolicy(agent=state.agent).execute(tool_name="code_execution_tool", tool_args=input_args("yes"))
    assert (await make_input_tool(state.agent, code="yes").execute()).message == "input sent"
    assert len(state.manager.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked_id", [INPUT_ACTION_ID, INPUT_ID, LEGACY_INPUT_ID, EXEC_ID])
async def test_input_action_blocked_by_action_legacy_or_whole_tool_rules(remote_input: SimpleNamespace, blocked_id: str) -> None:
    state = remote_input
    set_policy(state, mode="custom", default="allow", blocked=[blocked_id])
    with pytest.raises(RepairableException, match="is blocked"):
        await EnforceToolPolicy(agent=state.agent).execute(tool_name="code_execution_tool", tool_args=input_args())
    assert state.manager.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [
    [f"{EXEC_ID}:terminal"],
    [INPUT_ACTION_ID],
    [INPUT_ID],
    [LEGACY_INPUT_ID],
])
async def test_input_action_grants_in_custom_policy(remote_input: SimpleNamespace, allowed: list[str]) -> None:
    state = remote_input
    set_policy(state, mode="custom", default="block", allowed=allowed)
    if allowed == [f"{EXEC_ID}:terminal"]:
        with pytest.raises(RepairableException, match="is blocked"):
            await EnforceToolPolicy(agent=state.agent).execute(tool_name="code_execution_tool", tool_args=input_args())
        assert state.manager.calls == []
        return

    await EnforceToolPolicy(agent=state.agent).execute(tool_name="code_execution_tool", tool_args=input_args("yes"))
    assert (await make_input_tool(state.agent, code="yes").execute()).message == "input sent"
    assert len(state.manager.calls) == 1


@pytest.mark.parametrize("grant", ["blocked", "unlisted"])
def test_whole_tool_block_hides_execution_prompt_and_schema(remote_input: SimpleNamespace, grant: str) -> None:
    state = remote_input
    allowed = []
    blocked = [EXEC_ID] if grant == "blocked" else []
    set_policy(state, mode="custom", default="block", allowed=allowed, blocked=blocked)
    prompts = [(path.name, path.read_text()) for path in (PLUGIN_ROOT / "prompts").glob("agent.system.tool.*.md")]
    prompt = "\n".join(tool_policy.filter_tool_prompts(state.agent, prompts))
    assert "code_execution_tool" not in prompt
    tools, _ = responses_tools.build_responses_function_tools(state.agent)
    assert "code_execution_tool" not in {tool["name"] for tool in tools}


def test_only_input_allowed_narrows_schema_and_appends_action_note(remote_input: SimpleNamespace) -> None:
    state = remote_input
    set_policy(state, mode="custom", default="block", allowed=[INPUT_ACTION_ID])
    tools, _ = responses_tools.build_responses_function_tools(state.agent)
    tool = next(item for item in tools if item["name"] == "code_execution_tool")
    assert tool["parameters"]["properties"]["action"]["enum"] == ["input"]
    assert "Permitted code_execution_tool actions for this agent: input." in tool["description"]


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked_id", [LEGACY_EXEC_ID, LEGACY_INPUT_ID])
async def test_host_input_checks_legacy_host_permissions_even_when_shadowed(remote_input: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, blocked_id: str) -> None:
    state = remote_input
    set_policy(state, mode="custom", default="allow", blocked=[blocked_id])
    shadow = tmp_path / "code_execution_tool.py"
    shadow.write_text("")
    monkeypatch.setattr(tool_policy.subagents, "get_paths", lambda _agent, *parts, **kwargs:
                        [str(shadow if parts == ("tools", "code_execution_tool.py") else PLUGIN_ROOT.joinpath(*parts))])
    with pytest.raises(RepairableException, match="on the connected host"):
        await make_input_tool(state.agent, code="printf policy-bypass").execute()
    assert state.manager.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["custom", "inherit"])
@pytest.mark.parametrize("keyboard", ["yes  \n", ""])
async def test_authorized_remote_input_preserves_terminal_transport(remote_input: SimpleNamespace, mode: str, keyboard: str) -> None:
    state = remote_input
    set_policy(state, mode=mode, default="block", allowed=[EXEC_ID])
    tool = make_input_tool(state.agent, code=keyboard, reset=True)
    await EnforceToolPolicy(agent=state.agent).execute(tool_name="code_execution_tool", tool_args=tool.args)
    result = await tool.execute()
    assert result.message == "input sent"
    [(event, payload)] = state.manager.calls
    assert event == "connector_exec_op"
    assert (payload["runtime"], payload["code"], payload["session"], payload["allow_running"]) == ("terminal", keyboard, 3, True)
    assert payload["reset"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("gate", ["disconnected", "disabled", "read_only"])
async def test_remote_input_still_requires_host_grants(remote_input: SimpleNamespace, gate: str) -> None:
    state = remote_input
    if gate == "disconnected":
        ws_runtime.unregister_sid(state.sid)
    elif gate == "disabled":
        ws_runtime.store_sid_remote_exec_metadata(state.sid, {"enabled": False})
    else:
        ws_runtime.store_sid_remote_file_metadata(state.sid, {"enabled": True, "write_enabled": False})
    result = await make_input_tool(state.agent, code="yes").execute()
    assert state.manager.calls == []
    assert {"disconnected": "no CLI client", "disabled": "press F4", "read_only": "Press F3"}[gate] in result.message


@pytest.mark.asyncio
@pytest.mark.parametrize("denied", [LEGACY_EXEC_ID, f"{LEGACY_EXEC_ID}:reset"])
async def test_host_output_with_reset_checks_saved_execution_permissions(remote_input: SimpleNamespace, denied: str) -> None:
    state = remote_input
    args: dict[str, Any] = {"action": "output", "reset": True, "destination": "host"}
    tool = code_execution_tool.CodeExecution(state.agent, "code_execution_tool", None, args, "", None)
    await EnforceToolPolicy(state.agent).execute(tool_name=tool.name, tool_args=args)
    await tool.execute()
    state.policy["blocked"].append(denied)
    with pytest.raises(RepairableException, match="blocks code_execution_remote"):
        await tool.execute()
    [(event, payload)] = state.manager.calls
    assert event == "connector_exec_op" and payload["runtime"] == "output" and payload["reset"] is True


@pytest.mark.asyncio
async def test_remote_execution_ignores_model_supplied_allow_running(remote_input: SimpleNamespace) -> None:
    state = remote_input
    exec_args: dict[str, Any] = {
        "action": "terminal", "code": "printf allowed", "allow_running": True, "destination": "host",
    }
    tool = code_execution_tool.CodeExecution(
        agent=state.agent, name="code_execution_tool", method=None,
        args=exec_args, message="", loop_data=None,
    )
    await tool.execute()
    assert "allow_running" not in state.manager.calls[0][1]


@pytest.mark.asyncio
async def test_host_execution_streams_output_from_the_executing_host_only(remote_input: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    class StreamingManager:
        async def emit_to(self, namespace: str, sid: str, event: str, payload: dict[str, Any], **_kwargs: object) -> None:
            assert namespace == "/ws" and event == "connector_exec_op"
            assert payload["stream"] is True
            for sender, output, append in (("another-sid", "forged", True), (sid, "collec", True), (sid, "ting", True), (sid, "redrawn", False)):
                ws_runtime.notify_pending_exec_output(payload["op_id"], sid=sender, output=output, append=append)
            ws_runtime.resolve_pending_exec_op(payload["op_id"], sid=sid, payload={"ok": True, "result": {"output": "done"}})

    monkeypatch.setattr(host_execution, "get_shared_ws_manager", lambda: StreamingManager())
    seen = []

    async def on_output(output: str) -> None:
        seen.append(output)

    response = await host_execution.HostExecution(
        remote_input.agent, {"action": "output", "session": 3}, on_output=on_output
    ).execute()

    assert seen == ["collec", "collecting", "redrawn"] and response.message == "done"


def test_host_exit_code_is_optional_and_only_applies_to_finished_commands(remote_input: SimpleNamespace) -> None:
    tool = host_execution.HostExecution(remote_input.agent, {})

    def result(**fields: object) -> str:
        return tool._extract_result({"ok": True, "result": {"output": "log", **fields}}, "terminal", 0)

    assert result() == result(exit_code=0) == result(running=True, exit_code=1) == "log"
    assert result(exit_code=2) == "log\n\n[SYSTEM: Command exited with code 2.]"


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [
    {"action": "reset", "session": 1},
    {"runtime": "terminal", "code": "echo hi", "session": 1},
    {"runtime": "reset", "session": 1},
])
async def test_host_execution_rejects_reset_action_and_legacy_runtime_args(remote_input: SimpleNamespace, args: dict[str, Any]) -> None:
    state = remote_input
    response = await host_execution.HostExecution(state.agent, args).execute()
    assert "action is required" in response.message
    assert state.manager.calls == []


@pytest.mark.asyncio
async def test_host_reset_session_sends_wire_reset_without_code_in_read_only(remote_input: SimpleNamespace) -> None:
    state = remote_input
    ws_runtime.store_sid_remote_file_metadata(state.sid, {"enabled": True, "write_enabled": False})

    await host_execution.HostExecution(state.agent, {}).reset_session(4)

    [(event, payload)] = state.manager.calls
    assert event == "connector_exec_op"
    assert payload["runtime"] == "reset" and payload["session"] == 4
    assert "code" not in payload and "reset" not in payload


@pytest.mark.asyncio
async def test_acp_host_run_dispatches_python_then_output_on_wire(remote_input: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    from plugins._a0_acp.helpers import direct_chat as chat
    run_on_host = getattr(chat, "_run_on_host")

    state = remote_input
    payloads: list[dict[str, Any]] = []
    replies = iter([
        {"output": "first", "running": True},
        {"output": "second", "running": False, "exit_code": 0},
    ])

    class ScriptManager:
        async def emit_to(self, namespace: str, sid: str, event: str, payload: dict[str, Any], **kwargs: object) -> None:
            assert namespace and event and kwargs is not None
            payloads.append(payload)
            ws_runtime.resolve_pending_exec_op(
                payload["op_id"], sid=sid,
                payload={"ok": True, "result": next(replies)},
            )

    monkeypatch.setattr(host_execution, "get_shared_ws_manager", lambda: ScriptManager())
    fed: list[str] = []
    await run_on_host(state.agent, "print(123)", fed.append, shell=7)

    assert [p["runtime"] for p in payloads] == ["python", "output"]
    assert payloads[0]["code"] == "print(123)" and payloads[0]["reset"] is True
    assert all(p["session"] == 7 for p in payloads) and "code" not in payloads[1]
    assert fed and "first" in fed[0] and "second" in fed[-1]


@pytest.mark.asyncio
async def test_acp_host_run_cancel_resets_host_session_on_wire(remote_input: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from plugins._a0_acp.helpers import direct_chat as chat
    run_on_host = getattr(chat, "_run_on_host")

    state = remote_input
    payloads: list[dict[str, Any]] = []
    reset_seen = asyncio.Event()

    class CancelManager:
        async def emit_to(self, namespace: str, sid: str, event: str, payload: dict[str, Any], **kwargs: object) -> None:
            assert namespace and event and kwargs is not None
            payloads.append(payload)
            if payload["runtime"] == "reset":
                ws_runtime.resolve_pending_exec_op(
                    payload["op_id"], sid=sid,
                    payload={"ok": True, "result": {"output": "", "running": False}},
                )
                reset_seen.set()
                return
            raise asyncio.CancelledError()

    monkeypatch.setattr(host_execution, "get_shared_ws_manager", lambda: CancelManager())

    with pytest.raises(asyncio.CancelledError):
        await run_on_host(state.agent, "print(1)", lambda _out: None, shell=9)

    await asyncio.wait_for(reset_seen.wait(), timeout=2)
    assert payloads[0]["runtime"] == "python"
    assert payloads[-1]["runtime"] == "reset" and payloads[-1]["session"] == 9
    assert "code" not in payloads[-1]
