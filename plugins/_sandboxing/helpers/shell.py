from __future__ import annotations

import asyncio
import secrets

from plugins._code_execution.helpers.shell_local import LocalInteractiveSession
from plugins._code_execution.helpers.tty_session import TTYSession
from plugins._sandboxing.helpers.runtime import defaults, get_manager


class SandboxInteractiveSession(LocalInteractiveSession):
    """Persistent Bash session transported by a PRoot PTY."""

    def __init__(self, name: str, *, agent: object | None = None) -> None:
        super().__init__()
        self.name = name
        self.agent = agent

    @property
    def _proc(self):
        return self.session._proc if self.session else None

    @property
    def _master_fd(self):
        return self.session._pty_master if self.session else None

    async def connect(self) -> None:
        manager = get_manager(agent=self.agent)
        if (manager.config.instances_dir / self.name / "metadata.json").exists() and manager.inspect(self.name).service:
            raise RuntimeError("plugin service sandboxes are not agent execution destinations")
        _, _, network = defaults(agent=self.agent)
        await asyncio.to_thread(
            manager.ensure_running,
            self.name,
            network=network,
        )
        argv = await asyncio.to_thread(manager.interactive_command, self.name)
        self.session = TTYSession(argv, launcher=True)
        await self.session.start()
        if self.managed:
            await self._start_bash()
            return
        marker = f"a0-shell-ready-{secrets.token_hex(16)}"
        await self.session.sendline(f"printf '\\n{marker}\\n'")
        output = ""
        deadline = asyncio.get_running_loop().time() + 30
        while asyncio.get_running_loop().time() < deadline:
            output += await self.session.read_full_until_idle(0.1, 1)
            if marker in output and output.split(marker, 1)[1].strip():
                return
            if self.is_terminated():
                raise RuntimeError("Sandbox shell exited during startup")
        raise RuntimeError("Sandbox shell did not become ready")

    async def send_command(self, command: str) -> None:
        await asyncio.to_thread(get_manager(agent=self.agent).touch, self.name)
        await super().send_command(command)
