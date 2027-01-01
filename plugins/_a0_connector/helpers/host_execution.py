"""Shell transport for commands on the connected host."""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from helpers.strings import bounded_terminal_output
from helpers.tool import Response, coerce_bool
from helpers.ws_manager import (
    ConnectionNotFoundError,
    WsPayloadTooLargeError,
    get_shared_ws_manager,
)

from plugins._a0_connector.helpers.exec_config import build_exec_config
from plugins._a0_connector.helpers.ws_runtime import (
    clear_pending_exec_op,
    emit_connector_event,
    remote_exec_metadata_for_sid,
    remote_file_metadata_for_sid,
    remote_tool_sids_for_context,
    select_remote_exec_target_sid,
    store_pending_exec_op,
)


EXEC_OP_TRANSPORT_GRACE = 15.0
EXEC_OP_DEFAULT_TIMEOUT = 120.0
EXEC_OP_EVENT = "connector_exec_op"
_TIMEOUT_KEYS = (
    "first_output_timeout",
    "between_output_timeout",
    "max_exec_timeout",
    "dialog_timeout",
)


class HostExecution:
    """Send shell-backed frontend execution operations to the connected CLI machine."""

    def __init__(self, agent, args, *, allow_running=False, on_output: Callable[[str], Awaitable[None]] | None = None):
        self.agent = agent
        self.args = args
        self._allow_running = allow_running
        self._on_output = on_output

    @staticmethod
    def _runtime_requires_write_access(runtime: str) -> bool:
        return runtime in {"terminal", "python", "nodejs"}

    @staticmethod
    def _timeout_group_for_runtime(
        runtime: str,
        exec_config: dict[str, Any],
    ) -> dict[str, int] | None:
        if runtime == "output":
            source = exec_config.get("output_timeouts")
        elif runtime in {"terminal", "python", "nodejs"}:
            source = exec_config.get("code_exec_timeouts")
        else:
            return None

        if not isinstance(source, dict):
            return None

        timeouts: dict[str, int] = {}
        for key in _TIMEOUT_KEYS:
            try:
                timeouts[key] = max(0, int(source[key]))
            except (KeyError, TypeError, ValueError):
                return None
        return timeouts

    @staticmethod
    def _wait_timeout_for_runtime(runtime: str, exec_config: dict[str, Any]) -> float:
        timeouts = HostExecution._timeout_group_for_runtime(runtime, exec_config)
        if not timeouts:
            return EXEC_OP_DEFAULT_TIMEOUT
        return max(float(value) for value in timeouts.values()) + EXEC_OP_TRANSPORT_GRACE

    async def execute(self, **kwargs: Any) -> Response:
        action = str(self.args.get("action", "")).strip().lower()
        if action not in {"terminal", "python", "nodejs", "input", "output"}:
            return Response(
                message="action is required (terminal, python, nodejs, input, output)",
                break_loop=False,
            )
        wire_runtime = "terminal" if action == "input" else action

        context_id = self.agent.context.id
        candidates = remote_tool_sids_for_context(context_id)
        require_writes = self._runtime_requires_write_access(wire_runtime)
        sid = select_remote_exec_target_sid(context_id, require_writes=require_writes)
        if not sid:
            exec_enabled = False
            write_blocked = False
            for candidate_sid in candidates:
                exec_metadata = remote_exec_metadata_for_sid(candidate_sid)
                if exec_metadata is None or not exec_metadata.get("enabled"):
                    continue
                exec_enabled = True
                if not require_writes:
                    break
                file_metadata = remote_file_metadata_for_sid(candidate_sid)
                if file_metadata is None or (
                    not file_metadata.get("enabled", True)
                    or not file_metadata.get("write_enabled")
                ):
                    write_blocked = True

            return Response(
                message=(
                    "host execution: no connected CLI currently allows "
                    "shell-backed execution that may modify local files. Press F3 to switch "
                    "the CLI to Read&Write. `action=output` remains "
                    "available for existing sessions."
                    if candidates and require_writes and exec_enabled and write_blocked
                    else "host execution: no connected CLI currently has "
                    "remote execution enabled. Connect the CLI and press F4 to switch exec on."
                    if candidates
                    else "host execution: no CLI client connected to Agent Zero. "
                    "Make sure the CLI is connected to this instance."
                ),
                break_loop=False,
            )

        try:
            session = int(self.args.get("session", 0) or 0)
        except (TypeError, ValueError):
            return Response(
                message="session must be an integer",
                break_loop=False,
            )

        op_id = str(uuid.uuid4())
        payload: dict[str, Any] = {
            "op_id": op_id,
            "runtime": wire_runtime,
            "session": session,
            "context_id": context_id,
        }
        if coerce_bool(self.args.get("reset"), False):
            payload["reset"] = True

        if wire_runtime in {"terminal", "python", "nodejs"}:
            code = self.args.get("code")
            if code is None or (not self._allow_running and action != "input" and not str(code).strip()):
                return Response(
                    message=f"code is required for action={action}",
                    break_loop=False,
                )
            payload["code"] = str(code)
            if self._allow_running or action == "input":
                payload["allow_running"] = True

        if self._on_output:
            payload["stream"] = True

        exec_config = build_exec_config(agent=self.agent)
        if timeouts := self._timeout_group_for_runtime(wire_runtime, exec_config):
            payload["timeouts"] = timeouts
        wait_timeout = self._wait_timeout_for_runtime(wire_runtime, exec_config)

        streamed = ""

        async def on_output(output: str, append: bool) -> None:
            nonlocal streamed
            streamed = bounded_terminal_output(streamed + output if append else output)
            await self._on_output(streamed)

        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        store_pending_exec_op(
            op_id,
            sid=sid,
            future=future,
            loop=loop,
            context_id=context_id,
            on_output=on_output if self._on_output else None,
        )

        try:
            await emit_connector_event(
                sid,
                EXEC_OP_EVENT,
                payload,
                handler_id=f"{self.__class__.__module__}.{self.__class__.__name__}",
                manager=get_shared_ws_manager(),
            )
            result = await asyncio.wait_for(future, timeout=wait_timeout)
        except WsPayloadTooLargeError as exc:
            clear_pending_exec_op(op_id)
            return Response(message=str(exc), break_loop=False)
        except ConnectionNotFoundError:
            clear_pending_exec_op(op_id)
            return Response(
                message=(
                    "host execution: the selected CLI client disconnected before "
                    "the execution request could be delivered"
                ),
                break_loop=False,
            )
        except asyncio.TimeoutError:
            clear_pending_exec_op(op_id)
            return Response(
                message=(
                    "host execution: timed out waiting for CLI to respond "
                    f"to action={action!r} in session {session} after "
                    f"{wait_timeout:g} seconds"
                ),
                break_loop=False,
            )
        except Exception as exc:
            clear_pending_exec_op(op_id)
            return Response(
                message=f"host execution: error sending exec_op: {exc}",
                break_loop=False,
            )
        finally:
            clear_pending_exec_op(op_id)

        return Response(
            message=self._extract_result(result, action, session),
            break_loop=False,
        )

    async def reset_session(self, session: int) -> None:
        context_id = self.agent.context.id
        sid = select_remote_exec_target_sid(context_id, require_writes=False)
        if not sid:
            return
        op_id = str(uuid.uuid4())
        payload: dict[str, Any] = {
            "op_id": op_id,
            "runtime": "reset",
            "session": session,
            "context_id": context_id,
        }
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        store_pending_exec_op(
            op_id, sid=sid, future=future, loop=loop, context_id=context_id
        )
        try:
            await emit_connector_event(
                sid,
                EXEC_OP_EVENT,
                payload,
                handler_id=f"{self.__class__.__module__}.{self.__class__.__name__}",
                manager=get_shared_ws_manager(),
            )
            await asyncio.wait_for(future, timeout=EXEC_OP_DEFAULT_TIMEOUT)
        except Exception as exc:
            self.agent.context.log.log(
                type="warning", content=f"host session reset failed: {exc}"
            )
        finally:
            clear_pending_exec_op(op_id)

    def _extract_result(self, result: dict[str, Any], action: str, session: int) -> str:
        if not isinstance(result, dict):
            return f"Unexpected response format from CLI: {result!r}"

        ok = bool(result.get("ok"))
        data = result.get("result")
        error = result.get("error")

        if not ok:
            return (
                f"Error (action={action!r}, session={session}): "
                f"{error or 'Unknown error'}"
            )

        if not isinstance(data, dict):
            data = {}

        output = str(data.get("output") or data.get("text") or "").strip()
        message = str(data.get("message") or "").strip()
        running = bool(data.get("running"))

        parts: list[str] = []
        if message:
            parts.append(message)
        if output:
            parts.append(output)

        exit_code = data.get("exit_code")
        if not running and type(exit_code) is int and exit_code:
            parts.append(f"[SYSTEM: Command exited with code {exit_code}.]")

        if not parts:
            state = "running" if running else "completed"
            parts.append(f"Session {session} {state}.")

        return "\n\n".join(parts)
