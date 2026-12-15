import asyncio
import importlib
import os
import sys
from types import SimpleNamespace

import pytest

from agent import Agent, AgentContext
from plugins._code_execution.helpers.shell_local import LocalInteractiveSession
from plugins._code_execution.tools.code_execution_tool import ShellWrap, State
from plugins._sandboxing.helpers import shell as sandbox_shell

HOOKS = "plugins._code_execution.extensions.python._functions.agent.AgentContext"
# Like the sandbox launcher: the guest runs in its own session and only SIGTERM lets the launcher stop it.
LAUNCHER = (
    "import signal, subprocess\n"
    "guest = subprocess.Popen(['/bin/bash', '--noprofile', '--norc', '-i'], start_new_session=True)\n"
    "signal.signal(signal.SIGTERM, lambda *_: guest.kill())\n"
    "guest.wait()\n"
)


def gone(pid):
    try:
        with open(f"/proc/{pid}/stat") as stat:
            return stat.read().rsplit(")", 1)[1].split()[0] == "Z"
    except FileNotFoundError:
        return True


class FakeAgent:
    def __init__(self, shell):
        self.data = {"_cet_state": State(shells={0: ShellWrap(0, shell, False)})}

    def get_data(self, key):
        return self.data.get(key)

    def set_data(self, key, value):
        self.data[key] = value


@pytest.mark.parametrize("operation", ["remove", "reset"])
def test_removed_or_reset_chat_kills_every_agents_shells(tmp_path, monkeypatch, operation):
    manager = SimpleNamespace(
        config=SimpleNamespace(instances_dir=tmp_path),
        interactive_command=lambda name, cwd=None: [sys.executable, "-c", LAUNCHER],
    )
    monkeypatch.setattr(sandbox_shell, "get_manager", lambda **kwargs: manager)
    monkeypatch.setattr(sandbox_shell, "ensure_running", lambda *args, **kwargs: None)
    monkeypatch.setattr(sandbox_shell, "workdir", lambda *args, **kwargs: None)

    async def run():
        local, sandbox = LocalInteractiveSession(cwd=str(tmp_path)), sandbox_shell.SandboxInteractiveSession("test")
        await local.connect()
        await sandbox.connect()
        processes = [local.session._proc, sandbox._proc]
        launcher = sandbox._proc.pid
        with open(f"/proc/{launcher}/task/{launcher}/children") as children:
            [guest] = map(int, children.read().split())
        agent0, subordinate = FakeAgent(local), FakeAgent(sandbox)
        agent0.data[Agent.DATA_NAME_SUBORDINATE] = subordinate
        context = SimpleNamespace(id="shell-cleanup", agent0=agent0)

        hook = importlib.import_module(f"{HOOKS}.{operation}.start._10_kill_shells")
        Hook = next(v for k, v in vars(hook).items() if k.startswith("KillShells"))
        if operation == "remove":
            monkeypatch.setitem(AgentContext._contexts, context.id, context)
            Hook(None).execute(data={"args": (context.id,)})
        else:
            Hook(None).execute(data={"args": (context,)})

        await asyncio.wait_for(asyncio.gather(*(p.wait() for p in processes)), 5)
        assert [agent0.get_data("_cet_state"), subordinate.get_data("_cet_state")] == [None, None]
        assert local.session is None and sandbox._master_fd is None
        for process in processes:
            with pytest.raises(ProcessLookupError):
                os.kill(process.pid, 0)
        for _ in range(50):
            if gone(guest):
                break
            await asyncio.sleep(0.1)
        assert gone(guest)

    asyncio.run(run())
