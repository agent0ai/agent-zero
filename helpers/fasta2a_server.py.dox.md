# fasta2a_server.py DOX

## Purpose

- Own the `fasta2a_server.py` helper module.
- This module serves Agent Zero through a dynamic A2A proxy.
- Keep this file-level DOX profile synchronized with `fasta2a_server.py` because this directory is intentionally flat.

## Ownership

- `fasta2a_server.py` owns the runtime implementation.
- `fasta2a_server.py.dox.md` owns durable notes about responsibilities, contracts, side effects, and verification for that implementation.
- Classes:
- `AgentZeroStorage` (`InMemoryStorage`)
  - `async submit_task(self, context_id, message)`
  - `async update_task(self, task_id, state, new_artifacts=..., new_messages=...)`
- `AgentZeroFastA2A` (`FastA2A`)
  - `async _agent_card_endpoint(self, request: Request) -> StarletteResponse`
  - `async _agent_run_endpoint(self, request: Request) -> StarletteResponse`
- `AgentZeroWorker` (`Worker`)
  - `async run_task(self, params: Any) -> None`
  - `async cancel_task(self, params: Any) -> None`
  - `build_message_history(self, history: List[Any]) -> List[Message]`
  - `build_artifacts(self, result: Any) -> List[Artifact]`
- `DynamicA2AProxy` (no explicit base class)
  - `get_instance()`
  - `reconfigure(self, token: str)`
- Top-level functions:
- `_jsonrpc_error(body, error) -> JSONResponse`: Map a request validation failure to a JSON-RPC error with the request id when readable.
- `_stamp(task)`: Set the task status timestamp to the current UTC time with an explicit offset.
- `_token_matches(given, expected) -> bool`: Constant-time token comparison for the URL, Bearer, and API-key forms.
- `_request_receive(receive, project_name)`: Buffer a POST body and deliver it once, with the URL project in `params.message.metadata` and a `text/plain` default for a `configuration` that omits `acceptedOutputModes` (optional in A2A 1.0, required by fasta2a, datalayer/fasta2a#74). Unparseable bodies pass through unchanged.
- `is_available()`: Check if FastA2A is available and properly configured.
- `get_proxy()`: Get the FastA2A proxy instance.
- Notable constants/configuration names: `_PRINTER`.

## Runtime Contracts

- Helper modules own reusable framework APIs and must preserve public callers unless all callers, tests, and docs are updated together.
- Update this file whenever public functions, classes, persistence behavior, path/security assumptions, side effects, or cross-module contracts change.
- The server speaks A2A 1.0 through `fasta2a` 2.x: the card lives at `/.well-known/agent-card.json` and advertises streaming. Pre-1.0 Agent Zero peers cannot exchange messages with it in either direction.
- `AgentZeroFastA2A` builds the card per request and sets its interface URL to the `/a2a` URL the card was fetched from (from `raw_path`, before the proxy strips the prefix), so spec clients post tasks back to a reachable URL.
- `AgentZeroStorage` stamps statuses in UTC with an offset, because A2A 1.0 clients parse RFC 3339 timestamps and the library's naive timestamps fail them (datalayer/fasta2a#73).
- The worker marks tasks `working`, stores the agent reply, and publishes it with the final `completed` status before closing the task's event stream, so `message/stream` clients receive the answer. Parts use the 1.0 shape: `text`, or `url` for attachments.
- Requests the library cannot validate get JSON-RPC errors over HTTP 200, not a bare 500: invalid JSON `-32700`, unknown method `-32601`, bad params `-32602`, other shapes `-32600`, with pydantic details (no input echo) in `data`.
- The project comes from request `metadata`, message `metadata`, or the `/p-{project}` URL segment injected into the message.
- Observed side-effect areas: filesystem writes, filesystem deletion, settings/state persistence, secret handling, scheduler state.
- Imported dependency areas include: `agent`, `asyncio`, `atexit`, `contextlib`, `helpers`, `helpers.persist_chat`, `helpers.print_style`, `initialize`, `json`, `starlette.requests`, `starlette.responses`, `threading`, `typing`, `uuid`.

## Key Concepts

- Important called helpers/classes observed in the source: `PrintStyle`, `DynamicA2AProxy.get_instance`, `json.loads`, `json.dumps`, `super.__init__`, `super._agent_card_endpoint`, `join`, `UserMessage`, `threading.Lock`, `atexit.register`, `self._configure`, `settings.get_settings`, `path.startswith`, `self._convert_message`, `initialize_agent`, `AgentContext`, `context.log.log`, `context.communicate`, `context.reset`, `AgentContext.remove`, `remove_chat`, `self.storage.update_task`, `self._register_shutdown`.
- Keep request/response, tool, or helper semantics documented here at the same time as source changes.

## Work Guidance

- Preserve public helper APIs used by core code and plugins unless every caller is updated.
- Keep path, auth, secret, persistence, network, and subprocess behavior explicit and bounded.
- Prefer adding cohesive helper functions here only when behavior is reused across modules.

## Verification

- Run targeted tests for changed helper behavior; run security regressions for auth, filesystem, WebSocket, tunnel, upload, or secret-handling helpers.
- Related tests:
  - `tests/test_fasta2a_server.py`

## Child DOX Index

No child DOX files.
