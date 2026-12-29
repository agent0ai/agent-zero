import asyncio
import os
import re
import secrets
import shlex
from typing import Optional, Tuple
from helpers import runtime
from helpers.strings import bounded_terminal_output, clean_string
from plugins._code_execution.helpers import tty_session


def disable_pagers_in_env(env: dict | None = None) -> dict:
    """Return a copy of ``env`` with terminal pagers disabled.

    Commands such as ``git diff``/``git log`` detect a TTY and pipe their output
    through a pager (``more``/``less``). The non-interactive shells created by
    the code execution tool never receive any user input, so the pager blocks
    forever and spins at 100% CPU per process. Pointing the pager variables at
    ``cat`` lets the output stream through instead. See issue #1697.
    """
    env = dict(env if env is not None else os.environ)
    env["PAGER"] = "cat"
    env["GIT_PAGER"] = "cat"
    return env


def bash_script(command: str) -> str:
    """Parse as a single Bash input, including malformed scripts and long lines."""
    raw = command.encode()
    if b"\0" in raw:
        raise ValueError("Shell commands cannot contain NUL bytes")
    if len(raw) < 900 and command.isprintable():
        return "builtin eval -- " + shlex.quote(command)
    # Quoted bytes keep control characters out of the PTY and stay below MAX_CANON.
    chunks = (raw[i:i+768] for i in range(0, len(raw), 768))
    words = ("$'\\x" + part.hex(" ").replace(" ", "\\x") + "'" for part in chunks)
    return "builtin eval -- " + "\\\n".join(words)


class LocalInteractiveSession:
    def __init__(self, cwd: str|None = None):
        self.session: tty_session.TTYSession|None = None
        self.full_output = ''
        self.cwd = cwd
        self._clean_output = ""
        self.managed = False
        self.marker = None
        self.status = None
        self.exited = False
        self._pending = ""

    def __del__(self):
        try:
            if self.session:
                self.session.kill()
        except Exception:
            pass

    def kill(self):
        """Release the shell without an event loop, as discarded chats need."""
        session, self.session = self.session, None
        try:
            if session:
                session.kill()
        except Exception:
            pass

    async def connect(self):
        executable = runtime.get_terminal_executable()
        bash = self.managed and os.path.basename(executable) == "bash"
        # Replace /bin/sh so its signal status cannot hide Bash's eventual exit code.
        self.session = tty_session.TTYSession(
            "exec " + shlex.quote(executable) if bash else executable,
            cwd=self.cwd,
            env=disable_pagers_in_env(),
        )
        await self.session.start()
        if bash:
            await self._start_bash()
        else:
            await self.session.read_full_until_idle(idle_timeout=1, total_timeout=1)

    async def _start_bash(self):
        # PROMPT_COMMAND survives changes to PS1 (e.g. activating a virtualenv).
        token = secrets.token_hex(16)
        self.marker = re.compile(r"\x1e" + token + r":(\d+)(x?)\x1f")
        # Background jobs can keep the terminal open after Bash exits, so it reports that too.
        await self.session.sendline(
            f"""trap 'builtin printf "\\036{token}:%dx\\037" "$?"' EXIT; """
            "set +o history; set +o emacs; set +o vi; PS2=; unset PROMPT_COMMAND; "
            f"""PROMPT_COMMAND='builtin printf "\\036{token}:%d\\037" "$?"; PS1='"""
        )
        output = ""
        async with asyncio.timeout(30):
            while not self.marker.search(output):
                if self.is_terminated():
                    raise RuntimeError("Bash exited during startup")
                output = (output + (await self.session.read(timeout=0.1) or ""))[-4096:]
        # A fresh shell has nothing to wait for; polls return at once.
        self.status = int(self.marker.search(output)[1])

    async def close(self):
        if self.session:
            session = self.session
            self.session = None
            try:
                await session.close()
            except Exception:
                try:
                    session.kill()
                except Exception:
                    pass

    async def send_command(self, command: str):
        if not self.session:
            raise Exception("Shell not connected")
        self.full_output = self._clean_output = ""
        self.status = None
        if self.marker and command == "\x03":
            # An extra newline would submit a second command after the interrupt.
            await self.session.send(command)
        else:
            await self.session.sendline(command)

    def is_terminated(self) -> bool:
        return self.session is None or self.exited or self.session.is_terminated()

    def in_nested_shell(self) -> bool:
        """Whether an ssh login or another shell has the terminal: it shows its prompt, never the marker."""
        return self.status is None and self.session is not None and self.session.is_raw()

    def get_exit_code(self) -> int | None:
        if not self.session:
            return None
        return self.status if self.exited else self.session.get_exit_code()
 
    async def read_output(self, timeout: float = 0, reset_full_output: bool = False) -> Tuple[str, Optional[str]]:
        if not self.session:
            raise Exception("Shell not connected")

        if reset_full_output:
            self.full_output = self._clean_output = ""

        partial = await self.session.read_full_until_idle(
            idle_timeout=0.01, total_timeout=timeout, first_timeout=min(timeout, 0.1)
        )
        if self.marker:
            partial = self._pending + partial
            self._pending = ""
            if match := self.marker.search(partial):
                self.status, self.exited = int(match[1]), bool(match[2])
                partial = self.marker.sub("", partial)
            # The marker can span reads, even across a timeout and an output poll.
            pos = partial.rfind("\x1e")
            if pos >= 0 and len(partial) - pos < 39:
                self._pending, partial = partial[pos:], partial[:pos]
        if partial:
            self.full_output = bounded_terminal_output(self.full_output + partial)
            self._clean_output = clean_string(self.full_output)
        return self._clean_output, clean_string(partial) or None
