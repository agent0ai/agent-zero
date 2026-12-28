import os
import asyncio
from typing import Annotated, Literal, Union
from urllib.parse import urlparse
from openai import BaseModel
from pydantic import Field
import hmac
import re
import fastmcp
from fastmcp import Context, FastMCP
import contextvars

from agent import AgentContext, AgentContextType, UserMessage
from helpers.persist_chat import remove_chat
from initialize import initialize_agent
from helpers.print_style import PrintStyle
from helpers import settings, projects
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Receive, Scope, Send
from fastmcp.server.http import create_sse_app, create_base_app, build_resource_metadata_url # type: ignore
from starlette.routing import Mount  # type: ignore
import threading

_PRINTER = PrintStyle(italic=True, font_color="green", padding=False)

# Context variable to store project name from URL (per-request)
_mcp_project_name: contextvars.ContextVar[str | None] = contextvars.ContextVar('mcp_project_name', default=None)

# [/t-{token}][/p-{project}]/{sse|messages|http}[/...]
_MCP_ROUTE = re.compile(
    r"(?:/t-(?P<token>[^/]+))?(?:/p-(?P<project>[^/]+))?(?P<endpoint>/(?:sse|messages|http)(?:/.*)?)"
)


def _bearer_token(scope: Scope) -> str:
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            return token.strip() if scheme.lower() == "bearer" else ""
    return ""

mcp_server: FastMCP = FastMCP(
    name="Agent Zero integrated MCP Server",
    instructions="""
    Connect to remote Agent Zero instance.
    Agent Zero is a general AI assistant controlling it's linux environment.
    Agent Zero can install software, manage files, execute commands, code, use internet, etc.
    Agent Zero's environment is isolated unless configured otherwise.
    """,
)


class ToolResponse(BaseModel):
    status: Literal["success"] = Field(
        description="The status of the response", default="success"
    )
    response: str = Field(
        description="The response from the remote Agent Zero Instance"
    )
    chat_id: str = Field(description="The id of the chat this message belongs to.")


class ToolError(BaseModel):
    status: Literal["error"] = Field(
        description="The status of the response", default="error"
    )
    error: str = Field(
        description="The error message from the remote Agent Zero Instance"
    )
    chat_id: str = Field(description="The id of the chat this message belongs to.")


SEND_MESSAGE_DESCRIPTION = """
Send a message to the remote Agent Zero Instance.
This tool is used to send a message to the remote Agent Zero Instance connected remotely via MCP.
"""


@mcp_server.tool(
    name="send_message",
    description=SEND_MESSAGE_DESCRIPTION,
    tags={
        "agent_zero",
        "chat",
        "remote",
        "communication",
        "dialogue",
        "sse",
        "send",
        "message",
        "start",
        "new",
        "continue",
    },
    annotations={
        "remote": True,
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
        "title": SEND_MESSAGE_DESCRIPTION,
    },
)
async def send_message(
    message: Annotated[
        str,
        Field(
            description="The message to send to the remote Agent Zero Instance",
            title="message",
        ),
    ],
    attachments: (
        Annotated[
            list[str],
            Field(
                description="Optional: A list of attachments (file paths or web urls) to send to the remote Agent Zero Instance with the message. Default: Empty list",
                title="attachments",
            ),
        ]
        | None
    ) = None,
    chat_id: (
        Annotated[
            str,
            Field(
                description="Optional: ID of the chat. Used to continue a chat. This value is returned in response to sending previous message. Default: Empty string",
                title="chat_id",
            ),
        ]
        | None
    ) = None,
    persistent_chat: (
        Annotated[
            bool,
            Field(
                description="Optional: Whether to use a persistent chat. If true, the chat will be saved and can be continued later. Default: False.",
                title="persistent_chat",
            ),
        ]
        | None
    ) = None,
    ctx: Context | None = None,
) -> Annotated[
    Union[ToolResponse, ToolError],
    Field(
        description="The response from the remote Agent Zero Instance", title="response"
    ),
]:
    # Get project name from context variable (set in proxy __call__)
    project_name = _mcp_project_name.get()

    context: AgentContext | None = None
    if chat_id:
        context = AgentContext.get(chat_id)
        if not context:
            return ToolError(error="Chat not found", chat_id=chat_id)
        else:
            # If the chat is found, we use the persistent chat flag to determine
            # whether we should save the chat or delete it afterwards
            # If we continue a conversation, it must be persistent
            persistent_chat = True

            # Validation: if project is in URL but context has different project
            if project_name:
                existing_project = context.get_data(projects.CONTEXT_DATA_KEY_PROJECT)
                if existing_project and existing_project != project_name:
                    return ToolError(
                        error=f"Chat belongs to project '{existing_project}' but URL specifies '{project_name}'",
                        chat_id=chat_id
                    )
    else:
        config = initialize_agent()
        context = AgentContext(config=config, type=AgentContextType.BACKGROUND)

        # Activate project if specified in URL
        if project_name:
            try:
                projects.activate_project(context.id, project_name)
            except Exception as e:
                _discard_new_context(context)
                return ToolError(error=f"Failed to activate project: {str(e)}", chat_id="")

    if not message:
        if context is not None and not persistent_chat:
            _discard_new_context(context)
        return ToolError(
            error="Message is required", chat_id=context.id if persistent_chat else ""
        )

    try:
        response = await _run_chat(context, message, attachments, ctx)
        if not persistent_chat:
            context.reset()
            AgentContext.remove(context.id)
            remove_chat(context.id)
        return ToolResponse(
            response=response, chat_id=context.id if persistent_chat else ""
        )
    except Exception as e:
        return ToolError(error=str(e), chat_id=context.id if persistent_chat else "")


def _discard_new_context(context: AgentContext) -> None:
    """Drop a freshly created chat context that will never run a chat."""
    context.reset()
    AgentContext.remove(context.id)
    remove_chat(context.id)


FINISH_CHAT_DESCRIPTION = """
Finish a chat with the remote Agent Zero Instance.
This tool is used to finish a persistent chat (send_message with persistent_chat=True) with the remote Agent Zero Instance connected remotely via MCP.
If you want to continue the chat, use the send_message tool instead.
Always use this tool to finish persistent chat conversations with remote Agent Zero.
"""


@mcp_server.tool(
    name="finish_chat",
    description=FINISH_CHAT_DESCRIPTION,
    tags={
        "agent_zero",
        "chat",
        "remote",
        "communication",
        "dialogue",
        "sse",
        "finish",
        "close",
        "end",
        "stop",
    },
    annotations={
        "remote": True,
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
        "title": FINISH_CHAT_DESCRIPTION,
    },
)
async def finish_chat(
    chat_id: Annotated[
        str,
        Field(
            description="ID of the chat to be finished. This value is returned in response to sending previous message.",
            title="chat_id",
        ),
    ]
) -> Annotated[
    Union[ToolResponse, ToolError],
    Field(
        description="The response from the remote Agent Zero Instance", title="response"
    ),
]:
    if not chat_id:
        return ToolError(error="Chat ID is required", chat_id="")

    context = AgentContext.get(chat_id)
    if not context:
        return ToolError(error="Chat not found", chat_id=chat_id)
    else:
        context.reset()
        AgentContext.remove(context.id)
        remove_chat(context.id)
        return ToolResponse(response="Chat finished", chat_id=chat_id)


_ICON = re.compile(r"icon://\w+(?:\[[^\]]*\])?\s*")


async def _relay_progress(context: AgentContext, task, ctx: Context, heartbeat: int = 15):
    """Send the agent's status line as MCP progress, repeating it while a step runs long."""
    step, last, quiet = 0, None, 0
    while not task.is_ready():
        status = _ICON.sub("", context.log.progress) if context.log.progress_active else None
        if status and (status != last or quiet >= heartbeat):
            step, last, quiet = step + 1, status, 0
            try:
                await ctx.report_progress(step, message=status)
            except Exception:
                return  # The client went away; the agent run continues.
        await asyncio.sleep(1)
        quiet += 1


async def _run_chat(
    context: AgentContext,
    message: str,
    attachments: list[str] | None = None,
    ctx: Context | None = None,
):
    try:
        _PRINTER.print("MCP Chat message received")

        # Attachment filenames for logging
        attachment_filenames = []
        if attachments:
            for attachment in attachments:
                if os.path.exists(attachment):
                    attachment_filenames.append(attachment)
                else:
                    try:
                        url = urlparse(attachment)
                        if url.scheme in ["http", "https", "ftp", "ftps", "sftp"]:
                            attachment_filenames.append(attachment)
                        else:
                            _PRINTER.print(f"Skipping attachment: [{attachment}]")
                    except Exception:
                        _PRINTER.print(f"Skipping attachment: [{attachment}]")

        _PRINTER.print("User message:")
        _PRINTER.print(f"> {message}")
        if attachment_filenames:
            _PRINTER.print("Attachments:")
            for filename in attachment_filenames:
                _PRINTER.print(f"- {filename}")

        task = context.communicate(
            UserMessage(
                message=message, system_message=[], attachments=attachment_filenames
            )
        )
        relay = asyncio.create_task(_relay_progress(context, task, ctx)) if ctx else None
        try:
            result = await task.result()
        finally:
            if relay:
                relay.cancel()

        # Success
        _PRINTER.print(f"MCP Chat message completed: {result}")

        return result

    except Exception as e:
        # Error
        _PRINTER.print(f"MCP Chat message failed: {e}")

        raise RuntimeError(f"MCP Chat message failed: {e}") from e


class DynamicMcpProxy:
    _instance: "DynamicMcpProxy | None" = None

    """A dynamic proxy that allows swapping the underlying MCP applications on the fly."""

    def __init__(self):
        cfg = settings.get_settings()
        self.token = ""
        self.sse_app: ASGIApp | None = None
        self.http_app: ASGIApp | None = None
        self.http_session_manager = None
        self.http_session_task_group = None
        self._lock = threading.RLock()  # Use RLock to avoid deadlocks
        self.reconfigure(cfg["mcp_server_token"])

    @staticmethod
    def get_instance():
        if DynamicMcpProxy._instance is None:
            DynamicMcpProxy._instance = DynamicMcpProxy()
        return DynamicMcpProxy._instance

    def reconfigure(self, token: str):
        if self.token == token:
            return

        self.token = token
        sse_path = f"/t-{self.token}/sse"
        http_path = f"/t-{self.token}/http"
        message_path = f"/t-{self.token}/messages/"

        # Update settings in the MCP server instance if provided
        # Keep FastMCP settings synchronized so downstream helpers that read these
        # values (including deprecated accessors) resolve the runtime paths.
        fastmcp.settings.message_path = message_path
        fastmcp.settings.sse_path = sse_path
        fastmcp.settings.streamable_http_path = http_path

        # Create new MCP apps with updated settings
        with self._lock:
            middleware = [Middleware(PureAsgiMcpMiddleware)]

            self.sse_app = create_sse_app(
                server=mcp_server,
                message_path=message_path,
                sse_path=sse_path,
                auth=mcp_server.auth,
                debug=fastmcp.settings.debug,
                middleware=list(middleware),
            )

            self.http_app = self._create_custom_http_app(
                http_path,
                middleware=list(middleware),
            )

    def _create_custom_http_app(
        self,
        streamable_http_path: str,
        *,
        middleware: list[Middleware],
    ) -> ASGIApp:
        """Create a Streamable HTTP app with manual session manager lifecycle."""

        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager  # type: ignore
        from mcp.server.auth.middleware.bearer_auth import RequireAuthMiddleware  # type: ignore
        import anyio

        server_routes = []
        server_middleware = []

        self.http_session_task_group = None
        self.http_session_manager = StreamableHTTPSessionManager(
            app=mcp_server._mcp_server,
            event_store=None,
            json_response=False,  # Streamed replies carry progress notifications
            stateless=False,
        )

        async def handle_streamable_http(scope, receive, send):
            if self.http_session_task_group is None:
                self.http_session_task_group = anyio.create_task_group()
                await self.http_session_task_group.__aenter__()
                if self.http_session_manager:
                    self.http_session_manager._task_group = self.http_session_task_group

            if self.http_session_manager:
                await self.http_session_manager.handle_request(scope, receive, send)

        auth_provider = mcp_server.auth

        if auth_provider:
            server_routes.extend(auth_provider.get_routes(mcp_path=streamable_http_path))
            server_middleware.extend(auth_provider.get_middleware())

            resource_url = auth_provider._get_resource_url(streamable_http_path)
            resource_metadata_url = (
                build_resource_metadata_url(resource_url) if resource_url else None
            )

            server_routes.append(
                Mount(
                    streamable_http_path,
                    app=RequireAuthMiddleware(
                        handle_streamable_http,
                        auth_provider.required_scopes,
                        resource_metadata_url,
                    ),
                )
            )
        else:
            server_routes.append(
                Mount(
                    streamable_http_path,
                    app=handle_streamable_http,
                )
            )

        additional_routes = mcp_server._get_additional_http_routes()
        if additional_routes:
            server_routes.extend(additional_routes)

        server_middleware.extend(middleware)

        return create_base_app(
            routes=server_routes,
            middleware=server_middleware,
            debug=fastmcp.settings.debug,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Forward the ASGI calls to the appropriate app based on the URL path"""
        with self._lock:
            sse_app = self.sse_app
            http_app = self.http_app
            token = self.token

        if not sse_app or not http_app:
            raise RuntimeError("MCP apps not initialized")

        # Anchored below the /mcp mount. Streamable HTTP may send the token as
        # "Authorization: Bearer"; SSE tells clients where to post messages, so it
        # keeps the token in the URL.
        root_path = scope.get("root_path", "")
        route = _MCP_ROUTE.fullmatch(scope.get("path", "").removeprefix(root_path))
        if route and route["token"] is not None:
            given = route["token"]
        elif route and route["endpoint"].startswith("/http"):
            given = _bearer_token(scope)
        else:
            given = ""
        if not given or not hmac.compare_digest(given.encode(), token.encode()):
            raise StarletteHTTPException(status_code=403, detail="MCP forbidden")

        project_name = route["project"]
        if project_name:
            _PRINTER.print(f"[MCP] Proxy extracted project from URL: {project_name}")

        # Store project in context variable (will be available in send_message)
        _mcp_project_name.set(project_name)

        # The underlying MCP apps were configured without project paths. The HTTP
        # mount would redirect "/http" to "/http/" built from this rewritten path,
        # dropping the project and putting the token in the URL.
        endpoint = "/http/" if route["endpoint"] == "/http" else route["endpoint"]
        modified_scope = dict(scope)
        modified_scope["path"] = f"{root_path}/t-{token}{endpoint}"
        app = http_app if route["endpoint"].startswith("/http") else sse_app
        await app(modified_scope, receive, send)


class PureAsgiMcpMiddleware:
    """Pure ASGI middleware to check if MCP server is enabled.

    Avoids BaseHTTPMiddleware which buffers or iterates response streams,
    breaking Server-Sent Events (SSE) and HTTP streaming in Starlette/Uvicorn.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            cfg = settings.get_settings()
            if not cfg.get("mcp_server_enabled", False):
                PrintStyle.error("[MCP] Access denied: MCP server is disabled in settings.")
                response = PlainTextResponse(
                    "MCP server is disabled in settings.", status_code=403
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
