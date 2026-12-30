# noqa: D401 (docstrings) – internal helper
import asyncio
import uuid
import atexit
import json
from typing import Any, List
import contextlib
from datetime import datetime, timezone
import hmac
import threading
from weakref import WeakValueDictionary

import anyio
from helpers import git, settings, projects
from pydantic import ValidationError
from starlette.responses import JSONResponse, Response as StarletteResponse
from starlette.requests import Request

# Local imports
from helpers.print_style import PrintStyle
from agent import Agent, AgentContext, UserMessage, AgentContextType
from initialize import initialize_agent
from helpers.persist_chat import export_json_chat, load_json_chats, remove_chat

# Import FastA2A
try:
    from fasta2a import Worker, FastA2A  # type: ignore
    from fasta2a.broker import InMemoryBroker  # type: ignore
    from fasta2a.storage import InMemoryStorage  # type: ignore
    from fasta2a.schema import Message, Artifact, AgentProvider, Skill  # type: ignore
    FASTA2A_AVAILABLE = True
except ImportError:  # pragma: no cover – library not installed
    FASTA2A_AVAILABLE = False
    # Minimal stubs for type checkers when FastA2A is not available

    class Worker:  # type: ignore
        def __init__(self, **kwargs):
            pass

        async def run_task(self, params):
            pass

        async def cancel_task(self, params):
            pass

        def build_message_history(self, history):
            return []

        def build_artifacts(self, result):
            return []

    class FastA2A:  # type: ignore
        def __init__(self, **kwargs):
            pass

        async def __call__(self, scope, receive, send):
            pass

    class InMemoryBroker:  # type: ignore
        pass

    class InMemoryStorage:  # type: ignore
        async def update_task(self, **kwargs):
            pass

    Message = Artifact = AgentProvider = Skill = Any  # type: ignore

_PRINTER = PrintStyle(italic=True, font_color="purple", padding=False)

# Peers never say when a conversation is over, so only the most recently used ones are kept.
MAX_CONVERSATIONS = 100


class AgentZeroStorage(InMemoryStorage):  # type: ignore[misc]
    """Task statuses stamped in UTC: A2A 1.0 clients parse RFC 3339 timestamps (datalayer/fasta2a#73).

    Each A2A context holds its exported chat, for the newest `MAX_CONVERSATIONS`.
    """

    async def submit_task(self, context_id, message):
        return _stamp(await super().submit_task(context_id, message))

    async def update_task(self, task_id, state, new_artifacts=None, new_messages=None):
        return _stamp(await super().update_task(task_id, state, new_artifacts, new_messages))

    async def update_context(self, context_id, context):
        self.contexts.pop(context_id, None)
        await super().update_context(context_id, context)
        while len(self.contexts) > MAX_CONVERSATIONS:
            del self.contexts[next(iter(self.contexts))]


_JSONRPC_ERRORS = {
    "json_invalid": (-32700, "Invalid JSON payload"),
    "union_tag_invalid": (-32601, "Method not found"),
}


def _jsonrpc_error(body: bytes, error: ValidationError) -> JSONResponse:
    """Answer a request the library could not validate as JSON-RPC, not as a bare 500."""
    first = error.errors(include_url=False)[0]
    code, message = _JSONRPC_ERRORS.get(first["type"], (-32600, "Request payload validation error"))
    if code == -32600 and first["loc"][1:2] == ("params",):
        code, message = -32602, "Invalid parameters"
    try:
        request_id = json.loads(body).get("id")
    except (ValueError, AttributeError):
        request_id = None
    details = error.errors(include_url=False, include_context=False, include_input=False)
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message, "data": details}})


def _stamp(task):
    task['status']['timestamp'] = datetime.now(timezone.utc).isoformat()
    return task


class AgentZeroFastA2A(FastA2A):  # type: ignore[misc]
    """FastA2A app with Agent Zero defaults layered over library defaults."""

    async def _agent_card_endpoint(self, request: Request) -> StarletteResponse:
        # Clients send tasks to the card's URL: the /a2a URL this card was fetched from.
        # The library builds the card without awaiting, so concurrent fetches keep their own URL.
        raw_path = request.scope.get("raw_path") or request.url.path.encode()
        base = raw_path.decode("latin-1").split("/.well-known/", 1)[0]
        self.url = f"{request.url.scheme}://{request.url.netloc}{base}/"
        # A /t-{token} URL already authenticates the client, so its card requires no header.
        self.security_requirements = None if "/t-" in base else [
            {"schemes": {name: []}} for name in self.security_schemes or {}
        ]
        self._agent_card_json_schema = None
        return await super()._agent_card_endpoint(request)

    async def _agent_run_endpoint(self, request: Request) -> StarletteResponse:
        # The library validates requests outside any handler, so malformed ones would surface as a 500.
        try:
            return await super()._agent_run_endpoint(request)
        except ValidationError as error:
            return _jsonrpc_error(await request.body(), error)


class AgentZeroWorker(Worker):  # type: ignore[misc]
    """Agent Zero implementation of FastA2A Worker."""

    def __init__(self, broker, storage):
        super().__init__(broker=broker, storage=storage)
        self.storage = storage
        self._running: dict[str, anyio.CancelScope] = {}
        self._turns: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    async def _loop(self) -> None:
        # The library handles one operation at a time and holds back the reply to every further
        # request meanwhile. Each task has its own chat, so they run side by side like other chats.
        async with anyio.create_task_group() as operations:
            async for operation in self.broker.receive_task_operations():
                operations.start_soon(self._handle_task_operation, operation)

    async def run_task(self, params: Any) -> None:  # params: TaskSendParams
        """Execute a task until it ends or is canceled."""
        task_id = params['id']
        # Messages of one conversation take turns, so each one sees the answers before it
        turn = self._turns.setdefault(params['context_id'], asyncio.Lock())
        try:
            with anyio.CancelScope() as self._running[task_id]:
                async with turn:
                    await self._process_task(params)
        finally:
            del self._running[task_id]

    async def _process_task(self, params: Any) -> None:
        """Process the message through Agent Zero."""
        context = None
        try:
            task_id = params['id']
            context_id = params['context_id']
            message = params['message']
            await self.storage.update_task(task_id=task_id, state='working')  # type: ignore[attr-defined]
            await self.publish_status(task_id, context_id, 'working')  # type: ignore[attr-defined]

            _PRINTER.print(f"[A2A] Processing task {task_id}")

            # Convert A2A message to Agent Zero format
            agent_message = self._convert_message(message)

            # Each task runs in a temporary chat, which picks up where its conversation left off
            if saved := await self.storage.load_context(context_id):  # type: ignore[attr-defined]
                context = AgentContext.get(load_json_chats([saved])[0])
            else:
                context = AgentContext(initialize_agent(), type=AgentContextType.BACKGROUND)

            # Project from the request or message metadata; the URL project is injected into the message
            metadata = {**(params.get('metadata') or {}), **(message.get('metadata') or {})}
            project_name = metadata.get('project')

            # Activate project if specified
            if project_name:
                projects.activate_project(context.id, project_name)

            # Log user message so it appears instantly in UI chat window
            context.log.log(
                type="user",  # type: ignore[arg-type]
                heading="Remote user message",
                content=agent_message.message,
                kvps={"from": "A2A"},
            )

            # Process message through Agent Zero (includes response)
            task = context.communicate(agent_message)
            result_text = await task.result()

            # Build A2A message from result
            response_message: Message = {  # type: ignore
                'role': 'agent',
                'parts': [{'text': str(result_text)}],
                'message_id': str(uuid.uuid4())
            }

            await self.storage.update_task(  # type: ignore[attr-defined]
                task_id=task_id,
                state='completed',
                new_messages=[response_message]
            )
            # Streaming clients get the answer with the final status
            await self.publish_status(task_id, context_id, 'completed', message=response_message)  # type: ignore[attr-defined]
            await self.broker.event_bus.close(task_id)  # type: ignore[attr-defined]

            _PRINTER.print(f"[A2A] Completed task {task_id}")

        except Exception as e:
            _PRINTER.print(f"[A2A] Error processing task {params.get('id', 'unknown')}: {e}")
            await self.storage.update_task(
                task_id=params.get('id', 'unknown'),
                state='failed'
            )

        finally:
            # Stop and remove the chat like non-persistent MCP chats, also after a cancel
            if context:
                await self._save_conversation(params['context_id'], context)
                context.reset()
                AgentContext.remove(context.id)
                remove_chat(context.id)

    async def _save_conversation(self, context_id: str, context: AgentContext) -> None:
        """Keep what was said for the next message. The chat's files and shells go away with it."""
        try:
            context.kill_process()
            agent = context.agent0
            while agent:
                agent.history.remove_all_embeds()  # their images are in the chat's folder
                agent = agent.get_data(Agent.DATA_NAME_SUBORDINATE)
            await self.storage.update_context(context_id, export_json_chat(context))  # type: ignore[attr-defined]
        except Exception as e:
            _PRINTER.print(f"[A2A] Could not save the conversation: {e}")

    async def cancel_task(self, params: Any) -> None:  # params: TaskIdParams
        """Cancel a running task. Unknown and finished ones stay as they are."""
        task_id = params['id']
        running = self._running.get(task_id)
        if not running:
            return
        _PRINTER.print(f"[A2A] Cancelling task {task_id}")
        await self.storage.update_task(task_id=task_id, state='canceled')  # type: ignore[attr-defined]
        running.cancel()

    def build_message_history(self, history: List[Any]) -> List[Message]:  # type: ignore
        # Not used in this simplified implementation
        return []

    def build_artifacts(self, result: Any) -> List[Artifact]:  # type: ignore
        # No artifacts for now
        return []

    def _convert_message(self, a2a_message: Message) -> UserMessage:  # type: ignore
        """Convert A2A message to Agent Zero UserMessage."""
        # A2A 1.0 parts carry text or a file url
        parts = a2a_message.get('parts', [])
        message_text = '\n'.join(part['text'] for part in parts if 'text' in part)
        attachments = [part['url'] for part in parts if 'url' in part]

        return UserMessage(
            message=message_text,
            attachments=attachments
        )


class DynamicA2AProxy:
    """Dynamic proxy for FastA2A server that allows reconfiguration."""

    _instance = None

    def __init__(self):
        self.app = None
        self.token = ""
        self._lock = threading.Lock()  # Use threading.Lock instead of asyncio.Lock
        self._startup_done: bool = False
        self._worker_bg_task: asyncio.Task | None = None
        self._reconfigure_needed: bool = False  # Flag for deferred reconfiguration

        if FASTA2A_AVAILABLE:
            # Initialize with default token
            cfg = settings.get_settings()
            self.token = cfg.get("mcp_server_token", "")
            self._configure()
            self._register_shutdown()
        else:
            _PRINTER.print("[A2A] FastA2A not available, server will return 503")

    @staticmethod
    def get_instance():
        if DynamicA2AProxy._instance is None:
            DynamicA2AProxy._instance = DynamicA2AProxy()
        return DynamicA2AProxy._instance

    def reconfigure(self, token: str):
        """Reconfigure the FastA2A server with new token."""
        self.token = token
        if FASTA2A_AVAILABLE:
            with self._lock:
                # Mark that reconfiguration is needed - will be done on next request
                self._reconfigure_needed = True
                self._startup_done = False  # Force restart on next request
                _PRINTER.print("[A2A] Reconfiguration scheduled for next request")

    def _configure(self):
        """Configure the FastA2A application with Agent Zero integration."""
        try:
            storage = AgentZeroStorage()  # type: ignore[arg-type]
            broker = InMemoryBroker()  # type: ignore[arg-type]

            # Define Agent Zero's skills
            skills: List[Skill] = [{  # type: ignore
                "id": "general_assistance",
                "name": "General AI Assistant",
                "description": "Provides general AI assistance including code execution, file management, web browsing, and problem solving",
                "tags": ["ai", "assistant", "code", "files", "web", "automation"],
                "examples": [
                    "Write and execute Python code",
                    "Manage files and directories",
                    "Browse the web and extract information",
                    "Solve complex problems step by step",
                    "Install software and manage systems"
                ],
                "input_modes": ["text/plain", "application/octet-stream"],
                "output_modes": ["text/plain", "application/json"]
            }]

            provider: AgentProvider = {  # type: ignore
                "organization": "Agent Zero",
                "url": "https://github.com/agent0ai/agent-zero"
            }

            # Create new FastA2A app with proper thread safety
            new_app = AgentZeroFastA2A(  # type: ignore
                storage=storage,
                broker=broker,
                name="Agent Zero",
                description=(
                    "A general AI assistant that can execute code, manage files, browse the web, and "
                    "solve complex problems in an isolated Linux environment."
                ),
                version=git.get_version(),
                provider=provider,
                skills=skills,
                security_schemes={
                    "bearer": {"http_auth_security_scheme": {"scheme": "Bearer"}},
                    "apiKey": {"api_key_security_scheme": {"name": "X-API-KEY", "location": "header"}},
                } if self.token else None,
                default_input_modes=["text/plain"],
                default_output_modes=["text/plain"],
                lifespan=None,  # We manage lifespan manually
                middleware=[],  # No middleware - we handle auth in wrapper
            )

            # Store for later lazy startup (needs active event-loop)
            self._storage = storage  # type: ignore[attr-defined]
            self._broker = broker  # type: ignore[attr-defined]
            self._worker = AgentZeroWorker(broker=broker, storage=storage)  # type: ignore[attr-defined]

            # Atomic update of the app
            self.app = new_app

            # _PRINTER.print("[A2A] FastA2A server configured successfully")

        except Exception as e:
            _PRINTER.print(f"[A2A] Failed to configure FastA2A server: {e}")
            self.app = None
            raise

    # ---------------------------------------------------------------------
    # Shutdown handling
    # ---------------------------------------------------------------------

    def _register_shutdown(self):
        """Register an atexit hook to gracefully stop worker & task manager."""

        def _sync_shutdown():
            try:
                if not self._startup_done or not FASTA2A_AVAILABLE:
                    return
                loop = asyncio.new_event_loop()
                loop.run_until_complete(self._async_shutdown())
                loop.close()
            except Exception:
                pass  # ignore errors during interpreter shutdown

        atexit.register(_sync_shutdown)

    async def _async_shutdown(self):
        """Async shutdown: cancel worker task & close task manager."""
        if self._worker_bg_task and not self._worker_bg_task.done():
            self._worker_bg_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_bg_task
        try:
            if hasattr(self, 'app') and self.app:
                await self.app.task_manager.__aexit__(None, None, None)  # type: ignore[attr-defined]
        except Exception:
            pass

    async def _async_reconfigure(self):
        """Perform async reconfiguration with proper lifecycle management."""
        _PRINTER.print("[A2A] Starting async reconfiguration")

        # Shutdown existing components
        await self._async_shutdown()

        # Reset startup state
        self._startup_done = False
        self._worker_bg_task = None

        # Reconfigure with new token
        self._configure()

        # Restart components
        await self._startup()

        # Clear reconfiguration flag
        self._reconfigure_needed = False

        _PRINTER.print("[A2A] Async reconfiguration completed")

    async def _startup(self):
        """Ensure TaskManager and Worker are running inside current event-loop."""
        if self._startup_done or not FASTA2A_AVAILABLE:
            return
        self._startup_done = True

        # Start task manager
        await self.app.task_manager.__aenter__()  # type: ignore[attr-defined]

        async def _worker_loop():
            async with self._worker.run():  # type: ignore[attr-defined]
                await asyncio.Event().wait()

        # fire-and-forget background task – keep reference
        self._worker_bg_task = asyncio.create_task(_worker_loop())
        _PRINTER.print("[A2A] Worker & TaskManager started")

    async def __call__(self, scope, receive, send):
        """ASGI application interface with token-based routing."""
        if not FASTA2A_AVAILABLE:
            # FastA2A not available, return 503
            response = b'HTTP/1.1 503 Service Unavailable\r\n\r\nFastA2A not available'
            await send({
                'type': 'http.response.start',
                'status': 503,
                'headers': [[b'content-type', b'text/plain']],
            })
            await send({
                'type': 'http.response.body',
                'body': response,
            })
            return

        from helpers import settings
        cfg = settings.get_settings()
        if not cfg["a2a_server_enabled"]:
            response = b'HTTP/1.1 403 Forbidden\r\n\r\nA2A server is disabled'
            await send({
                'type': 'http.response.start',
                'status': 403,
                'headers': [[b'content-type', b'text/plain']],
            })
            await send({
                'type': 'http.response.body',
                'body': response,
            })
            return

        # Check if reconfiguration is needed
        if self._reconfigure_needed:
            try:
                await self._async_reconfigure()
            except Exception as e:
                _PRINTER.print(f"[A2A] Error during reconfiguration: {e}")
                # Return 503 if reconfiguration failed
                await send({
                    'type': 'http.response.start',
                    'status': 503,
                    'headers': [[b'content-type', b'text/plain']],
                })
                await send({
                    'type': 'http.response.body',
                    'body': b'FastA2A reconfiguration failed',
                })
                return

        if self.app is None:
            # FastA2A not configured, return 503
            response = b'HTTP/1.1 503 Service Unavailable\r\n\r\nFastA2A not configured'
            await send({
                'type': 'http.response.start',
                'status': 503,
                'headers': [[b'content-type', b'text/plain']],
            })
            await send({
                'type': 'http.response.body',
                'body': response,
            })
            return

        # Lazy-start background components the first time we get a request
        if not self._startup_done:
            try:
                _PRINTER.print("[A2A] Starting up FastA2A components")
                await self._startup()
            except Exception as e:
                _PRINTER.print(f"[A2A] Error during startup: {e}")
                # Return 503 if startup failed
                await send({
                    'type': 'http.response.start',
                    'status': 503,
                    'headers': [[b'content-type', b'text/plain']],
                })
                await send({
                    'type': 'http.response.body',
                    'body': b'FastA2A startup failed',
                })
                return

        # Handle token-based routing: /a2a/t-{token}/... or /t-{token}/...
        path = scope.get('path', '')

        # Strip /a2a prefix if present (DispatcherMiddleware doesn't always strip it)
        if path.startswith('/a2a'):
            path = path[4:]  # Remove '/a2a' prefix

        # Initialize project name
        project_name = None

        # Check if path matches token pattern /t-{token}/
        if path.startswith('/t-'):
            # Extract token from path
            if '/' in path[3:]:
                path_parts = path[3:].split('/', 1)  # Remove '/t-' prefix
                request_token = path_parts[0]
                remaining_path = '/' + path_parts[1] if len(path_parts) > 1 else '/'

                # Check for project pattern /p-{project}/
                if remaining_path.startswith('/p-'):
                    project_parts = remaining_path[3:].split('/', 1)
                    if project_parts[0]:
                        project_name = project_parts[0]
                        remaining_path = '/' + project_parts[1] if len(project_parts) > 1 else '/'
                        _PRINTER.print(f"[A2A] Extracted project from URL: {project_name}")
            else:
                request_token = path[3:]
                remaining_path = '/'

            # Validate token
            cfg = settings.get_settings()
            expected_token = cfg.get("mcp_server_token")

            if expected_token and not _token_matches(request_token, expected_token):
                # Invalid token, return 401
                await send({
                    'type': 'http.response.start',
                    'status': 401,
                    'headers': [[b'content-type', b'text/plain']],
                })
                await send({
                    'type': 'http.response.body',
                    'body': b'Unauthorized',
                })
                return

            # Update scope with cleaned path
            scope = dict(scope)
            scope['path'] = remaining_path
        else:
            # No token in path, check other auth methods
            request = Request(scope, receive=receive)

            cfg = settings.get_settings()
            expected = cfg.get("mcp_server_token")

            if expected:
                auth_header = request.headers.get("Authorization", "")
                api_key = request.headers.get("X-API-KEY") or request.query_params.get("api_key")

                is_authorized = (
                    (auth_header.startswith("Bearer ") and _token_matches(auth_header[7:], expected)) or
                    _token_matches(api_key, expected)
                )

                if not is_authorized:
                    # No valid auth, return 401
                    await send({
                        'type': 'http.response.start',
                        'status': 401,
                        'headers': [[b'content-type', b'text/plain']],
                    })
                    await send({
                        'type': 'http.response.body',
                        'body': b'Unauthorized',
                    })
                    return
            else:
                _PRINTER.print("[A2A] No expected token found in settings")

        if scope.get('method') == 'POST':
            receive = _request_receive(receive, project_name)

        # Delegate to FastA2A app with cleaned scope
        with self._lock:
            app = self.app
        if app:
            await app(scope, receive, send)
        else:
            # App not configured, return 503
            await send({
                'type': 'http.response.start',
                'status': 503,
                'headers': [[b'content-type', b'text/plain']],
            })
            await send({
                'type': 'http.response.body',
                'body': b'FastA2A app not configured',
            })
            return


def _token_matches(given: str | None, expected: str) -> bool:
    return hmac.compare_digest((given or "").encode(), expected.encode())


def _request_receive(receive, project_name: str | None):
    """Deliver the whole request body once, with the URL project and A2A 1.0 defaults applied."""
    delivered = False

    async def receive_wrapper():
        nonlocal delivered
        if delivered:
            return await receive()
        body = b''
        while True:
            message = await receive()
            if message['type'] != 'http.request':
                return message
            body += message.get('body', b'')
            if not message.get('more_body', False):
                break
        delivered = True
        try:
            data = json.loads(body)
        except ValueError:
            data = None  # The app answers it with a JSON-RPC error
        params = data.get('params') if isinstance(data, dict) else None
        if isinstance(params, dict):
            if project_name and isinstance(params.get('message'), dict):
                params['message']['metadata'] = {**(params['message'].get('metadata') or {}), 'project': project_name}
            # A2A 1.0 makes acceptedOutputModes optional; fasta2a still requires it (datalayer/fasta2a#74).
            if isinstance(params.get('configuration'), dict):
                params['configuration'].setdefault('acceptedOutputModes', ['text/plain'])
            body = json.dumps(data).encode('utf-8')
        return {'type': 'http.request', 'body': body, 'more_body': False}

    return receive_wrapper


def is_available():
    """Check if FastA2A is available and properly configured."""
    return FASTA2A_AVAILABLE and DynamicA2AProxy.get_instance().app is not None


def get_proxy():
    """Get the FastA2A proxy instance."""
    return DynamicA2AProxy.get_instance()
