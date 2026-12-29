import codecs
import io
import asyncio, os, sys, platform, errno, signal

from helpers.strings import bounded_terminal_output

_IS_WIN = platform.system() == "Windows"
if _IS_WIN:
    import winpty  # pip install pywinpty # type: ignore
    import msvcrt

_CLOSE_TIMEOUT_SECONDS = 2


def _reconfigure_stream_errors(stream) -> None:
    reconfigure = getattr(stream, "reconfigure", None)
    if not callable(reconfigure):
        return
    try:
        reconfigure(errors="replace")
    except io.UnsupportedOperation:
        # An embedding process may already have read from stdin.
        pass


#  Make stdin / stdout tolerant to broken UTF-8 so input() never aborts
_reconfigure_stream_errors(sys.stdin)
_reconfigure_stream_errors(sys.stdout)


# ──────────────────────────── PUBLIC CLASS ────────────────────────────


class TTYSession:
    def __init__(self, cmd, *, cwd=None, env=None, encoding="utf-8", echo=False, launcher=False):
        if launcher and not isinstance(cmd, (list, tuple)):
            raise TypeError("Sandbox launcher requires an argument list")
        self.launcher = launcher
        self.cmd = cmd if launcher or isinstance(cmd, str) else " ".join(cmd)
        self.cwd = cwd
        self.env = env or os.environ.copy()
        self.encoding = encoding
        self.echo = echo  # ← store preference
        self._proc = None
        self._buf: asyncio.Queue = None  # type: ignore
        self._pump_task = None
        self._pty_master = None
        self._pty_master_ref = None

    def __del__(self):
        # Explicit close owns async cleanup; destruction must not reenter the loop.
        try:
            self.kill()
        except Exception:
            pass

    # ── user-facing coroutines ────────────────────────────────────────
    async def start(self):
        self._buf = asyncio.Queue(maxsize=256)
        if _IS_WIN:
            self._proc = await _spawn_winpty(
                self.cmd, self.cwd, self.env, self.echo
            )  # ← pass echo
        else:
            self._proc = await _spawn_posix_pty(
                self.cmd, self.cwd, self.env, self.echo
            )  # ← pass echo
            self._pty_master_ref = getattr(self._proc, "_pty_master_ref", None)
            self._pty_master = (
                self._pty_master_ref.get("fd")
                if self._pty_master_ref is not None
                else getattr(self._proc, "_pty_master", None)
            )
        self._pump_task = asyncio.create_task(self._pump_stdout())

    async def close(self):
        # Cancel the pump task if it exists
        if self._pump_task:
            self._pump_task.cancel()
            try:
                await self._pump_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        # Terminate the process if it exists
        if self._proc:
            if getattr(self._proc, "returncode", None) is None:
                self._signal_process()
            # Interactive shells ignore TERM but leave when their terminal hangs up.
            self._release_pty_master()
            try:
                await asyncio.wait_for(self._proc.wait(), _CLOSE_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                self._signal_process(force=not self.launcher)
                try:
                    await asyncio.wait_for(self._proc.wait(), _CLOSE_TIMEOUT_SECONDS)
                except Exception:
                    pass
            except Exception:
                pass

        self._proc = None
        self._pump_task = None

    def _signal_process(self, force=False):
        if self._proc is None:
            return
        try:
            if _IS_WIN:
                if force:
                    self._proc.kill()
                else:
                    self._proc.terminate()
                return
            os.killpg(self._proc.pid, signal.SIGKILL if force else signal.SIGTERM)
        except ProcessLookupError:
            pass
        except Exception:
            try:
                if force:
                    self._proc.kill()
                else:
                    self._proc.terminate()
            except Exception:
                pass

    def _release_pty_master(self):
        """Release the POSIX PTY master exactly once.

        The fd number is invalidated before os.close() so that a concurrent or
        later cleanup path cannot close the same integer after the OS has reused
        it for another file/socket.
        """
        ref = self._pty_master_ref
        master = ref.get("fd") if ref is not None else self._pty_master
        if master is None:
            self._pty_master = None
            return
        if ref is not None:
            ref["fd"] = None
        self._pty_master = None
        try:
            loop = asyncio.get_running_loop()
            loop.remove_reader(master)
        except Exception:
            pass
        try:
            os.close(master)
        except OSError:
            pass
        self._pty_master_ref = None

    async def send(self, data: str | bytes):
        if self._proc is None:
            raise RuntimeError("TTYSpawn is not started")
        if not _IS_WIN:
            master = (
                self._pty_master_ref.get("fd")
                if self._pty_master_ref is not None
                else self._pty_master
            )
            if master is None:
                raise RuntimeError("TTYSpawn PTY is closed")
        if getattr(self._proc, "returncode", None) is not None:
            raise RuntimeError("TTYSpawn process has exited")
        if isinstance(data, str):
            data = data.encode(self.encoding)
        try:
            self._proc.stdin.write(data)  # type: ignore
            await self._proc.stdin.drain()  # type: ignore
        except asyncio.CancelledError:
            # Discard only an incomplete POSIX command, not a fully drained send.
            if not _IS_WIN and self._proc and self._proc.stdin._buffer:
                self.kill()
                self._proc.stdin._buffer.clear()
            raise
        except OSError as e:
            if e.errno in (errno.EBADF, errno.EIO, errno.EINVAL):
                self._release_pty_master()
                raise RuntimeError("TTYSpawn PTY is closed") from e
            raise

    async def sendline(self, line: str):
        await self.send(line + "\n")

    async def wait(self):
        if self._proc is None:
            raise RuntimeError("TTYSpawn is not started")
        return await self._proc.wait()

    def is_terminated(self) -> bool:
        """Return whether the managed shell process has exited."""
        return self._proc is None or getattr(self._proc, "returncode", None) is not None

    def is_raw(self) -> bool:
        """Return whether the program in front reads single keys, as ssh and interactive shells do."""
        master = self._pty_master_ref and self._pty_master_ref.get("fd")
        if master is None:
            return False
        import termios

        return not termios.tcgetattr(master)[3] & termios.ICANON

    def get_exit_code(self) -> int | None:
        """Return the managed shell exit code when it is already available."""
        if self._proc is None:
            return None
        return getattr(self._proc, "returncode", None)

    def kill(self):
        """Stop the running child process without waiting for it.

        This is best-effort: if the process has already terminated (which can
        happen if *close()* was called elsewhere or the child exited by
        itself) we silently ignore the *ProcessLookupError* raised by
        *asyncio.subprocess.Process.kill()*. This prevents race conditions
        where multiple coroutines attempt to close the same session.
        """
        if self._proc is None:
            # Already closed or never started – nothing to do
            return

        if self._pump_task and not self._pump_task.done():
            loop = self._pump_task.get_loop()
            if not loop.is_closed():
                loop.call_soon_threadsafe(self._pump_task.cancel)

        # Only attempt to kill if the process is still running
        if getattr(self._proc, "returncode", None) is None:
            # Killed outright, a sandbox launcher would orphan its guest and Bash its background jobs.
            self._signal_process(force=_IS_WIN)
        self._release_pty_master()

    async def read(self, timeout=None):
        # Return any decoded text the child produced, or None on timeout
        try:
            return await asyncio.wait_for(self._buf.get(), timeout)
        except asyncio.TimeoutError:
            return None

    # backward-compat alias:
    readline = read

    async def read_full_until_idle(self, idle_timeout, total_timeout, *, first_timeout=None):
        # Collect child output using iter_until_idle to avoid duplicate logic
        return "".join(
            [
                chunk
                async for chunk in self.read_chunks_until_idle(
                    idle_timeout, total_timeout, first_timeout=first_timeout
                )
            ]
        )

    async def read_chunks_until_idle(self, idle_timeout, total_timeout, *, first_timeout=None):
        # Yield each chunk as soon as it arrives until idle or total timeout
        import time

        start = time.monotonic()
        while True:
            if time.monotonic() - start > total_timeout:
                break
            chunk = await self.read(timeout=first_timeout or idle_timeout)
            first_timeout = None
            if chunk is None:
                break
            yield chunk

    # ── internal: stream raw output into the queue ────────────────────
    async def _pump_stdout(self):
        if self._proc is None:
            raise RuntimeError("TTYSpawn is not started")
        reader = self._proc.stdout
        decode = codecs.getincrementaldecoder(self.encoding)("replace").decode
        while True:
            chunk = await reader.read(4096)
            text = decode(chunk, final=not chunk)
            if text:
                # A session may keep printing after the tool handed control back.
                if self._buf.full():
                    pending = "".join(self._buf.get_nowait() for _ in range(self._buf.qsize()))
                    text = bounded_terminal_output(pending + text)
                self._buf.put_nowait(text)
            if not chunk:
                break


# ──────────────────────────── POSIX IMPLEMENTATION ────────────────────


async def _spawn_posix_pty(cmd, cwd, env, echo):
    import pty, asyncio, os, termios

    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (25, 80))  # match winpty; a 0x0 pty makes spinner CLIs loop
    os.set_blocking(master, False)

    # ── Disable ECHO on the slave side if requested ──
    if not echo:
        attrs = termios.tcgetattr(slave)
        attrs[3] &= ~termios.ECHO  # lflag
        termios.tcsetattr(slave, termios.TCSANOW, attrs)

    try:
        options = dict(stdin=slave, stdout=slave, stderr=slave, cwd=cwd,
                       env=env, close_fds=True, start_new_session=True)
        if isinstance(cmd, str):
            proc = await asyncio.create_subprocess_shell(cmd, **options)
        else:
            proc = await asyncio.create_subprocess_exec(*cmd, **options)
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)

    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    master_ref = {"fd": master}

    def _release_master_fd():
        cur = master_ref.get("fd")
        if cur is None:
            return
        # Invalidate before close so later cleanup cannot close a reused fd.
        master_ref["fd"] = None
        try:
            proc._pty_master = None  # type: ignore[attr-defined]
        except Exception:
            pass
        try:
            loop.remove_reader(cur)
        except Exception:
            pass
        try:
            os.close(cur)
        except OSError:
            pass

    def _on_data():
        cur = master_ref.get("fd")
        if cur is None:
            reader.feed_eof()
            return
        try:
            data = os.read(cur, 1 << 16)
        except BlockingIOError:
            return
        except OSError as e:
            if e.errno != errno.EIO:  # EIO == EOF on some systems
                raise
            data = b""
        if data:
            reader.feed_data(data)
        else:
            reader.feed_eof()
            _release_master_fd()

    loop.add_reader(master, _on_data)

    class _Stdin:
        def __init__(self):
            self._buffer = bytearray()

        def write(self, d):
            if master_ref.get("fd") is None:
                raise OSError(errno.EBADF, "PTY master closed")
            self._buffer.extend(d)

        async def drain(self):
            try:
                while self._buffer:
                    cur = master_ref.get("fd")
                    if cur is None:
                        raise OSError(errno.EBADF, "PTY master closed")
                    try:
                        written = os.write(cur, self._buffer[:65536])
                    except BlockingIOError:
                        await asyncio.sleep(0.01)
                    else:
                        del self._buffer[:written]
                        await asyncio.sleep(0)
            except Exception:
                self._buffer.clear()
                raise

    proc.stdin = _Stdin()  # type: ignore
    proc.stdout = reader
    proc._pty_master = master  # type: ignore[attr-defined]
    proc._pty_master_ref = master_ref  # type: ignore[attr-defined]
    return proc


# ──────────────────────────── WINDOWS IMPLEMENTATION ──────────────────


async def _spawn_winpty(cmd, cwd, env, echo):
    # Clean PowerShell startup: no logo, no profile, bypass execution policy for deterministic behavior
    if cmd.strip().lower().startswith("powershell"):
        if "-nolog" not in cmd.lower():
            cmd = cmd.replace("powershell.exe", "powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass", 1)

    cols, rows = 80, 25
    child = winpty.PtyProcess.spawn(cmd, dimensions=(rows, cols), cwd=cwd or os.getcwd(), env=env) # type: ignore

    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()

    async def _on_data():
        while child.isalive():
            try:
                # Run blocking read in executor to not block event loop
                data = await loop.run_in_executor(None, child.read, 1 << 16)
                if data:
                    reader.feed_data(data.encode('utf-8') if isinstance(data, str) else data)
            except EOFError:
                break
            except Exception:
                await asyncio.sleep(0.01)
        reader.feed_eof()

    # Start pumping output in background
    asyncio.create_task(_on_data())

    class _Stdin:
        def write(self, d):
            # Use winpty's write method, not os.write
            if isinstance(d, bytes):
                d = d.decode('utf-8', errors='replace')
            # Windows needs \r\n for proper line endings
            if _IS_WIN:
              d = d.replace('\n', '\r\n')
            child.write(d)

        async def drain(self):
            await asyncio.sleep(0.01)  # Give write time to complete

    class _Proc:
        def __init__(self):
            self.stdin = _Stdin()  # type: ignore
            self.stdout = reader
            self.pid = child.pid
            self.returncode = None

        async def wait(self):
            while child.isalive():
                await asyncio.sleep(0.2)
            self.returncode = 0
            return 0

        def terminate(self):
            if child.isalive():
                child.terminate()

        def kill(self):
            if child.isalive():
                child.kill(signal.SIGTERM)

    return _Proc()


# ───────────────────────── INTERACTIVE DRIVER ─────────────────────────
if __name__ == "__main__":

    async def interactive_shell():
        shell_cmd, prompt_hint = ("powershell.exe", ">") if _IS_WIN else ("/bin/bash", "$")

        # echo=False → suppress the shell’s own echo of commands
        term = TTYSession(shell_cmd)
        await term.start()

        timeout = 1.0

        print(f"Connected to {shell_cmd}.")
        print("Type commands for the shell.")
        print("• /t=<seconds>  → change idle timeout")
        print("• /exit         → quit helper\n")

        await term.sendline(" ")
        print(await term.read_full_until_idle(timeout, timeout), end="", flush=True)

        while True:
            try:
                user = input(f"(timeout={timeout}) {prompt_hint} ")
            except (EOFError, KeyboardInterrupt):
                print("\nLeaving…")
                break

            if user.lower() == "/exit":
                break
            if user.startswith("/t="):
                try:
                    timeout = float(user.split("=", 1)[1])
                    print(f"[helper] idle timeout set to {timeout}s")
                except ValueError:
                    print("[helper] invalid number")
                continue

            idle_timeout = timeout
            total_timeout = 10 * idle_timeout
            if user == "":
                # Just read output, do not send empty line
                async for chunk in term.read_chunks_until_idle(
                    idle_timeout, total_timeout, first_timeout=first_timeout
                ):
                    print(chunk, end="", flush=True)
            else:
                await term.sendline(user)
                async for chunk in term.read_chunks_until_idle(
                    idle_timeout, total_timeout, first_timeout=first_timeout
                ):
                    print(chunk, end="", flush=True)

        await term.sendline("exit")
        await term.wait()

    asyncio.run(interactive_shell())
