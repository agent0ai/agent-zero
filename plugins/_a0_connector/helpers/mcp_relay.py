"""MCP servers that an editor sent over ACP, running on the A0 CLI host.

The CLI keeps each server's command line and environment; Agent Zero starts
them by name through the exec channel and speaks newline-delimited JSON-RPC
over long-polled stdio.
"""
from __future__ import annotations

import asyncio
import contextlib
import threading
import uuid
from contextlib import AsyncExitStack
from typing import Any

import anyio
from mcp import types
from mcp.shared.message import SessionMessage

from helpers.mcp_handler import MCPClientLocal, MCPConfig, MCPServerLocal, normalize_name
from plugins._a0_connector.helpers.ws_runtime import (
    clear_pending_exec_op,
    context_process_sids,
    emit_connector_event,
    store_pending_exec_op,
)

_READ_WAIT = 20.0
_OP_TIMEOUT = 30.0

_configs: dict[str, tuple[tuple, MCPConfig]] = {}
_configs_lock = threading.Lock()


async def process_op(sid: str, context_id: str, action: str, **fields: Any) -> dict[str, Any]:
    op_id = str(uuid.uuid4())
    loop = asyncio.get_running_loop()
    future: asyncio.Future[dict[str, Any]] = loop.create_future()
    store_pending_exec_op(op_id, sid=sid, future=future, loop=loop, context_id=context_id)
    payload = {"op_id": op_id, "runtime": "process", "action": action, "context_id": context_id, **fields}
    try:
        await emit_connector_event(sid, "connector_exec_op", payload, handler_id=__name__)
        result = await asyncio.wait_for(future, _READ_WAIT + _OP_TIMEOUT if action == "read" else _OP_TIMEOUT)
    finally:
        clear_pending_exec_op(op_id)
    if not result.get("ok"):
        raise RuntimeError(f"Host process {action} failed: {result.get('error') or 'unknown error'}")
    return result


class MCPClientRelay(MCPClientLocal):
    async def _create_stdio_transport(self, current_exit_stack: AsyncExitStack):
        server: MCPServerRelay = self.server  # type: ignore[assignment]
        sid = context_process_sids(server.context_id).get(server.process)
        if not sid:
            raise RuntimeError(f"No connected editor relays the MCP server '{server.process}'")

        async def op(action: str, **fields: Any) -> dict[str, Any]:
            return await process_op(sid, server.context_id, action, **fields)

        process_id = (await op("start", name=server.process))["process_id"]

        async def stop() -> None:
            with contextlib.suppress(Exception):
                await op("stop", process_id=process_id)

        current_exit_stack.push_async_callback(stop)
        read_send, read_receive = anyio.create_memory_object_stream[SessionMessage | Exception](0)
        write_send, write_receive = anyio.create_memory_object_stream[SessionMessage](0)

        async def host_to_session() -> None:
            pending = ""
            async with read_send:
                while True:
                    result = await op("read", process_id=process_id, wait=_READ_WAIT)
                    *lines, pending = (pending + str(result.get("data") or "")).split("\n")
                    for line in filter(str.strip, lines):
                        try:
                            await read_send.send(SessionMessage(types.JSONRPCMessage.model_validate_json(line)))
                        except ValueError as exc:
                            await read_send.send(exc)
                    if result.get("eof"):
                        return

        async def session_to_host() -> None:
            async with write_receive:
                async for message in write_receive:
                    data = message.message.model_dump_json(by_alias=True, exclude_none=True) + "\n"
                    await op("write", process_id=process_id, data=data)

        tasks = await current_exit_stack.enter_async_context(anyio.create_task_group())
        current_exit_stack.callback(tasks.cancel_scope.cancel)
        tasks.start_soon(host_to_session)
        tasks.start_soon(session_to_host)
        return read_receive, write_send


class MCPServerRelay(MCPServerLocal):
    context_id: str = ""
    process: str = ""

    def __init__(self, context_id: str, process: str):
        super().__init__({"name": process, "description": "Editor MCP server on the A0 CLI host", "type": "relay"})
        self.context_id = context_id
        self.process = process
        self._MCPServerLocal__client = MCPClientRelay(self)


def with_relayed_servers(base: MCPConfig, context_id: str) -> MCPConfig:
    """Add the editor's MCP servers for context_id to base; base servers win on name clashes."""
    taken = {server.name for server in base.servers}
    relayed = {name: sid for name, sid in context_process_sids(context_id).items() if normalize_name(name) not in taken}
    if not relayed:
        with _configs_lock:
            _configs.pop(context_id, None)
        return base

    # Server identities catch in-place settings updates; sids catch editor reconnects.
    key = (tuple(map(id, base.servers)), tuple(sorted(relayed.items())))
    with _configs_lock:
        cached = _configs.get(context_id)
        if cached and cached[0] == key:
            return cached[1]

    servers = [MCPServerRelay(context_id, name) for name in sorted(relayed)]

    async def initialize() -> None:
        await asyncio.gather(*(server.initialize() for server in servers))

    asyncio.run(initialize())
    config = MCPConfig(servers_list=[], config_scope=base.config_scope)
    config.servers = [*base.servers, *servers]
    config.disconnected_servers = base.disconnected_servers
    with _configs_lock:
        _configs[context_id] = (key, config)
    return config
