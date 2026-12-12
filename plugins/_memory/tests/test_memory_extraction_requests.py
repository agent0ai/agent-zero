"""Contract tests for memory extraction request assembly.

Cover the native-history behavior from the memory-extraction spec:
latest assistant turn present, system prompt only for the same model,
no protocol/extras for a different model, instruction as final message.
"""

import asyncio
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

import plugins._memory.extensions.python.monologue_end._50_memorize_fragments as fragments_ext
import plugins._memory.extensions.python.monologue_end._51_memorize_solutions as solutions_ext
from agent import LoopData
from helpers import plugins as plugins_helper


class _FakeLogItem:
    def __init__(self):
        self.updates = []

    def update(self, **kwargs):
        self.updates.append(kwargs)

    def stream(self, **kwargs):
        pass


class _FakeContext:
    def __init__(self):
        self.log = SimpleNamespace(log=lambda **kwargs: _FakeLogItem())


class _FakeHistory:
    def __init__(self):
        self._messages = [
            HumanMessage(content="first user turn"),
            AIMessage(content="first assistant turn"),
            HumanMessage(content="latest user turn"),
            AIMessage(content="latest assistant turn"),
        ]

    def output_langchain(self):
        return list(self._messages)


class _FakeModel:
    def __init__(self, model_name):
        self.model_name = model_name


class _FakeAgent:
    def __init__(self, chat_model_name="openai/gpt-test", utility_model_name="openai/gpt-test"):
        self.history = _FakeHistory()
        self.context = _FakeContext()
        self.config = SimpleNamespace(profile="")
        self._chat_model = _FakeModel(chat_model_name)
        self._utility_model = _FakeModel(utility_model_name)
        self.utility_call_kwargs = None

    def get_chat_model(self):
        return self._chat_model

    def get_utility_model(self):
        return self._utility_model

    def read_prompt(self, name):
        return f"INSTRUCTION FROM {name}"

    async def call_utility_model(self, **kwargs):
        self.utility_call_kwargs = kwargs
        return "[]"


class _FakeMemory:
    @staticmethod
    async def get(_agent):
        return SimpleNamespace(
            insert_text=lambda **kwargs: asyncio.sleep(0),
            delete_documents_by_query=lambda **kwargs: asyncio.sleep(0, result=[]),
        )


def _patch_plugin_config(monkeypatch):
    config = {
        "memory_memorize_enabled": True,
        "memory_memorize_consolidation": False,
        "memory_memorize_replace_threshold": 0,
    }
    monkeypatch.setattr(plugins_helper, "get_plugin_config", lambda _name, _agent: config)


def _run_memorize(extension_cls, agent, monkeypatch, module):
    _patch_plugin_config(monkeypatch)
    monkeypatch.setattr(module.Memory, "get", _FakeMemory.get)
    extension = extension_cls(agent)
    loop_data = LoopData()
    loop_data.system = ["system part one", "system part two"]
    asyncio.run(extension.memorize(loop_data, _FakeLogItem()))
    return agent.utility_call_kwargs


def test_fragments_request_is_native_list_with_instruction_last(monkeypatch):
    agent = _FakeAgent()
    kwargs = _run_memorize(fragments_ext.MemorizeMemories, agent, monkeypatch, fragments_ext)

    assert kwargs is not None
    messages = kwargs["messages"]
    assert kwargs.get("background") is True
    assert "system" not in kwargs
    assert "message" not in kwargs

    # latest assistant turn from the current monologue is present as a native message
    assert any(isinstance(m, AIMessage) and m.content == "latest assistant turn" for m in messages)

    # instruction is the final message
    assert isinstance(messages[-1], HumanMessage)
    assert messages[-1].content == "INSTRUCTION FROM memory.memories_sum.sys.md"


def test_fragments_same_model_includes_main_system_prompt(monkeypatch):
    agent = _FakeAgent(chat_model_name="openai/gpt-test", utility_model_name="openai/gpt-test")
    kwargs = _run_memorize(fragments_ext.MemorizeMemories, agent, monkeypatch, fragments_ext)

    messages = kwargs["messages"]
    assert isinstance(messages[0], SystemMessage)
    assert messages[0].content == "system part one\n\nsystem part two"


def test_fragments_different_model_omits_system_prompt_and_protocol_extras(monkeypatch):
    agent = _FakeAgent(chat_model_name="openai/gpt-test", utility_model_name="other/util-model")
    kwargs = _run_memorize(fragments_ext.MemorizeMemories, agent, monkeypatch, fragments_ext)

    messages = kwargs["messages"]
    assert not any(isinstance(m, SystemMessage) for m in messages)
    # history + instruction only
    assert len(messages) == 5
    assert isinstance(messages[-1], HumanMessage)
    joined = "\n".join(str(m.content) for m in messages)
    assert "[PROTOCOL]" not in joined
    assert "[EXTRAS]" not in joined


def test_solutions_request_is_native_list_with_instruction_last(monkeypatch):
    agent = _FakeAgent()
    kwargs = _run_memorize(solutions_ext.MemorizeSolutions, agent, monkeypatch, solutions_ext)

    assert kwargs is not None
    messages = kwargs["messages"]
    assert kwargs.get("background") is True
    assert any(isinstance(m, AIMessage) and m.content == "latest assistant turn" for m in messages)
    assert isinstance(messages[-1], HumanMessage)
    assert messages[-1].content == "INSTRUCTION FROM memory.solutions_sum.sys.md"


def test_solutions_different_model_omits_system_prompt(monkeypatch):
    agent = _FakeAgent(chat_model_name="openai/gpt-test", utility_model_name="other/util-model")
    kwargs = _run_memorize(solutions_ext.MemorizeSolutions, agent, monkeypatch, solutions_ext)

    messages = kwargs["messages"]
    assert not any(isinstance(m, SystemMessage) for m in messages)
    assert isinstance(messages[-1], HumanMessage)


def test_no_fixed_length_clamp_remains():
    import inspect

    for module in (fragments_ext, solutions_ext):
        source = inspect.getsource(module)
        assert "MAX_MSGS_CHARS" not in source
        assert "concat_messages" not in source
