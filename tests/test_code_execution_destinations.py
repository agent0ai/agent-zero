from __future__ import annotations

import asyncio
import shlex
import sys
from types import SimpleNamespace

import pytest

from helpers import runtime
from plugins._code_execution.helpers import destinations as destination_helper
from plugins._code_execution.helpers.destinations import ExecutionDestination
from plugins._code_execution.tools import input as input_tool_module
from plugins._code_execution.tools.code_execution_tool import CodeExecution, State
from plugins._sandboxing.extensions.python.code_execution_destinations import (
    _10_sandboxes as sandbox_extension,
)
from plugins._sandboxing.extensions.python.code_execution_destinations import (
    _20_host as host_extension,
)


def test_named_missing_destination_is_lazy_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    async def only_local(agent):
        return [ExecutionDestination("local", "local", "Local", "Local")]

    monkeypatch.setattr(destination_helper, "get_code_execution_destinations", only_local)
    result = asyncio.run(
        destination_helper.resolve_code_execution_destination(None, "research")
    )
    assert result.kind == "sandbox"
    assert result.target == "research"
    assert result.status == "missing"


def test_unavailable_reserved_destinations_do_not_create_same_named_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def only_local(agent):
        return [ExecutionDestination("local", "local", "Local", "Local")]

    monkeypatch.setattr(destination_helper, "get_code_execution_destinations", only_local)
    with pytest.raises(ValueError, match="not currently available"):
        asyncio.run(destination_helper.resolve_code_execution_destination(None, "host"))


def test_sandbox_extension_advertises_default_and_all_managed_sandboxes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sandbox_extension, "defaults", lambda agent=None: ("default", "temporary", "host"))
    monkeypatch.setattr(
        sandbox_extension,
        "get_manager",
        lambda agent=None: SimpleNamespace(
            list=lambda: [
                SimpleNamespace(service=False, name="default", sandbox_type="temporary", network="host", status="running"),
                SimpleNamespace(service=False, name="research", sandbox_type="permanent", network="none", status="stopped"),
            ]
        ),
    )
    values = [ExecutionDestination("local", "local", "Local", "Local")]
    asyncio.run(sandbox_extension.IncludeSandboxDestinations(None).execute(values))
    assert [value.id for value in values] == ["default", "local", "research"]
    assert values[-1].target == "research"
    assert values[-1].status == "stopped"


def test_prompt_groups_equivalent_sandboxes_without_losing_routing(monkeypatch):
    from plugins._sandboxing.extensions.python.message_loop_prompts_after import (
        _70_include_code_execution_destinations as prompt,
    )

    async def destinations(agent):
        return [
            ExecutionDestination("default", "sandbox", "Project", "Writable project", status="default"),
            ExecutionDestination("local", "local", "System", "Framework only"),
            ExecutionDestination("alpha", "sandbox", "Sandbox alpha", "offline", status="stopped"),
            ExecutionDestination("beta", "sandbox", "Sandbox beta", "offline", status="stopped"),
            ExecutionDestination("gamma", "sandbox", "Sandbox gamma", "offline", status="running"),
            ExecutionDestination("sandbox:host", "sandbox", "Sandbox host", "online", status="stopped"),
        ]

    monkeypatch.setattr(prompt, "get_code_execution_destinations", destinations)
    agent = SimpleNamespace(read_prompt=lambda name, **kwargs: kwargs["destinations"])
    loop = SimpleNamespace(extras_temporary={})
    asyncio.run(prompt.IncludeCodeExecutionDestinations(agent).execute(loop))
    text = loop.extras_temporary["code_execution_destinations"]
    assert "- `default` — Project: Writable project" in text
    assert "- `local` — System: Framework only" in text
    assert "`alpha`, `beta` (stopped): offline" in text
    assert "`gamma` (running): offline" in text
    assert "`sandbox:host` (stopped): online" in text


def test_host_extension_only_advertises_enabled_connector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import plugins._a0_connector.helpers.remote_tool_prompts as prompts

    agent = SimpleNamespace(context=SimpleNamespace(id="chat-1"))
    values: list[ExecutionDestination] = []
    monkeypatch.setattr(
        prompts,
        "remote_tool_prompt_availability",
        lambda context_id: {"code_execution_remote": False},
    )
    host_extension.IncludeConnectedHostDestination(agent).execute(values)
    assert values == []
    monkeypatch.setattr(
        prompts,
        "remote_tool_prompt_availability",
        lambda context_id: {"code_execution_remote": True},
    )
    host_extension.IncludeConnectedHostDestination(agent).execute(values)
    assert [(value.id, value.kind) for value in values] == [("host", "host")]


def test_code_execution_session_keys_include_destination() -> None:
    tool = object.__new__(CodeExecution)
    tool.destination = ExecutionDestination(
        "default", "sandbox", "Default", "Default sandbox", target="default"
    )
    tool.state = State(shells={})
    assert tool._session_key(0) == "default:0"
    tool.destination = ExecutionDestination("local", "local", "Local", "Local")
    assert tool._session_key(0) == 0


@pytest.mark.parametrize("destination,windows", [
    ("local", False), ("sandbox", False), ("local", True),
])
def test_python_execution_uses_destination_interpreter(
    monkeypatch: pytest.MonkeyPatch, destination: str, windows: bool,
) -> None:
    tool = object.__new__(CodeExecution)
    tool.destination = ExecutionDestination(destination, destination, destination, destination)
    monkeypatch.setattr(sys, "executable", "/runtime with spaces/bin/python")
    monkeypatch.setattr(runtime, "is_windows", lambda: windows)

    async def capture(_cfg, _session, command, _reset, _prefix):
        return command

    monkeypatch.setattr(tool, "terminal_session", capture)
    monkeypatch.setattr(tool, "format_command_for_output", lambda command: command)
    command = asyncio.run(tool.execute_python_code({}, 0, "import flask"))

    assert shlex.split(command) == (
        [sys.executable, "-m", "IPython"]
        if destination == "local" and not windows else ["ipython"]
    ) + ["--no-term-title", "-c", "import flask"]


def test_host_input_reuses_terminal_transport_without_model_supplied_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeCodeExecution:
        def __init__(self, agent, name, method, args, message, loop_data):
            captured["args"] = args
            self.log = None

        async def execute(self, **kwargs):
            captured["kwargs"] = kwargs
            captured["allow_running"] = self.allow_running
            return SimpleNamespace(message="ok")

    monkeypatch.setattr(input_tool_module, "CodeExecution", FakeCodeExecution)
    tool = object.__new__(input_tool_module.Input)
    tool.args = {"destination": "host", "session": 4}
    from helpers import tool_policy
    monkeypatch.setattr(tool_policy, "ensure_tool_allowed", lambda *args, **kwargs: None)
    monkeypatch.setattr(tool_policy, "ensure_retired_host_tool_allowed", lambda *args, **kwargs: None)
    tool.agent = SimpleNamespace()
    tool.message = None
    tool.loop_data = None
    tool.log = None

    asyncio.run(tool.execute(keyboard="Y"))

    assert captured["args"] == {
        "runtime": "terminal",
        "code": "Y",
        "session": 4,
        "destination": "host",
    }
    assert captured["allow_running"] is True


@pytest.mark.parametrize(
    "destination, session, expected",
    [
        (ExecutionDestination("default", "sandbox", "Default", "", target="work"), None, ("Sandbox work", 0)),
        (ExecutionDestination("research", "sandbox", "Research", "", target="research"), 3, ("Sandbox research", 3)),
        (ExecutionDestination("local", "local", "Agent Zero system", ""), 0, ("Agent Zero system", 0)),
    ],
)
def test_execution_logs_resolved_destination_and_session(monkeypatch, destination, session, expected):
    from helpers.log import Log
    from plugins._code_execution.tools import code_execution_tool

    async def resolve(agent, requested):
        return destination

    async def execute_terminal(*args, **kwargs):
        return "done"

    agent = SimpleNamespace(handle_intervention=lambda: asyncio.sleep(0))
    tool = object.__new__(CodeExecution)
    tool.agent = agent
    tool.args = {"runtime": "terminal", "code": "echo test"}
    if session is not None:
        tool.args["session"] = session
    tool.log = Log().log(type="code_exe", kvps=tool.args)
    monkeypatch.setattr(code_execution_tool, "resolve_code_execution_destination", resolve)
    monkeypatch.setattr(code_execution_tool.plugins, "get_plugin_config", lambda *args, **kwargs: {})
    monkeypatch.setattr(code_execution_tool, "_parse_config", lambda config: {})
    monkeypatch.setattr(tool, "execute_terminal_command", execute_terminal)

    asyncio.run(tool._execute(None))

    assert (tool.log.kvps["execution_destination"], tool.log.kvps["session"]) == expected
    assert tool.log.kvps["code"] == "echo test"


def test_heading_prefixes_every_step_with_destination_and_session():
    from plugins._code_execution.tools import code_execution_tool

    tool = object.__new__(code_execution_tool.CodeExecution)
    tool.name = "code_execution_tool"
    tool.args = {"runtime": "terminal", "code": "pwd"}

    assert tool.get_heading() == "icon://terminal [default/0] code_execution_tool - terminal"

    tool.args = {"runtime": "terminal", "session": 1042, "destination": "local", "code": "ls"}

    assert tool.get_heading() == "icon://terminal [local/1042] code_execution_tool - terminal"
    assert tool.get_heading("output line") == "icon://terminal [local/1042] output line"


def test_host_execution_output_reaches_the_step_log(monkeypatch):
    from helpers import tool_policy
    from helpers.log import Log
    from plugins._a0_connector.helpers import host_execution
    from plugins._code_execution.tools import code_execution_tool

    async def resolve(agent, requested):
        return ExecutionDestination("host", "host", "Connected host", "")

    live = []

    class FakeHostExecution:
        def __init__(self, agent, args, *, allow_running=False, on_output=None):
            self.on_output = on_output

        async def execute(self):
            await self.on_output("collecting")
            live.append((tool.log.content, tool.log.heading))
            return SimpleNamespace(message="4 tests passed", break_loop=False)

    tool = object.__new__(CodeExecution)
    tool.name = "code_execution_tool"
    tool.set_progress = lambda output: asyncio.sleep(0)
    tool.agent = SimpleNamespace(handle_intervention=lambda: asyncio.sleep(0))
    tool.args = {"runtime": "python", "code": "print(1)", "destination": "host"}
    tool.allow_running = False
    tool.log = Log().log(type="code_exe", kvps=tool.args)
    monkeypatch.setattr(code_execution_tool, "resolve_code_execution_destination", resolve)
    monkeypatch.setattr(code_execution_tool, "ensure_retired_host_tool_allowed", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(tool_policy, "ensure_retired_host_tool_allowed", lambda *a, **k: None)
    monkeypatch.setattr(host_execution, "HostExecution", FakeHostExecution)

    asyncio.run(tool._execute(None))

    assert live == [("collecting", "icon://terminal [host/0] collecting")]
    assert tool.log.content == "4 tests passed"


def test_project_chat_defaults_to_the_projects_own_sandbox(monkeypatch, tmp_path):
    from plugins._sandboxing.helpers import runtime as sandbox_runtime

    agent = SimpleNamespace(context=SimpleNamespace(get_data=lambda key: "My App"))
    monkeypatch.setattr(sandbox_runtime.plugins, "get_plugin_config", lambda *args, **kwargs: {})
    monkeypatch.setattr(sandbox_runtime.projects, "get_project_folder", lambda name: str(tmp_path / name))
    monkeypatch.setattr(sandbox_runtime.files, "normalize_a0_path", lambda path: "/a0/usr/projects/My App")

    name, mount = sandbox_runtime.project_sandbox(agent)
    assert name.startswith("project-My-App-")
    assert sandbox_runtime.validate_name(name) == name
    assert (mount.source, mount.destination, mount.read_only) == (tmp_path / "My App", "/a0/usr/projects/My App", False)
    assert sandbox_runtime.defaults(agent=agent) == (name, "permanent", "host")
    assert sandbox_runtime.defaults()[0] == "default"

    calls = []
    manager = SimpleNamespace(ensure_running=lambda sandbox, **kwargs: calls.append((sandbox, kwargs)))
    monkeypatch.setattr(sandbox_runtime, "get_manager", lambda agent=None: manager)
    sandbox_runtime.ensure_running(name, agent=agent)
    sandbox_runtime.ensure_running("research", agent=agent)
    assert calls == [
        (name, dict(network="host", sandbox_type="permanent", mounts=[mount], ownership={"project_id": "My App"})),
        ("research", dict(network="host", sandbox_type=None, mounts=(), ownership=None)),
    ]
    assert sandbox_runtime.workdir(name, agent=agent) == "/a0/usr/projects/My App"
    assert sandbox_runtime.workdir("research", agent=agent) == "/workspace"
