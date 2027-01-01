import asyncio
import os
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from plugins._code_execution.helpers.tty_session import TTYSession
from plugins._code_execution.tools.code_execution_tool import CodeExecution, ExecutionDestination, _parse_config
from plugins._sandboxing.helpers.process import identity


@pytest.mark.asyncio
async def test_split_unicode_and_bounded_backlog():
    tty = TTYSession("bash")
    reader = asyncio.StreamReader()
    tty._proc = SimpleNamespace(stdout=reader, returncode=0)
    tty._buf = asyncio.Queue(maxsize=256)
    reader.feed_data(b"a" * 4095 + "€".encode())
    reader.feed_eof()
    await tty._pump_stdout()
    assert await tty.read() + await tty.read() == "a" * 4095 + "€"

    tty._proc.stdout = reader = asyncio.StreamReader()
    reader.feed_data(b"first" + b"x" * 3_000_000 + b"last")
    reader.feed_eof()
    await tty._pump_stdout()
    output = await tty.read_full_until_idle(0.01, 1)
    assert len(output) < 2_100_000 and "output shortened" in output
    assert output.startswith("first") and output.endswith("last")


@pytest.mark.asyncio
@pytest.mark.skipif(os.name == "nt", reason="Bash PTY")
@pytest.mark.parametrize("kind", ["local", "sandbox"])
async def test_managed_bash(kind, tmp_path):
    if kind == "sandbox" and os.getenv("A0_PROOT_INTEGRATION") != "1":
        pytest.skip("requires a disposable image with PRoot")
    state = {}
    agent = SimpleNamespace(
        agent_name="test", get_data=state.get, set_data=state.__setitem__,
        context=SimpleNamespace(get_data=state.get), config=SimpleNamespace(profile=""),
        handle_intervention=AsyncMock(),
        read_prompt=lambda name, **kw: kw.get("info", name + kw.get("status", "")),
    )
    tool = CodeExecution(agent, "code_execution_tool", "", {}, "", None)
    target = f"terminal-{uuid.uuid4().hex[:8]}"
    tool.destination = ExecutionDestination(kind, kind, kind, "", target=target)
    tool.log = SimpleNamespace(update=lambda **kwargs: None)
    tool.set_progress = AsyncMock()
    tool.ensure_cwd = AsyncMock(return_value=str(tmp_path))
    tool.format_command_for_output = lambda command: command[:25]
    cfg = _parse_config({"prompt_patterns": "fake@ci:/tmp[$]", "code_exec_max_exec_timeout": 10})

    async def run(command):
        return await tool.execute_terminal_command(cfg, 0, command)

    try:
        assert (await run("printf 'fake@ci:/tmp$\\n'; sleep 0.1; printf done")).endswith("done")
        assert "code 1" in await run("false")
        assert "code 2" in await run("echo 'unfinished")
        assert await run("cd /tmp\nexport X=kept\ncat <<'EOF'\n$HOME €\nEOF") == "$HOME €\n"
        assert await run('pwd; printf "$X"') == "/tmp\nkept"
        assert await run("x=" + "a"*120000 + "; echo ${#x}") == "120000\n"
        assert await run("stty size") == "25 80\n"
        assert await run("printf '\\342'; sleep 0.05; printf '\\202\\254'") == "€"
        cfg["code_exec_timeouts"]["first_output_timeout"] = 0
        assert "no_out_time" in await run("read answer; echo got-$answer")
        assert "running" in await run("echo must-not-run")
        cfg["code_exec_timeouts"]["first_output_timeout"] = 10
        tool.allow_running = True
        assert await run("yes") == "got-yes\n"
        tool.allow_running = False
        cfg["code_exec_timeouts"]["between_output_timeout"] = 0
        assert "started" in await run("echo started; sleep 30; echo unreachable")
        tool.allow_running = True
        interrupted = await run("\x03")
        assert "code 130" in interrupted and "\x1e" not in interrupted
        tool.allow_running = False
        assert await run("echo $X") == "kept\n"
        cfg["code_exec_timeouts"]["between_output_timeout"] = 10
        cfg["code_exec_timeouts"]["first_output_timeout"] = 0
        assert "no_out_time" in await run("sleep 0.4; echo late; false")
        result = await tool.get_terminal_output(cfg, session=0)
        assert "late" in result and "code 1" in result
        cfg["code_exec_timeouts"]["first_output_timeout"] = 10
        assert "exit code 3" in await run("exit 3")
        assert await run("echo ${X-unset}") == "unset\n"
        # A nested shell, like an ssh login, shows only its prompt and takes the next commands.
        started = asyncio.get_running_loop().time()
        assert "fake@ci:/tmp$" in await run("PS1='fake@ci:/tmp$ ' bash --norc")
        assert "in-/\n" in await run("cd /\necho in-$PWD")
        assert "exit" in await run("exit")
        assert asyncio.get_running_loop().time() - started < 5
        assert "code 1" in await run("echo out-$PWD; false")
        job = int((await run("sleep 20 & echo $!")).split()[-1])
        assert "exit code 4" in await run("set -e; (exit 4)")
        assert identity(job)
        assert await run("echo new") == "new\n"
        assert kind == "local" or not identity(job)
        if os.getenv("A0_PROOT_INTEGRATION") == "1":
            assert "py-ok" in await tool.execute_python_code(cfg, 0, "print('py-ok')")
            assert "js-ok" in await tool.execute_nodejs_code(cfg, 0, "console.log('js-ok')")
        await run("(sleep 0.3; echo bg-late) &")
        await asyncio.sleep(0.6)
        assert "bg-late" in await tool.get_terminal_output(cfg, session=0)
        assert "not_running" in await tool.get_terminal_output(cfg, session=1)
        await run("export X=old")
        await tool.prepare_state(session=0, reset=True)
        polled = asyncio.get_running_loop().time()
        assert await tool.get_terminal_output(cfg, session=0) == ""
        assert asyncio.get_running_loop().time() - polled < 5
        assert await run("echo ${X-unset}") == "unset\n"
        job = int((await run("sleep 60 & echo $!")).split()[-1])
        closing = asyncio.get_running_loop().time()
        await tool._shell_wrap(0).session.close()
        assert asyncio.get_running_loop().time() - closing < 1
        await asyncio.sleep(0.2)
        assert not identity(job)
    finally:
        if state:
            await tool._shell_wrap(0).session.close()
            if kind == "sandbox":
                from plugins._sandboxing.helpers.runtime import get_manager

                await asyncio.to_thread(get_manager(agent=agent).delete, target)
