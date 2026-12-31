from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from helpers import plugins as plugins_helper
from helpers.errors import RepairableException
from plugins._code_execution.helpers.destinations import ExecutionDestination
from plugins._code_execution.tools import code_execution_tool as code


def _render_prompt(name: str, **kwargs: object) -> str:
    prompts_dir = Path(code.__file__).resolve().parents[1] / "prompts"
    text = (prompts_dir / name).read_text(encoding="utf-8")
    for key, value in kwargs.items():
        text = text.replace("{{" + key + "}}", str(value))
    return text


def _make_tool(args: dict[str, Any]) -> code.CodeExecution:
    tool = object.__new__(code.CodeExecution)
    tool.agent = SimpleNamespace(
        handle_intervention=AsyncMock(),
        read_prompt=Mock(side_effect=_render_prompt),
    )
    tool.args = args
    return tool


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["terminal", "python", "nodejs", "input"])
@pytest.mark.parametrize("arguments", [
    {}, {"code": None}, {"code": ["echo hi"]}, {"code": 42},
    {"code": {"command": "echo hi"}},
])
async def test_invalid_code_is_repairable_before_shell_setup(
    monkeypatch: pytest.MonkeyPatch, action: str, arguments: dict[str, Any]
) -> None:
    tool = _make_tool({"action": action, "reset": True, **arguments})
    configure = Mock()
    monkeypatch.setattr(plugins_helper, "get_plugin_config", configure)
    resolve = AsyncMock()
    monkeypatch.setattr(code, "resolve_code_execution_destination", resolve)
    tool.terminal_session = AsyncMock(
        side_effect=AssertionError("invalid code must not reach a shell")
    )

    with pytest.raises(RepairableException, match="code.*string"):
        await tool._execute(None)

    resolve.assert_not_awaited()
    configure.assert_not_called()
    tool.terminal_session.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("action,method", [
    ("terminal", "execute_terminal_command"),
    ("python", "execute_python_code"),
    ("nodejs", "execute_nodejs_code"),
    ("output", "get_terminal_output"),
])
async def test_valid_dispatch_keeps_code_and_session_controls(
    monkeypatch: pytest.MonkeyPatch, action: str, method: str
) -> None:
    tool = _make_tool({"action": action, "session": 2, "reset": True})
    if action in {"terminal", "python", "nodejs"}:
        tool.args["code"] = "first line" + chr(10) + "second line"
    config = {"output_first_output_timeout": 1}
    cfg = code._parse_config(config)
    monkeypatch.setattr(plugins_helper, "get_plugin_config", Mock(return_value=config))
    destination = ExecutionDestination("default", "sandbox", "Default sandbox", "")
    resolve = AsyncMock(return_value=destination)
    monkeypatch.setattr(code, "resolve_code_execution_destination", resolve)
    dispatch = AsyncMock(return_value="done")
    setattr(tool, method, dispatch)

    response = await tool._execute(None)

    resolve.assert_awaited_once_with(tool.agent, "default")
    assert response.message == "done"
    assert response.break_loop is False
    expected: dict[str, Any] = {"session": 2}
    if action in {"terminal", "python", "nodejs"}:
        expected["command" if action == "terminal" else "code"] = tool.args["code"]
        expected["reset"] = True
    if action == "output":
        expected["timeouts"] = cfg["output_timeouts"]
    dispatch.assert_awaited_once_with(cfg, **expected)


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["reset", "RESET", "unknown", ""])
async def test_removed_or_unknown_action_raises_repairable_error_without_running(action: str) -> None:
    tool = _make_tool({"action": action, "code": "echo hi"})
    tool.prepare_state = AsyncMock()
    tool.execute_terminal_command = AsyncMock()

    with pytest.raises(RepairableException) as error:
        await tool._execute(None)

    message = str(error.value)
    assert "Unknown action" in message
    assert "Allowed actions: terminal, python, nodejs, input, output" in message
    if action.strip():
        assert action.strip().lower() in message
    tool.prepare_state.assert_not_awaited()
    tool.execute_terminal_command.assert_not_awaited()


@pytest.mark.asyncio
async def test_legacy_runtime_argument_is_not_accepted() -> None:
    tool = _make_tool({"runtime": "terminal", "code": "echo hi"})
    tool.execute_terminal_command = AsyncMock()

    with pytest.raises(RepairableException, match="Unknown action"):
        await tool._execute(None)

    tool.execute_terminal_command.assert_not_called()


@pytest.mark.asyncio
async def test_input_action_sends_raw_code_to_running_session_with_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = _make_tool({"action": "input", "code": "Y  \n", "session": 4, "reset": True})
    config = {"output_first_output_timeout": 1}
    monkeypatch.setattr(plugins_helper, "get_plugin_config", Mock(return_value=config))
    destination = ExecutionDestination("default", "sandbox", "Default sandbox", "")
    monkeypatch.setattr(code, "resolve_code_execution_destination", AsyncMock(return_value=destination))
    seen: dict[str, Any] = {}

    async def fake_terminal_session(
        _cfg: dict[str, Any], session: int, command: str, reset: bool = False,
        _prefix: str = "", **_kw: object,
    ) -> str:
        seen.update(session=session, command=command, reset=reset, allow_running=tool.allow_running)
        return "typed"

    tool.terminal_session = fake_terminal_session
    tool.format_command_for_output = Mock(return_value="input> ")
    tool.log = None

    response = await tool._execute(None)

    assert response.message == "typed"
    assert seen == {"session": 4, "command": "Y  \n", "reset": True, "allow_running": True}
    assert tool.allow_running is False


@pytest.mark.asyncio
async def test_output_poll_for_an_unopened_session_names_the_sessions_with_a_running_command() -> None:
    tool = object.__new__(code.CodeExecution)
    state = code.State(shells={0: code.ShellWrap(id=0, session=None, running=True)})
    tool.agent = SimpleNamespace(
        read_prompt=lambda name, **kwargs: f"{name} {kwargs}",
    )
    tool.log = SimpleNamespace(update=Mock())
    tool.destination = ExecutionDestination("default", "sandbox", "Default sandbox", "")
    tool.prepare_state = AsyncMock(return_value=state)

    response = await tool.get_terminal_output(code._parse_config({}), session=0)

    assert "fw.code.not_running.md" in response
    assert "'destination': 'default'" in response
    assert "destination=local session=0" in response
    tool.prepare_state.assert_awaited_once_with()

@pytest.mark.asyncio
@pytest.mark.parametrize("session", [None, "abc", [1]])
async def test_invalid_session_returns_error_response_without_crashing(session: None | str | list[int]) -> None:
    tool = _make_tool({"action": "terminal", "code": "pwd", "session": session})
    response = await tool._execute(None)
    assert "session must be an integer" in response.message
