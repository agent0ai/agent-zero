import asyncio
import sys

import pytest

from helpers.mcp_handler import MCPConfig
from plugins._a0_connector.helpers import mcp_relay

_SERVER = """
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("echo")
@mcp.tool()
def shout(text: str) -> str:
    return text.upper()
mcp.run()
"""


class _Host:
    """Stands in for the A0 CLI: runs the named process and answers process ops."""

    def __init__(self):
        self.process = None
        self.actions = []

    async def op(self, sid, context_id, action, **fields):
        self.actions.append(action)
        if action == "start":
            self.process = await asyncio.create_subprocess_exec(
                sys.executable, "-c", _SERVER,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            return {"ok": True, "process_id": "p1"}
        if action == "write":
            self.process.stdin.write(fields["data"].encode())
            await self.process.stdin.drain()
            return {"ok": True}
        if action == "read":
            line = await self.process.stdout.readline()
            return {"ok": True, "data": line.decode(), "eof": not line}
        self.process.kill()
        await self.process.wait()
        return {"ok": True}


def test_relayed_server_lists_and_calls_tools_over_process_ops(monkeypatch):
    host = _Host()
    monkeypatch.setattr(mcp_relay, "process_op", host.op)
    monkeypatch.setattr(mcp_relay, "context_process_sids", lambda context_id: {"echo": "sid-1"})
    server = mcp_relay.MCPServerRelay("ctx", "echo")

    async def run():
        await server.initialize()
        return await server.call_tool("shout", {"text": "hi"})

    result = asyncio.run(run())

    assert server.get_error() == ""
    assert [tool["name"] for tool in server.get_tools()] == ["shout"]
    assert result.content[0].text == "HI"
    assert host.actions[0] == "start" and host.actions[-1] == "stop"


def test_merge_adds_editor_servers_once_and_keeps_base_names(monkeypatch):
    sids = {"fs": "sid-1", "base": "sid-1"}
    monkeypatch.setattr(mcp_relay, "context_process_sids", lambda context_id: dict(sids))
    monkeypatch.setattr(mcp_relay.MCPServerRelay, "initialize", lambda self: asyncio.sleep(0))
    base = MCPConfig(servers_list=[])
    base.servers = [mcp_relay.MCPServerLocal({"name": "base", "command": "true"})]

    merged = mcp_relay.with_relayed_servers(base, "ctx")
    again = mcp_relay.with_relayed_servers(base, "ctx")
    sids["fs"] = "sid-2"
    reconnected = mcp_relay.with_relayed_servers(base, "ctx")
    sids.clear()

    assert [server.name for server in merged.servers] == ["base", "fs"]
    assert again is merged and reconnected is not merged
    assert mcp_relay.with_relayed_servers(base, "ctx") is base
    assert "ctx" not in mcp_relay._configs


@pytest.mark.parametrize("action", ["start", "read"])
def test_failed_process_ops_raise(monkeypatch, action):
    async def emit(*args, **kwargs):
        future = next(iter(mcp_relay_pending().values())).future
        future.get_loop().call_soon(future.set_result, {"ok": False, "error": "nope"})

    monkeypatch.setattr(mcp_relay, "emit_connector_event", emit)

    with pytest.raises(RuntimeError, match=f"Host process {action} failed: nope"):
        asyncio.run(mcp_relay.process_op("sid", "ctx", action))
    assert mcp_relay_pending() == {}


def mcp_relay_pending():
    from plugins._a0_connector.helpers import ws_runtime

    return ws_runtime._pending_exec_ops
