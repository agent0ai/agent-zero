import asyncio
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from threading import Event, Lock

import httpx
import pytest
import pytest_asyncio

from plugins._a2a_chat.helpers.fasta2a_client import AgentConnection
from plugins._a2a_chat.helpers.chat_handler import A2AChatTool


class _FakeLog:
    def log(self, **kwargs) -> dict:
        return kwargs


class _FakeAgent:
    def __init__(self) -> None:
        self.context = SimpleNamespace(log=_FakeLog())


def _make_tool(args: dict) -> A2AChatTool:
    return A2AChatTool(
        agent=_FakeAgent(), name="a2a_chat", method="execute", args=args, message="chat", loop_data=None
    )


def test_log_object_titles_headline_with_agent_url():
    tool = _make_tool({"agent_url": "http://peer.example.com/a2a", "message": "hello"})

    entry = tool.get_log_object()

    assert entry["type"] == "a2a_chat"
    assert entry["heading"] == "icon://hub Chatting: http://peer.example.com/a2a"
    assert entry["kvps"]["agent_url"] == "http://peer.example.com/a2a"
    assert entry["kvps"]["message"] == "hello"


def test_get_heading_falls_back_without_host():
    tool = _make_tool({})

    assert tool.get_heading() == "icon://hub Chatting"


@pytest.mark.asyncio
async def test_a2a_skill_load_preserves_current_and_legacy_tool_access(monkeypatch):
    from agent import Agent
    from helpers import responses_tools, skills, subagents, tool_policy
    from helpers.errors import RepairableException
    from plugins._tool_access.extensions.python.tool_execute_before._10_enforce_tool_policy import EnforceToolPolicy
    from tools.skills_tool import SkillsTool
    from tools.unknown import Unknown

    root = Path(__file__).resolve().parents[1]
    plugin = root / "plugins/_a2a_chat"
    assert not (plugin / "tools/a2a_chat.py").exists()
    assert not (plugin / "prompts/agent.system.tool.a2a_chat.md").exists()
    paths = {
        ("skills",): [str(plugin / "skills")],
        ("extensions/python", "skill_tools"): [str(plugin / "extensions/python/skill_tools")],
        ("extensions/python", "_functions/agent/Agent/get_tool/end"): [
            str(root / "extensions/python/_functions/agent/Agent/get_tool/end")
        ],
    }
    monkeypatch.setattr(subagents, "get_paths", lambda _agent, *parts, **kwargs: paths.get(parts, []))
    monkeypatch.setattr(responses_tools, "_mcp_tools", lambda _agent: [])
    monkeypatch.setattr(responses_tools, "_vision_tool_prompt", lambda _agent: "")
    monkeypatch.setattr(skills, "get_hidden_skills", lambda _agent: [])
    monkeypatch.setattr(skills, "get_visibility_policy", lambda _agent: skills.normalize_visibility_policy(None))

    saved = tool_policy.normalize_policy({"mode": "custom", "default": "block"})
    monkeypatch.setattr(tool_policy, "get_policy", lambda _agent: saved)
    state = {}
    agent = object.__new__(Agent)
    agent.context = SimpleNamespace(id="a2a-skill-test", get_data=state.get, set_data=state.__setitem__)
    agent.config = SimpleNamespace(profile="a2a-skill-test")
    agent.loop_data = SimpleNamespace(current_tool=None)
    agent.data = {}
    tool_id = "plugin:_a2a_chat:a2a_chat"
    legacy_id = "local:a2a_chat"
    args = {"agent_url": "https://peer.invalid/a2a", "message": "Hello"}
    saved["allowed"] = [legacy_id]

    def select():
        tool = agent.get_tool("a2a_chat", None, args, "", agent.loop_data)
        agent.loop_data.current_tool = tool
        return tool

    assert tool_id in {item["id"] for item in tool_policy.get_tool_catalog(agent)}
    assert responses_tools.build_responses_function_tools(agent) == ([], {})
    assert isinstance(select(), Unknown)
    loader = SkillsTool(agent, "skills_tool", None, {}, "", agent.loop_data)
    assert '"tool_name": "a2a_chat"' in loader._load("a2a-chat").message

    for allowed_id, denied_id in ((tool_id, legacy_id), (legacy_id, tool_id)):
        saved.update(allowed=[allowed_id], blocked=[])
        [declaration], names = responses_tools.build_responses_function_tools(agent)
        assert names == {"a2a_chat": "a2a_chat"}
        assert declaration["parameters"]["required"] == ["agent_url", "message"]
        assert isinstance(select(), A2AChatTool)
        await EnforceToolPolicy(agent).execute(tool_name="a2a_chat", tool_args=args)

        saved["blocked"] = [denied_id]
        assert responses_tools.build_responses_function_tools(agent) == ([], {})
        assert isinstance(select(), Unknown)
        with pytest.raises(RepairableException, match="is blocked"):
            await EnforceToolPolicy(agent).execute(tool_name="a2a_chat", tool_args=args)


async def _agent_card_request(connection: AgentConnection) -> httpx.Request:
    requests = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"name": "test-agent"})

    connection._http_client._transport = httpx.MockTransport(handle_request)
    try:
        await connection.get_agent_card()
    finally:
        await connection.close()
    assert len(requests) == 1
    return requests[0]


@pytest.mark.asyncio
async def test_agent_connection_does_not_send_ambient_a2a_token(monkeypatch):
    monkeypatch.setenv("A2A_TOKEN", "synthetic-ambient-token")

    request = await _agent_card_request(AgentConnection("http://untrusted.invalid"))

    assert request.url.path == "/.well-known/agent-card.json"
    assert "Authorization" not in request.headers
    assert "X-API-KEY" not in request.headers


@pytest.mark.asyncio
async def test_agent_connection_sends_explicit_token(monkeypatch):
    monkeypatch.setenv("A2A_TOKEN", "synthetic-ambient-token")

    request = await _agent_card_request(
        AgentConnection("http://peer.invalid", token="explicit-peer-token")
    )

    assert request.headers["Authorization"] == "Bearer explicit-peer-token"
    assert request.headers["X-API-KEY"] == "explicit-peer-token"


@pytest.mark.asyncio
async def test_agent_zero_token_url_is_preserved_for_discovery_and_rpc():
    connection = AgentConnection("http://peer.invalid/a2a/t-peer-token")
    try:
        card_request = connection._http_client.build_request(
            "GET", f"{connection.agent_url}/.well-known/agent-card.json"
        )
        rpc_request = connection._a2a_client.http_client.build_request("POST", "/")
    finally:
        await connection.close()

    assert card_request.url.path == "/a2a/t-peer-token/.well-known/agent-card.json"
    assert rpc_request.url.path == "/a2a/t-peer-token/"
    assert "Authorization" not in rpc_request.headers
    assert "X-API-KEY" not in rpc_request.headers


@pytest.mark.asyncio
@pytest.mark.parametrize("auth_mode", [
    "token-url", "explicit-header", "public-peer",
    "project-url",
])
async def test_vps_a2a_discovery_and_conversation_preserve_explicit_auth(monkeypatch, auth_mode):
    from helpers import fasta2a_server, settings
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    monkeypatch.setenv("A2A_TOKEN", "unrelated-ambient-secret")
    monkeypatch.setattr(settings, "get_settings", lambda: {
        "a2a_server_enabled": True, "mcp_server_token": "" if auth_mode == "public-peer" else "peer-token",
    })
    messages, headers = [], []

    async def card(request):
        headers.append(request.headers)
        return JSONResponse({"name": "VPS peer"})

    async def send_message(request):
        headers.append(request.headers)
        body = await request.json()
        messages.append(body["params"]["message"])
        return JSONResponse({"jsonrpc": "2.0", "id": body["id"], "result": {"task": {
            "id": "test-task", "contextId": "test-conversation", "status": {"state": "completed"},
        }}})

    peer = fasta2a_server.DynamicA2AProxy.__new__(fasta2a_server.DynamicA2AProxy)
    peer.app = Starlette(routes=[Route("/.well-known/agent-card.json", card), Route("/", send_message, methods=["POST"])])
    peer._lock = Lock()
    peer._startup_done = True
    peer._reconfigure_needed = False
    url = "https://peer.example.invalid"
    if auth_mode in {"token-url", "project-url"}:
        url += "/a2a/t-peer-token"
    if auth_mode == "project-url":
        url += "/p-existing-project"
    connection = AgentConnection(url, token="peer-token" if auth_mode == "explicit-header" else None)
    connection._http_client._transport = httpx.ASGITransport(app=peer)
    try:
        assert (await connection.get_agent_card())["name"] == "VPS peer"
        first = await connection.send_message("Hello")
        second = await connection.send_message("Follow up")
        assert first["result"]["task"]["status"]["state"] == second["result"]["task"]["status"]["state"] == "completed"
        assert messages[1]["contextId"] == "test-conversation"
        if auth_mode == "project-url":
            assert all(message["metadata"]["project"] == "existing-project" for message in messages)
        assert len(headers) == 3
        for request_headers in headers:
            assert request_headers.get("Authorization") == ("Bearer peer-token" if auth_mode == "explicit-header" else None)
            assert request_headers.get("X-API-KEY") == ("peer-token" if auth_mode == "explicit-header" else None)
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_a2a_card_points_clients_at_the_url_they_used(monkeypatch):
    from helpers import fasta2a_server, settings
    from starlette.applications import Starlette
    from starlette.routing import Mount

    monkeypatch.setattr(settings, "get_settings", lambda: {
        "a2a_server_enabled": True, "mcp_server_token": "peer-token",
    })
    proxy = fasta2a_server.DynamicA2AProxy()
    transport = httpx.ASGITransport(app=Starlette(routes=[Mount("/a2a", app=proxy)]))
    try:
        async with httpx.AsyncClient(transport=transport, base_url="https://peer.invalid") as client:
            by_url = (await client.get("/a2a/t-peer-token/p-demo/.well-known/agent-card.json")).json()
            by_header = (await client.get(
                "/a2a/.well-known/agent-card.json", headers={"Authorization": "Bearer peer-token"},
            )).json()
    finally:
        await proxy._async_shutdown()

    assert by_url["supportedInterfaces"][0]["url"] == "https://peer.invalid/a2a/t-peer-token/p-demo/"
    assert by_header["supportedInterfaces"][0]["url"] == "https://peer.invalid/a2a/"
    assert by_url["capabilities"]["streaming"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("token", ["peer-token", ""])
async def test_a2a_card_describes_the_running_instance_and_its_auth(monkeypatch, token):
    from helpers import fasta2a_server, git, settings
    from starlette.applications import Starlette
    from starlette.routing import Mount

    monkeypatch.setattr(git, "get_version", lambda: "v9.9")
    monkeypatch.setattr(settings, "get_settings", lambda: {
        "a2a_server_enabled": True, "mcp_server_token": token,
    })
    proxy = fasta2a_server.DynamicA2AProxy()
    transport = httpx.ASGITransport(app=Starlette(routes=[Mount("/a2a", app=proxy)]))
    path = "/.well-known/agent-card.json"
    try:
        async with httpx.AsyncClient(transport=transport, base_url="https://peer.invalid") as client:
            by_url = (await client.get(f"/a2a/t-peer-token{path}")).json()
            by_bearer, by_key = [(await client.get(f"/a2a{path}", headers=headers)).json() for headers in (
                {"Authorization": "Bearer peer-token"}, {"X-API-KEY": "peer-token"},
            )]
    finally:
        await proxy._async_shutdown()

    assert by_bearer == by_key
    assert by_bearer["version"] == "v9.9"
    assert by_bearer["provider"]["url"] == "https://github.com/agent0ai/agent-zero"
    assert "securityRequirements" not in by_url
    if not token:
        assert not {"securitySchemes", "securityRequirements"} & by_bearer.keys()
        return
    assert by_bearer["securitySchemes"] == by_url["securitySchemes"] == {
        "bearer": {"httpAuthSecurityScheme": {"scheme": "Bearer"}},
        "apiKey": {"apiKeySecurityScheme": {"name": "X-API-KEY", "location": "header"}},
    }
    assert by_bearer["securityRequirements"] == [{"schemes": {"bearer": []}}, {"schemes": {"apiKey": []}}]


@pytest.mark.asyncio
@pytest.mark.parametrize(("body", "request_id", "code"), [
    (b"{not json", None, -32700),
    (b"[]", None, -32600),
    (b'{"jsonrpc": "2.0", "id": 7, "method": "nope", "params": {}}', 7, -32601),
    (b'{"jsonrpc": "2.0", "id": "x", "method": "message/send", "params": {"nonsense": true}}', "x", -32602),
])
async def test_a2a_malformed_requests_get_jsonrpc_errors(monkeypatch, body, request_id, code):
    from helpers import fasta2a_server, settings

    monkeypatch.setattr(settings, "get_settings", lambda: {
        "a2a_server_enabled": True, "mcp_server_token": "peer-token",
    })
    proxy = fasta2a_server.DynamicA2AProxy()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=proxy), base_url="https://peer.invalid") as client:
            response = await client.post("/t-peer-token/", content=body, headers={"Content-Type": "application/json"})
    finally:
        await proxy._async_shutdown()

    assert response.status_code == 200
    reply = response.json()
    assert reply["id"] == request_id
    assert reply["error"]["code"] == code


class _StubChat:
    """An agent chat that answers when the test releases it."""

    def __init__(self):
        self.id = f"chat-{id(self)}"
        self.agent0 = None
        self.log = _FakeLog()
        self.reply = None
        self.removed = False

    def communicate(self, message):
        self.message = message.message
        self.reply = asyncio.get_running_loop().create_future()
        return SimpleNamespace(result=lambda: asyncio.shield(self.reply))

    def kill_process(self):
        if self.reply:
            self.reply.cancel()

    def reset(self):
        self.kill_process()


@pytest_asyncio.fixture
async def busy_peer(monkeypatch):
    """A real A2A server and client around stub agent chats."""
    from helpers import fasta2a_server, settings

    monkeypatch.setattr(settings, "get_settings", lambda: {
        "a2a_server_enabled": True, "mcp_server_token": "peer-token",
    })
    chats = {}

    def open_chat(_config, type):
        chat = _StubChat()
        chats[chat.id] = chat
        return chat

    monkeypatch.setattr(fasta2a_server, "initialize_agent", lambda: None)
    monkeypatch.setattr(fasta2a_server, "remove_chat", lambda _id: None)
    monkeypatch.setattr(fasta2a_server, "export_json_chat", lambda _chat: "saved")
    monkeypatch.setattr(fasta2a_server, "AgentContext", type("AgentContext", (), {
        "__new__": staticmethod(lambda _cls, config, type: open_chat(config, type)),
        "remove": staticmethod(lambda chat_id: setattr(chats[chat_id], "removed", True)),
    }))
    proxy = fasta2a_server.DynamicA2AProxy()
    connection = AgentConnection("https://peer.invalid/a2a/t-peer-token")
    connection._http_client._transport = httpx.ASGITransport(app=proxy)

    async def send(text):
        """Start a conversation and wait until its chat is running."""
        reply = await asyncio.wait_for(connection.send_message(text, context_id=str(uuid.uuid4())), 2)
        async with asyncio.timeout(2):
            while not (chat := next((c for c in chats.values() if c.reply and c.message == text), None)):
                await asyncio.sleep(0)
        return reply["result"]["task"]["id"], chat

    async def cancel(task_id):
        response = await asyncio.wait_for(connection._http_client.post("/", json={
            "jsonrpc": "2.0", "id": 1, "method": "tasks/cancel", "params": {"id": task_id},
        }), 2)
        return response.json()

    async def finished(task_id):
        return (await asyncio.wait_for(connection.wait_for_completion(task_id, poll_interval=0), 2))["result"]

    try:
        yield SimpleNamespace(connection=connection, send=send, cancel=cancel, finished=finished)
    finally:
        await connection.close()
        await proxy._async_shutdown()


@pytest.mark.asyncio
async def test_a_busy_agent_accepts_and_answers_a_second_task(busy_peer):
    slow_id, slow = await busy_peer.send("slow")
    quick_id, quick = await busy_peer.send("quick")

    quick.reply.set_result("quick answer")
    assert (await busy_peer.finished(quick_id))["history"][-1]["parts"] == [{"text": "quick answer"}]
    assert not slow.reply.done()

    slow.reply.set_result("slow answer")
    assert (await busy_peer.finished(slow_id))["history"][-1]["parts"] == [{"text": "slow answer"}]
    assert slow.removed and quick.removed


@pytest.mark.asyncio
async def test_a_failing_task_leaves_the_others_running(busy_peer):
    failing_id, failing = await busy_peer.send("failing")
    other_id, other = await busy_peer.send("other")

    failing.reply.set_exception(RuntimeError("model is down"))
    assert (await busy_peer.finished(failing_id))["status"]["state"] == "failed"

    other.reply.set_result("still here")
    assert (await busy_peer.finished(other_id))["status"]["state"] == "completed"
    assert failing.removed


@pytest.mark.asyncio
async def test_cancelling_stops_the_running_chat_only(busy_peer):
    cancelled_id, cancelled = await busy_peer.send("cancelled")
    other_id, other = await busy_peer.send("other")

    await busy_peer.cancel(cancelled_id)
    assert (await busy_peer.finished(cancelled_id))["status"]["state"] == "canceled"

    other.reply.set_result("still here")
    assert (await busy_peer.finished(other_id))["status"]["state"] == "completed"
    assert cancelled.reply.cancelled() and cancelled.removed
    assert (await busy_peer.finished(cancelled_id))["status"]["state"] == "canceled"


@pytest.mark.asyncio
async def test_cancelling_an_unknown_or_finished_task_changes_nothing(busy_peer):
    done_id, done = await busy_peer.send("done")
    done.reply.set_result("answer")
    await busy_peer.finished(done_id)

    assert (await busy_peer.cancel("no-such-task"))["error"]["code"] == -32001
    assert (await busy_peer.cancel(done_id))["result"]["status"]["state"] == "completed"

    next_id, following = await busy_peer.send("next")
    following.reply.set_result("still serving")
    assert (await busy_peer.finished(next_id))["status"]["state"] == "completed"
    assert (await busy_peer.finished(done_id))["status"]["state"] == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize(("error", "text"), [
    (httpx.ReadTimeout(""), "did not answer in time"),
    (httpx.ReadError(""), "ReadError"),
    (ValueError("bad reply"), "bad reply"),
])
async def test_a_failed_send_always_says_why(monkeypatch, error, text):
    async def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(AgentConnection, "get_agent_card", fail)
    tool = _make_tool({})
    tool.agent.get_data = lambda _key: None
    tool.agent.read_prompt = lambda _name, **kwargs: f"A2A chat error: {kwargs['error']}"

    reply = await tool.execute(agent_url="https://peer.invalid/a2a/t-peer-token", message="hi")

    assert text in reply.message
    assert "peer-token" not in reply.message


@pytest_asyncio.fixture
async def talk(monkeypatch):
    """The A2A tool talking to a real server and real chats. The model answers with all it can read."""
    from agent import Agent, AgentContext, LoopData
    from helpers import fasta2a_server, images, settings

    monkeypatch.setattr(settings, "get_settings", lambda real=settings.get_settings: {
        **real(), "a2a_server_enabled": True, "mcp_server_token": "peer-token",
    })
    release = Event()

    async def monologue(agent):
        agent.loop_data = LoopData()
        seen = agent.history.output_text()
        for message in agent.history.output_langchain():
            images.prepare_content(message.content)  # as every model call does; needs the files
        if "PICTURE" in seen.splitlines()[-1]:
            agent.hist_add_message(False, content={
                "raw_content": [{"type": "image_url", "image_url": {"url": f"/a0/usr/chats/{agent.context.id}/shot.png"}}],
                "preview": "<shot>",
            })
        if "WAIT" in seen.splitlines()[-1]:
            await asyncio.to_thread(release.wait, 5)
        if "FAIL" in seen.splitlines()[-1]:
            raise RuntimeError("model is down")
        agent.hist_add_ai_response("answered")
        return seen

    async def raise_it(_context, _location, error):
        raise error

    monkeypatch.setattr(Agent, "monologue", monologue)
    monkeypatch.setattr(AgentContext, "handle_exception", raise_it)
    proxy = fasta2a_server.DynamicA2AProxy()
    init = AgentConnection.__init__

    def connect(connection, *args, **kwargs):
        init(connection, *args, **kwargs)
        connection._http_client._transport = httpx.ASGITransport(app=proxy)

    monkeypatch.setattr(AgentConnection, "__init__", connect)
    wait = AgentConnection.wait_for_completion
    monkeypatch.setattr(AgentConnection, "wait_for_completion",
                        lambda self, task_id: wait(self, task_id, poll_interval=0.01, max_wait=5))

    def asker():
        data = {}
        tool = _make_tool({})
        tool.agent.get_data, tool.agent.set_data, tool.agent.data = data.get, data.__setitem__, data
        tool.agent.read_prompt = lambda name, **kwargs: f"{name} {kwargs.get('error', '')}"

        async def ask(message, **kwargs):
            url = "https://peer.invalid/a2a/t-peer-token"
            return (await tool.execute(agent_url=url, message=message, **kwargs)).message

        ask.agent = tool.agent
        return ask

    before = {chat.id for chat in AgentContext.all()}
    try:
        yield SimpleNamespace(asker=asker, release=release)
    finally:
        release.set()
        await proxy._async_shutdown()
    assert {chat.id for chat in AgentContext.all()} == before


@pytest.mark.asyncio
async def test_a_follow_up_remembers_its_own_conversation_only(talk):
    ask, other = talk.asker(), talk.asker()

    await ask("the code word is BANANA")
    follow_up = await ask("what was the code word?")

    assert follow_up.index("BANANA") < follow_up.index("answered") < follow_up.index("what was the code word?")
    assert "BANANA" not in await other("hello")
    assert "BANANA" not in await ask("start over", reset=True)
    assert "BANANA" not in await ask("and again")


@pytest.mark.asyncio
async def test_a_follow_up_survives_a_reload_of_the_asking_chat_without_saving_the_token(talk):
    ask, reloaded = talk.asker(), talk.asker()
    await ask("the code word is BANANA")

    saved = json.dumps({key: value for key, value in ask.agent.data.items() if not key.startswith("_")})
    reloaded.agent.data.update(json.loads(saved))

    assert "peer-token" not in saved
    assert "BANANA" in await reloaded("what was the code word?")


@pytest.mark.asyncio
async def test_a_conversation_goes_on_after_a_picture_or_a_failure(talk):
    ask = talk.asker()
    await ask("the code word is BANANA")
    await ask("PICTURE")
    assert "FAIL" not in await ask("FAIL")

    follow_up = await ask("what was the code word?")
    assert "BANANA" in follow_up and "PICTURE" in follow_up


@pytest.mark.asyncio
async def test_messages_of_one_conversation_take_turns(talk):
    ask = talk.asker()
    await ask("hello")
    first = asyncio.create_task(ask("WAIT for it"))
    await asyncio.sleep(0.1)
    second = asyncio.create_task(ask("next"))
    await asyncio.sleep(0.1)
    assert not first.done() and not second.done()

    talk.release.set()
    assert "next" not in await first
    assert "WAIT for it" in await second


@pytest.mark.asyncio
async def test_a_follow_up_finds_a_job_the_tool_gave_up_on(talk, monkeypatch):
    ask = talk.asker()
    with monkeypatch.context() as patch:
        async def give_up(*_args):
            raise TimeoutError("did not complete")

        patch.setattr(AgentConnection, "wait_for_completion", give_up)
        assert "did not complete" in await ask("WAIT for BANANA")

    talk.release.set()
    assert "BANANA" in await ask("done yet?")


@pytest.mark.asyncio
async def test_only_the_most_recently_used_conversations_are_kept(talk, monkeypatch):
    from helpers import fasta2a_server

    monkeypatch.setattr(fasta2a_server, "MAX_CONVERSATIONS", 2)
    first, second, third = talk.asker(), talk.asker(), talk.asker()
    await first("first BANANA")
    await second("second CHERRY")
    await first("still here")
    await third("third")

    assert "BANANA" in await first("follow-up")
    assert "CHERRY" not in await second("follow-up")
