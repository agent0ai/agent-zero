import asyncio
import sys
import time
from types import SimpleNamespace

import pytest

from plugins._a0_acp.helpers import direct_chat as chat


@pytest.fixture(autouse=True)
def direct_chat_on(monkeypatch):
    monkeypatch.setattr(chat, "enabled", lambda: True)

_FAKE_AGENT = r'''
import json, os, sys

MODELS = [{"value": "small", "name": "Small"}, {"group": "big", "name": "Big ones", "options": [{"value": "large", "name": "Large", "description": "Slow"}]}]
state = {"model": "small", "effort": "low"}

def send(**msg):
    print(json.dumps({"jsonrpc": "2.0", **msg}), flush=True)

def update(**fields):
    send(method="session/update", params={"sessionId": "s1", "update": fields})

def options():
    return {"configOptions": [
        {"id": "model", "name": "Model", "category": "model", "type": "select", "currentValue": state["model"], "options": MODELS},
        {"id": "effort", "name": "Effort", "category": "thought_level", "type": "select", "currentValue": state["effort"],
         "options": [{"value": "low", "name": "Low"}] + [{"value": "high", "name": "High"}] * (state["model"] == "large")},
        {"id": "mode", "name": "Mode", "category": "mode", "type": "select", "currentValue": "default", "options": [{"value": "default", "name": "Default"}]},
    ]}

for line in sys.stdin:
    msg = json.loads(line)
    method, params = msg["method"], msg.get("params") or {}
    if method == "initialize":
        takes_gateway = ((params.get("clientCapabilities") or {}).get("auth") or {}).get("_meta", {}).get("gateway")
        send(id=msg["id"], result={"protocolVersion": 1, "agentCapabilities": {"loadSession": True, "promptCapabilities": {"image": True}},
                                   "authMethods": [{"id": "login"}] + [{"id": "gateway"}] * bool(takes_gateway)})
    elif method == "authenticate":
        gateway = params["_meta"]["gateway"]
        state["model"] = f"{gateway['providerName']}@{gateway['baseUrl']} {gateway['headers']} leaked={'A0_ACP_GATEWAY_HEADERS' in os.environ}"
        os.environ.pop("FAKE_AUTH")
        send(id=msg["id"], result={})
    elif method == "session/new":
        if os.environ.get("FAKE_AUTH"):
            send(id=msg["id"], error={"code": -32000, "message": "Authentication required"})
            continue
        send(id=msg["id"], result={"sessionId": "s1", **options()})
    elif method == "session/load":
        if params["sessionId"] != "s1":
            send(id=msg["id"], error={"code": -32002, "message": "No such session"})
            continue
        update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "an old reply"})
        send(id=msg["id"], result=options())
    elif method == "session/set_config_option":
        state[params["configId"]] = params["value"]
        send(id=msg["id"], result=options())
    elif method == "session/prompt" and os.environ.get("FAKE_FAILURE"):
        update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "Credit balance is too low"})
        data = {"errorKind": os.environ["FAKE_FAILURE"], "rateLimit": {"resetsAt": 4000000000}}
        send(id=msg["id"], error={"code": -32603, "message": "Internal error", "data": data})
    elif method == "session/prompt":
        blocks = [block["type"] for block in params["prompt"]]
        update(sessionUpdate="session_info_update", title="Run the test suite")
        update(sessionUpdate="usage_update", used=1200, size=200000, _meta={"_fake/rateLimit": {"rateLimitType": "five_hour", "utilization": 0.4, "resetsAt": 1800000000, "status": "allowed"}})
        update(sessionUpdate="usage_update", used=2400, size=200000, cost={"amount": 0.1, "currency": "USD"})
        update(sessionUpdate="agent_thought_chunk", content={"type": "text", "text": "Tests "})
        update(sessionUpdate="agent_thought_chunk", content={"type": "text", "text": "first."})
        update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "I will run "})
        update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "the tests."})
        update(sessionUpdate="tool_call", toolCallId="t1", title="Terminal", kind="execute", status="in_progress")
        update(sessionUpdate="tool_call_update", toolCallId="t1", title="python -m pytest", status="completed")
        update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": f"Done with {state['model']}/{state['effort']}, got {blocks}."})
        send(id=msg["id"], result={"stopReason": "end_turn"})
'''


class _Log:
    def __init__(self):
        self.items = []

    def log(self, **fields):
        item = SimpleNamespace(**fields)
        item.update = lambda **changes: vars(item).update(changes)
        self.items.append(item)
        return item


@pytest.fixture
def chat_with(tmp_path, monkeypatch):
    """A chat handed to a fake agent; returns run(**choice) -> (turn, answer)."""
    script = tmp_path / "fake_agent.py"
    script.write_text(_FAKE_AGENT)
    table = {"fake": ("Fake", [sys.executable, str(script)], {}, [])}
    monkeypatch.setattr(chat, "_table", lambda: table)
    context = SimpleNamespace(id="acp-chat-test", log=_Log())
    agent = SimpleNamespace(context=context)

    def run(message="run the tests", files=(), **choice):
        chosen = {"agent": "fake", "cwd": str(tmp_path), **choice}
        turn = chat.Turn(context.log, "Fake")
        request = {**chat._launch(context, chosen, False), **({"message": message, "files": list(files)} if message else {})}
        other = asyncio.run(chat._exchange(agent, chat._client(request), turn.show))
        return turn, turn.finish(other) if message else ""

    run.table, run.log = table, context.log
    return run


def test_a_turn_shows_messages_thoughts_and_actions(chat_with):
    turn, answer = chat_with()

    shown = [(item.type, getattr(item, "kvps", None) or item.heading if item.type != "response" else item.content) for item in chat_with.log.items]
    assert shown == [
        ("acp_chat_thought", {"agent": "Fake", "thoughts": "Tests first."}),
        ("response", "I will run the tests."),
        ("acp_chat_action", {"agent": "Fake"}),
        ("response", "Done with small/low, got ['text']."),
    ]
    assert chat_with.log.items[2].heading == "python -m pytest"
    assert answer == "Done with small/low, got ['text']." and turn.session == "s1" and turn.name == "Run the test suite"
    # the plan limit the agent reported once; its context use is left to Agent Zero's own meter
    assert turn.usage == {"limit": {"kind": "five_hour", "used": 0.4, "resets": 1800000000, "status": "allowed"}}
    assert all(item.finished for item in chat_with.log.items if item.type == "response")


def test_the_agents_models_and_efforts_are_offered_and_the_chosen_ones_applied(chat_with):
    turn, _ = chat_with(message="")
    assert [(choice["id"], choice["value"], [entry["value"] for entry in choice["values"]]) for choice in turn.options] == [
        ("model", "small", ["small", "large"]),
        ("effort", "low", ["low"]),
    ]
    assert turn.options[0]["values"][1] == {"value": "large", "name": "Large", "description": "Slow"} and not chat_with.log.items

    turn, answer = chat_with(config={"model": "large", "effort": "high", "mode": "x"})
    assert "Done with large/high" in answer and [choice["value"] for choice in turn.options] == ["large", "high"]
    assert "Done with small/low" in chat_with(config={"model": "retired"})[1]


def test_sessions_continue_and_a_lost_one_starts_anew(chat_with):
    turn, answer = chat_with(session="s1")
    assert turn.session == "s1" and "an old reply" not in "".join(turn.said)

    assert chat_with(session="gone")[0].session == "s1"


def test_attachments_reach_the_agent(chat_with, tmp_path):
    image, notes = tmp_path / "shot.png", tmp_path / "notes.md"
    image.write_bytes(b"\x89PNG")
    notes.write_text("hi")

    assert "got ['text', 'image', 'resource_link']" in chat_with(files=[str(image), str(notes), str(tmp_path / "missing.txt")])[1]


def test_a_turn_that_cannot_answer_says_what_to_do(chat_with, tmp_path):
    chat_with.table["fake"] = ("Fake", chat_with.table["fake"][1], {"FAKE_AUTH": "1"}, [])
    assert "needs a sign-in" in chat_with()[1] and chat_with.log.items[-1].type == "warning"

    chat_with.table["fake"] = ("Fake", ["definitely-not-installed-acp"], {}, [])
    missing = chat_with()[1]
    assert "could not find the definitely-not-installed-acp command inside the Agent Zero container" in missing and "send your message again" in missing

    chat_with.table["fake"] = ("Fake", [sys.executable, "-c", "raise SystemExit('boom')"], {}, ["npx-missing-here"])
    assert "could not find the npx-missing-here command" in chat_with()[1]
    chat_with.table["fake"] = ("Fake", [sys.executable, "-c", "raise SystemExit('boom')"], {}, [])
    assert "Fake could not answer" in chat_with()[1] and "boom" in chat_with.log.items[-1].content
    assert "Folder not found" in chat_with(cwd=str(tmp_path / "nowhere"))[1]


def test_installed_agents_are_listed(chat_with, monkeypatch):
    chat_with.table["ghost"] = ("Ghost", ["definitely-not-installed-acp"], {}, [])
    monkeypatch.setattr(chat, "_ready", {})

    assert asyncio.run(chat.ready(SimpleNamespace(id="acp-chat-test", agent0=SimpleNamespace(context=SimpleNamespace(id="acp-chat-test"))))) == ["fake"]


def test_output_that_repeats_or_ends_mid_line_counts_each_event_once(monkeypatch):
    first, second = '{"a0acp": 1, "text": "Hel"}\n', '{"a0acp": 2, "text": "lo"}\n'

    async def chunks(code, feed, secrets):
        feed(first + second[:9])
        feed(first + second + "noise\n")
        feed(second + '{"a0acp": 3, "done": "end_turn"}\n')

    monkeypatch.setattr(chat, "_run_here", chunks)
    turn = chat.Turn(_Log(), "Fake")
    other = asyncio.run(chat._exchange(SimpleNamespace(context=SimpleNamespace(id="acp-chat-test")), "", turn.show))

    assert turn.finish(other) == "Hello" and other == ["noise"] and len(turn.log.items) == 1


def test_a_chat_with_a_coding_agent_passes_the_model_setup_gate():
    from plugins._a0_acp.extensions.python.user_message_ui._20_acp_direct_chat import AcpDirectChatNeedsNoModel as AcpChatNeedsNoModel

    def gate(choice):
        agent = SimpleNamespace(context=SimpleNamespace(get_data=lambda key: choice, type=None))
        data = {"message": "hi", "model_not_configured": True}
        asyncio.run(AcpChatNeedsNoModel(agent=agent).execute(data=data))
        return data

    assert "model_not_configured" not in gate({"agent": "claude"})
    assert gate(None)["model_not_configured"] and gate({"agent": "ghost"})["model_not_configured"]


def test_a_lookup_remembers_why_an_agent_has_no_models(chat_with, monkeypatch):
    data = {chat.CONTEXT_KEY: {"agent": "fake", "cwd": ""}}
    context = SimpleNamespace(id="acp-chat-test", get_data=data.get, set_data=data.__setitem__)
    context.agent0 = SimpleNamespace(context=context)
    monkeypatch.setattr(chat, "save_tmp_chat", lambda context: None)
    monkeypatch.setattr(chat, "_launch", lambda context, chosen, host: {"command": chat_with.table["fake"][1], "env": chat_with.table["fake"][2], "cwd": None})

    asyncio.run(chat.options(context))
    assert [choice["id"] for choice in data[chat.CONTEXT_KEY]["options"]] == ["model", "effort"] and not data[chat.CONTEXT_KEY]["problem"]

    chat_with.table["fake"] = ("Fake", chat_with.table["fake"][1], {"FAKE_AUTH": "1"}, [])
    asyncio.run(chat.options(context))
    label, heading, text = chat.explain("Fake", False, *data[chat.CONTEXT_KEY]["problem"])
    assert (label, heading) == ("Sign-in needed", "Fake needs a sign-in") and "do not sign this agent in" in text
    assert "A0 Launcher" not in chat.explain("Fake", True, "signin")[2]
    assert "OAuth Connections" in chat.explain("Fake", False, "signin", bridged=True)[2]


def test_an_agent_that_is_not_signed_in_uses_the_offered_gateway(chat_with, monkeypatch):
    gateway = {"baseUrl": "http://127.0.0.1:80/oauth/x/v1", "providerName": "Agent Zero", "headers": {"Authorization": "Bearer s3cret"}}
    monkeypatch.setattr(chat, "_gateway", lambda context, name: gateway)

    turn, answer = chat_with()
    assert turn.via is None and "Done with small/low" in answer  # signed in itself: the gateway stays unused

    chat_with.table["fake"] = ("Fake", chat_with.table["fake"][1], {"FAKE_AUTH": "1"}, [])
    turn, answer = chat_with()
    assert turn.via == "gateway" and "Agent Zero@http://127.0.0.1:80/oauth/x/v1 {'Authorization': 'Bearer s3cret'} leaked=False" in answer
    code, secrets = chat._client({"gateway": gateway})
    assert "s3cret" not in code and "s3cret" in secrets["A0_ACP_GATEWAY_HEADERS"]

    monkeypatch.setattr(chat, "_gateway", lambda context, name: None)
    assert "needs a sign-in" in chat_with()[1]


def test_codex_runs_unsandboxed_only_inside_the_container(monkeypatch):
    monkeypatch.setattr(chat, "_gateway", lambda context, name: None)
    chosen = {"agent": "codex", "cwd": "/work"}

    assert chat._launch(None, chosen, host=False)["env"]["INITIAL_AGENT_MODE"] == "agent-full-access"
    assert "INITIAL_AGENT_MODE" not in chat._launch(None, chosen, host=True)["env"]


def test_agent_zero_hooks_around_a_turn_run_only_when_it_has_a_model(monkeypatch):
    called, progress = [], []

    async def hooks(point, agent, **kwargs):
        called.append(point)

    async def turn(agent):
        return "done"

    monkeypatch.setattr(chat.extension, "call_extensions_async", hooks)
    monkeypatch.setattr(chat, "_turn", turn)
    monkeypatch.setattr(chat, "save_tmp_chat", lambda context: None)
    monkeypatch.setattr(chat, "LoopData", lambda **kwargs: SimpleNamespace(**kwargs))
    context = SimpleNamespace(task=SimpleNamespace(is_alive=lambda: True), log=SimpleNamespace(set_initial_progress=lambda: progress.append(True)), get_data=lambda key: None)
    agent = SimpleNamespace(context=context, last_user_message=None, intervention=None)

    monkeypatch.setattr(chat, "_has_own_models", lambda agent: True)
    assert asyncio.run(chat.answer(agent)) == "done" and called == ["monologue_start", "monologue_end"] and not progress

    called.clear()
    monkeypatch.setattr(chat, "_has_own_models", lambda agent: False)
    assert asyncio.run(chat.answer(agent)) == "done" and not called and progress


def _chat(data=None, logs=(), kind=chat.AgentContextType.USER, name=""):
    data = {} if data is None else data
    context = SimpleNamespace(id="acp-chat-test", name=name, type=kind, log=SimpleNamespace(logs=list(logs)), get_data=data.get, set_data=data.__setitem__)
    return context, data


def test_a_new_chat_starts_with_the_last_agent_and_its_model(tmp_path, monkeypatch):
    setting = {"new_chats": "last"}
    monkeypatch.setattr(chat, "_LAST", tmp_path / "last.json")
    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [], {}, []), "other": ("Other", [], {}, [])})
    monkeypatch.setattr(chat.plugins, "get_plugin_config", lambda name: setting)

    def started(**kwargs):
        context, data = _chat(**kwargs)
        chat.adopt(context)
        return data.get(chat.CONTEXT_KEY)

    assert started() is None  # nothing chosen yet
    used, _ = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": "/work", "session": "s1", "config": {"model": "large"}, "options": [{"id": "model"}]}})
    chat.note(used)
    assert started() == {"agent": "fake", "cwd": "", "config": {"model": "large"}, "options": [{"id": "model"}]}
    assert chat.remembered("fake")["config"] == {"model": "large"} and chat.remembered("other") == {}

    # only a chat started in the Web UI that nobody has written in
    greeting, message = SimpleNamespace(type="response"), SimpleNamespace(type="user")
    assert started(logs=[greeting])["agent"] == "fake" and started(logs=[message]) is None and started(logs=[greeting, greeting]) is None
    assert started(kind=chat.AgentContextType.TASK) is None
    assert started(data={"acp_session": True}) is None
    assert started(data={chat.CONTEXT_KEY: {"agent": "", "cwd": ""}}) == {"agent": "", "cwd": ""}

    setting["new_chats"] = "other"
    assert started() == {"agent": "other", "cwd": ""}
    setting["new_chats"] = ""
    assert started() is None

    setting["new_chats"] = "last"
    back, _ = _chat({chat.CONTEXT_KEY: {"agent": "", "cwd": ""}})
    chat.note(back)  # handed back to Agent Zero: new chats follow
    assert started() is None and chat.remembered("fake")["config"] == {"model": "large"}


def test_a_direct_chat_is_named_by_its_first_words_then_by_the_agent(monkeypatch):
    marked = []
    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [], {}, [])})
    monkeypatch.setattr(chat, "mark_dirty_all", lambda **kwargs: marked.append(kwargs))
    context, data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": ""}})
    agent = SimpleNamespace(context=context)

    chat._name(agent, "too early")
    assert context.name == ""  # naming is the chat's only once a turn starts
    chat._take_naming(context)
    assert data["chat_naming_manual"] is True  # Agent Zero's own naming stands down
    chat._name(agent, "please  run\nthe tests " + "and more " * 20)
    assert context.name.startswith("please run the tests and more") and context.name.endswith("…") and len(context.name) == 60
    chat._name(agent, "a second message")
    assert context.name.startswith("please run")  # only the first message names a chat
    chat._name(agent, "Run the test suite", again=True)
    assert context.name == "Run the test suite" and data[chat.CONTEXT_KEY]["named"] == "Run the test suite" and len(marked) == 2

    # another coding agent goes on naming it; Agent Zero takes its own naming back
    assert chat.naming(context, data[chat.CONTEXT_KEY], "fake") == {"named": "Run the test suite"}
    assert chat.naming(context, data[chat.CONTEXT_KEY], "") == {} and data["chat_naming_manual"] is False

    context.name = "Mine"  # renamed by the user
    chat._name(agent, "Another title", again=True)
    assert context.name == "Mine"

    # a name Agent Zero gave is replaced by the agent's title, one the user gave never is
    auto, auto_data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": ""}}, name="Named by Agent Zero")
    chat._take_naming(auto)
    chat._name(SimpleNamespace(context=auto), "opening words")
    assert auto.name == "Named by Agent Zero"
    chat._name(SimpleNamespace(context=auto), "The agent's title", again=True)
    assert auto.name == "The agent's title"
    manual, manual_data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": ""}, "chat_naming_manual": True}, name="Mine")
    chat._take_naming(manual)
    chat._name(SimpleNamespace(context=manual), "The agent's title", again=True)
    assert manual.name == "Mine" and "named" not in manual_data[chat.CONTEXT_KEY]


def test_your_own_agents_join_the_built_in_ones(monkeypatch):
    setting = {"custom_agents": [
        {"name": "Gemini CLI", "command": "gemini --acp"}, {"name": " My  Agent ", "command": "node 'my agent.js' --stdio"},
        {"name": "", "command": "nameless"}, {"name": "Broken", "command": "sh -c 'oops"}, {"name": "Fake", "command": "other"},
    ]}
    monkeypatch.setattr(chat, "_builtin", lambda: {"fake": ("Fake", ["fake"], {}, [])})
    monkeypatch.setattr(chat.plugins, "get_plugin_config", lambda name: setting)

    assert chat.agents() == {"fake": "Fake", "custom-gemini-cli": "Gemini CLI", "custom-my-agent": "My Agent", "custom-fake": "Fake"}
    assert chat._table()["custom-my-agent"][1] == ["node", "my agent.js", "--stdio"]
    setting["custom_agents"] = None
    assert chat.agents() == {"fake": "Fake"}


def test_everything_stands_down_while_direct_chat_is_off(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "_LAST", tmp_path / "last.json")
    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [], {}, [])})
    monkeypatch.setattr(chat, "_config", lambda: {"new_chats": "fake"})
    picked, _ = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": ""}})
    fresh, data = _chat()

    monkeypatch.setattr(chat, "enabled", lambda: False)
    chat.adopt(fresh)
    assert chat.state(picked) == {} and chat.CONTEXT_KEY not in data  # Agent Zero answers, new chats stay with it

    monkeypatch.setattr(chat, "enabled", lambda: True)
    chat.adopt(fresh)
    assert chat.state(picked)["agent"] == "fake" and data[chat.CONTEXT_KEY]["agent"] == "fake"  # a chat's choice comes back with the mode


def test_usage_comes_from_the_agent_and_from_the_account_agent_zero_lends(monkeypatch):
    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [], {}, [])})
    monkeypatch.setattr(chat, "_account_windows", lambda name: [{"title": "Fake 5h", "remaining_percent": 80, "reset_at": 1800000000}])
    context, data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": ""}})

    chat._remember(context, data[chat.CONTEXT_KEY], "s1", [], usage={"limit": {"kind": "five_hour"}})
    chat._remember(context, data[chat.CONTEXT_KEY], "s1", [])
    assert chat.usage(context) == {"limit": {"kind": "five_hour"}}  # no account of this agent can be connected

    # an agent with an account under OAuth Connections shows its windows wherever it runs
    monkeypatch.setattr(chat, "BRIDGED", {"fake": "fake_oauth"})
    assert chat.usage(context)["windows"][0]["title"] == "Fake 5h" and chat.usage(context)["lent"] is False
    data[chat.CONTEXT_KEY]["via"] = "gateway"
    assert chat.usage(context)["lent"] is True
    monkeypatch.setattr(chat, "_account_windows", lambda name: [])  # not connected
    assert "windows" not in chat.usage(context)


def test_an_agent_that_returns_continues_its_session_and_is_told_what_it_missed(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "_LAST", tmp_path / "last.json")
    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [], {}, []), "other": ("Other", [], {}, [])})
    context, data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": "", "session": "s1", "seen": 20.0, "config": {"model": "large"}}})

    chat.hand(context, "", "")  # to Agent Zero
    assert chat.state(context) == {} and data[chat.CONTEXT_KEY]["sessions"] == {"fake@here": {"session": "s1", "cwd": "", "seen": 20.0}}
    chat.hand(context, "other", "")
    assert "session" not in chat.state(context)
    chat.hand(context, "fake", "")  # back: its own session, and when it last saw the chat
    assert (chat.state(context)["session"], chat.state(context)["seen"]) == ("s1", 20.0)
    chat.hand(context, "fake", "/elsewhere")  # another folder is another session
    assert "session" not in chat.state(context)

    said = [("response", "", "Hello! I am Agent Zero.", 1), ("user", "", "first", 10), ("response", "icon://chat Fake: Responding", "one", 15),
            ("user", "", "second", 30), ("response", "icon://chat A0: Responding", "two", 35), ("util", "Memorizing", "noise", 36), ("user", "", "third", 40)]
    context.log.logs = [SimpleNamespace(type=kind, heading=heading, content=content, timestamp=float(at)) for kind, heading, content, at in said]
    assert chat._earlier(context, "third", 20.0) == "User: second\n\nAgent Zero: two"
    assert chat._earlier(context, "third", 0) == "User: first\n\nFake: one\n\nUser: second\n\nAgent Zero: two"
    assert chat._earlier(context, "third", 36.0) == ""  # nothing missed
    monkeypatch.setattr(chat, "_EARLIER", 20)
    assert chat._earlier(context, "third", 0).startswith("(older messages left out)") and chat._earlier(context, "third", 0).endswith("Agent Zero: two")


def test_what_an_agent_missed_goes_in_front_of_the_message():
    from plugins._a0_acp.helpers import direct_chat_client as client

    text = client._prompt({"message": "third"}, {}, "User: second")[0]["text"]
    assert text.startswith("<earlier_in_this_chat>") and "User: second" in text and text.endswith("</earlier_in_this_chat>\n\nthird")
    assert client._prompt({"message": "third"}, {})[0]["text"] == "third"


def test_an_empty_balance_and_a_plan_limit_say_what_to_do(chat_with):
    chat_with.table["fake"] = ("Fake", chat_with.table["fake"][1], {"FAKE_FAILURE": "billing_error"}, [])
    turn, answer = chat_with()
    assert turn.error == ("billing", "") and answer.startswith("Fake has no credit left.")
    assert "sign Fake in with your subscription" in answer and "Internal error" not in answer

    chat_with.table["fake"] = ("Fake", chat_with.table["fake"][1], {"FAKE_FAILURE": "rate_limit"}, [])
    turn, answer = chat_with()
    assert turn.error == ("limit", "4000000000") and answer.startswith("Fake reached its plan limit.") and "It resets in about" in answer
    assert chat.explain("Fake", True, "limit")[2] == "The plan Fake is signed in with on your connected computer has no usage left for now. Wait for it, or choose another model or agent."


_FAKE_CLI = r"""
import json, os, sys
home = os.environ["FAKE_HOME"]
if sys.argv[1:] == ["status"]:
    print(json.dumps({"loggedIn": os.path.exists(home + "/signed"), "own": os.environ.get("FAKE_EXECUTABLE")}))
else:
    print("Opening browser...\\nIf it did not open, visit:\\nhttps://vendor.example/authorize?code=true&state=s1", flush=True)
    while True:
        sys.stdout.write("Paste code here if prompted > "); sys.stdout.flush()
        code = sys.stdin.readline().strip()
        if not code: sys.exit(1)
        if code == "good#code":
            open(home + "/signed", "w").close(); print("Login successful."); break
        print("That does not look like the full code.", flush=True)
"""


def _wait(until):
    for _ in range(200):
        if until():
            return True
        time.sleep(0.05)
    return False


def test_signing_in_from_the_chat_and_the_check_that_asks_for_it(tmp_path, monkeypatch):
    from plugins._a0_acp.helpers import direct_chat_sign_in as sign_in

    script = tmp_path / "cli.py"
    script.write_text(_FAKE_CLI)
    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [sys.executable, str(script)], {"FAKE_HOME": str(tmp_path)}, [])})
    monkeypatch.setattr(chat, "SIGN_IN", {"fake": {"status": ["status"], "plan": ["login"], "console": ["login"]}})
    monkeypatch.setattr(chat, "save_tmp_chat", lambda context: None)
    context, data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": str(tmp_path)}})
    context.agent0 = SimpleNamespace(context=context)

    asyncio.run(chat.options(context))  # picking the agent is enough to learn that nobody is signed in
    assert data[chat.CONTEXT_KEY]["problem"] == ["signin", ""] and data[chat.CONTEXT_KEY]["where"] == "here"

    try:
        sign_in.start(context, "plan")
        assert _wait(lambda: sign_in.report(context)["link"] == "https://vendor.example/authorize?code=true&state=s1")
        sign_in.type(context, "wrong")
        assert _wait(lambda: "full code" in sign_in.report(context)["note"]) and sign_in.report(context)["running"]
        sign_in.type(context, "wrong again")  # a second mistake is answered too
        assert not sign_in.report(context)["note"] and _wait(lambda: "full code" in sign_in.report(context)["note"])
        sign_in.type(context, " good#code ")
        assert _wait(lambda: not sign_in.report(context)["running"])
        done = sign_in.report(context)
        assert done["signed"] and not done["error"] and "good#code" not in str(done) + str(data)
        sign_in.start(context, "plan")
        assert _wait(lambda: sign_in.report(context)["link"])
    finally:
        sign_in.stop(context)
    assert sign_in.report(context) is None


def test_a_program_the_adapter_brings_along_need_not_be_installed(chat_with, monkeypatch):
    chat_with.table["fake"] = ("Fake", chat_with.table["fake"][1], {"FAKE_EXECUTABLE": "not-installed-cli"}, ["not-installed-cli"])
    assert chat_with()[0].error == ("missing", "not-installed-cli")
    monkeypatch.setattr(chat, "_BUNDLED", {"not-installed-cli": "FAKE_EXECUTABLE"})
    monkeypatch.setattr(chat, "_ready", {})
    assert "Done with small/low" in chat_with()[1]
    assert asyncio.run(chat.ready(SimpleNamespace(id="acp-chat-test", agent0=SimpleNamespace(context=SimpleNamespace(id="acp-chat-test"))))) == ["fake"]


def test_a_chat_stays_where_its_agent_first_answered(monkeypatch):
    connected, runs_there = [True], ["fake"]

    async def ready(context):
        return runs_there

    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [], {}, [])})
    monkeypatch.setattr(chat, "SIGN_IN", {"fake": {}})
    monkeypatch.setattr(chat, "on_host", lambda context: connected[0])
    monkeypatch.setattr(chat, "ready", ready)
    context, data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": ""}})
    held = lambda: chat.state(context)

    runs_there.clear()  # connected, but that computer cannot run it
    asyncio.run(chat.settle(context))
    assert held()["where"] == "here"
    runs_there.append("fake")  # nothing was said yet, so it may still change
    asyncio.run(chat.settle(context))
    assert held()["where"] == "host" and chat.place(context)

    chat._remember(context, held(), "on-host", [], seen=20.0)
    connected[0] = False  # the computer goes: the chat waits for it instead of moving
    asyncio.run(chat.settle(context))
    assert held()["where"] == "host" and chat.away(context)
    label, _, text = chat.explain("Fake", True, "away")
    assert label == "Not connected" and "continue inside Agent Zero" in text

    chat.move(context, False)  # the user's choice
    assert not chat.away(context) and "session" not in held() and "seen" not in held()
    chat._remember(context, held(), "inside", [], seen=30.0)
    connected[0] = True
    asyncio.run(chat.settle(context))
    assert held()["session"] == "inside"  # and it does not jump back either
    chat.move(context, True)
    assert (held()["session"], held()["seen"]) == ("on-host", 20.0)
    chat.hand(context, "", "")
    chat.hand(context, "fake", "")  # an agent returns to the place where it was last
    assert (held()["where"], held()["session"]) == ("here", "inside")


def test_the_api_offers_the_sign_in_and_moves_a_chat_only_when_asked(monkeypatch):
    from plugins._a0_acp.api import direct_chat as api

    async def ready(context):
        return ["other"]

    done = []
    monkeypatch.setattr(chat, "_table", lambda: {"fake": ("Fake", [], {}, []), "other": ("Other", [], {}, [])})
    monkeypatch.setattr(chat, "SIGN_IN", {"fake": {}})
    monkeypatch.setattr(chat, "ready", ready)
    monkeypatch.setattr(chat, "note", lambda context: None)
    monkeypatch.setattr(api, "save_tmp_chat", lambda context: None)
    monkeypatch.setattr(api.sign_in, "start", lambda context, how: done.append(how))
    monkeypatch.setattr(api.sign_in, "type", lambda context, code: done.append(code))
    context, data = _chat({chat.CONTEXT_KEY: {"agent": "fake", "cwd": "", "where": "host", "seen": 20.0, "session": "s1", "problem": ["signin", ""]}})
    context.agent0, context.is_running = SimpleNamespace(context=context), lambda: False
    monkeypatch.setattr(api.AgentContext, "get", staticmethod(lambda id: context))
    call = lambda **fields: asyncio.run(api.DirectChat.process(None, {"context_id": "x", **fields}, None))

    found = call(action="ready")
    assert found["ready"] == ["other", "fake"]  # always on offer
    assert found["problem"]["kind"] == "away" and not found["problem"]["sign_in"] and found["place"] == "host"  # its computer is gone
    assert call(action="move", host=True)["place"] == "here" and data[chat.CONTEXT_KEY]["sessions"]["fake@host"]["session"] == "s1"
    data[chat.CONTEXT_KEY]["problem"] = ["signin", ""]
    assert call(action="get")["problem"]["sign_in"] is True
    call(action="sign_in", how="plan")
    call(action="sign_in", how="--evil")
    assert "a#b" not in str(call(action="sign_in_code", code="a#b"))
    assert done == ["plan", "a#b"]
