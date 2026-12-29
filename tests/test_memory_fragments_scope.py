import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import LoopData
from helpers.history import History
from plugins._memory.extensions.python.monologue_end import _50_memorize_fragments as module
from plugins._memory.helpers.memory import Memory


class FakeAgent:
    def __init__(self):
        self.data = {}
        self.history = History(agent=self)
        self.read = []
        self.fail = False

    def get_data(self, key):
        return self.data.get(key)

    def set_data(self, key, value):
        self.data[key] = value

    def read_prompt(self, name, **_kwargs):
        return name

    async def call_utility_model(self, system, message, background=False):
        self.read.append(message)
        if self.fail:
            raise RuntimeError("model unavailable")
        return "[]"

    def turn(self, text, end=True):
        user = self.history.add_message(False, text)
        self.history.add_message(True, f"answer to {text}")
        if end:
            log = SimpleNamespace(update=lambda **_kwargs: None)
            asyncio.run(module.MemorizeMemories(agent=self).memorize(LoopData(user_message=user), log))


def make_agent(monkeypatch):
    async def get(_agent):
        return None

    monkeypatch.setattr(Memory, "get", staticmethod(get))
    monkeypatch.setattr(module.plugins, "get_plugin_config", lambda *_args: {"memory_memorize_enabled": True})
    agent = FakeAgent()
    agent.context = SimpleNamespace(log=SimpleNamespace(log=lambda **_kwargs: None))
    return agent


def test_fragment_memorization_reads_each_turn_once(monkeypatch):
    agent = make_agent(monkeypatch)

    agent.turn("first")
    agent.turn("second")

    assert agent.read == ["user: first\nassistant: answer to first", "user: second\nassistant: answer to second"]


def test_a_stopped_or_failed_turn_is_read_with_the_next_one(monkeypatch):
    agent = make_agent(monkeypatch)
    agent.turn("first")

    agent.turn("stopped", end=False)
    agent.fail = True
    agent.turn("failed")
    agent.fail = False
    agent.turn("fourth")

    assert agent.read[-1].splitlines()[::2] == ["user: stopped", "user: failed", "user: fourth"]


def test_reading_starts_at_this_turn_after_a_restart_or_a_rebuilt_history(monkeypatch):
    agent = make_agent(monkeypatch)
    agent.turn("first")
    agent.turn("second")

    agent.data.clear()  # a restart: the marker is not saved with the chat
    agent.turn("third")
    agent.data[module.DATA_NAME_SEQ] = 99  # left over from a history that compaction rebuilt
    agent.turn("fourth")

    assert agent.read[-2:] == ["user: third\nassistant: answer to third", "user: fourth\nassistant: answer to fourth"]


def test_what_the_memory_tool_returned_is_not_read_again(monkeypatch):
    agent = make_agent(monkeypatch)
    user = agent.history.add_message(False, "what is heron?")
    agent.history.add_message(False, {"tool_name": "memory", "tool_result": "id: a1\nContent: heron is the staging server"})
    agent.history.add_message(False, {"tool_name": "search_engine", "tool_result": "a heron is a wading bird"})
    last = agent.history.add_message(True, "the staging server")

    log = SimpleNamespace(update=lambda **_kwargs: None)
    asyncio.run(module.MemorizeMemories(agent=agent).memorize(LoopData(user_message=user), log))

    assert "what is heron?" in agent.read[-1] and "wading bird" in agent.read[-1] and "the staging server" in agent.read[-1]
    assert "a1" not in agent.read[-1] and "heron is the staging server" not in agent.read[-1]
    assert agent.data[module.DATA_NAME_SEQ] == last.sequence
