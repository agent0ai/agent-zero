import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from agent import Agent, LoopData
from extensions.python.message_loop_result._05_leaked_tool_call import LeakedToolCall
from extensions.python.message_loop_result._05_truncated_response import TruncatedResponse
from extensions.python.message_loop_result._20_empty_response import EmptyResponse
from extensions.python.message_loop_result._30_repeat_response import RepeatResponse
from extensions.python._functions.agent.Agent.hist_add_warning.end import (
    _90_stop_unusable_response_loop as response_loop,
)
from helpers import extension, mcp_handler, subagents
from extensions.python.message_loop_result import _05_leaked_tool_call as recovery
from helpers.errors import HandledException
from helpers.files import read_prompt_file
from helpers.llm_result import LLMResult, ResponseItem
from helpers.log import Log
from tools.response import ResponseTool
from plugins._context_doctor.extensions.python.message_loop_result._10_context_doctor import (
    ContextDoctor,
)


class FakeAgent:
    def __init__(self, name_map=None):
        self.loop_data = LoopData(iteration=0)
        self.agent_name = "A0"
        self.name_map = (
            {"response": "response", "x": "x"} if name_map is None else name_map
        )
        self.history = []
        self.warnings = []
        self.logs = []
        self.remembered = []
        self.context = SimpleNamespace(log=SimpleNamespace(log=self.log))

    def log(self, **kwargs):
        self.logs.append(kwargs)
        return SimpleNamespace(id="log", update=lambda **kwargs: None)

    def get_data(self, key):
        assert key == "responses_tool_name_map"
        return self.name_map

    def read_prompt(self, name, **kwargs):
        return read_prompt_file(
            name, ["plugins/_context_doctor/prompts", "prompts"], **kwargs
        )

    def hist_add_ai_response(self, response, **kwargs):
        self.history.append(response)
        message = SimpleNamespace(id="assistant")
        self._remember_llm_result_state(kwargs["llm_result"], message)
        return message

    def _remember_llm_result_state(self, result, message):
        self.remembered.append((result, message))

    def hist_add_warning(self, message):
        self.warnings.append(message)
        data = {"kwargs": {"message": message}, "exception": None}
        response_loop.StopUnusableResponseLoop(self).execute(data)
        if data["exception"] is not None:
            raise data["exception"]
        return SimpleNamespace(id="warning")


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch):
    monkeypatch.setattr(
        recovery,
        "build_responses_function_tools",
        lambda agent: ([], {"response": "response", "x": "x"}),
    )
    monkeypatch.setattr(
        response_loop, "get_settings", lambda: {"max_consecutive_unusable_responses": 3}
    )
    monkeypatch.setattr(
        "plugins._context_doctor.extensions.python.message_loop_result._10_context_doctor.get_plugin_config",
        lambda *args, **kwargs: {"suppress_xml": True},
    )


def run_hooks(agent, result, doctor=True):
    data = {"llm_result": result}
    LeakedToolCall(agent).execute(data)
    TruncatedResponse(agent).execute(data)
    if doctor:
        ContextDoctor(agent).execute(data)
    EmptyResponse(agent).execute(data)
    RepeatResponse(agent).execute(data)
    return data


@pytest.mark.parametrize("doctor", [True, False])
@pytest.mark.parametrize("suppress_xml", [True, False])
@pytest.mark.parametrize("text", [
    '<function=response><parameter=text>first\n\nsecond',
    '<function_calls><invoke name="response"></invoke></function_calls>',
    '<｜DSML｜ calls><｜DSML｜ invoke name="missing"></｜DSML｜ invoke></｜DSML｜ calls>',
])
def test_context_doctor_owns_unrecovered_xml_history(monkeypatch, doctor, suppress_xml, text):
    monkeypatch.setattr(
        "plugins._context_doctor.extensions.python.message_loop_result._10_context_doctor.get_plugin_config",
        lambda *args, **kwargs: {"suppress_xml": suppress_xml, "split_thoughts": True},
    )
    agent = FakeAgent()
    result = LLMResult.from_chat(response=text)
    data = run_hooks(agent, result, doctor)
    if doctor:
        expected = {} if suppress_xml else {"thoughts": text.split("\n\n")}
        assert data["skip_default_processing"] is True
        assert [json.loads(item) for item in agent.history] == [expected]
        assert result.response == agent.history[0]
        assert agent.warnings == [agent.read_prompt("fw.msg_thoughts_fallback.md")]
        assert len(agent.remembered) == 1
    else:
        assert not data.get("skip_default_processing")
        assert result.response == text
        assert not agent.history and not agent.warnings


@pytest.mark.parametrize("suppress_xml", [True, False])
@pytest.mark.parametrize("split_thoughts", [True, False])
@pytest.mark.parametrize("update_log", [True, False])
def test_context_doctor_formats_fallback_history_and_log(
    monkeypatch, suppress_xml, split_thoughts, update_log
):
    monkeypatch.setattr(
        "plugins._context_doctor.extensions.python.message_loop_result._10_context_doctor.get_plugin_config",
        lambda *args, **kwargs: {
            "suppress_xml": suppress_xml, "split_thoughts": split_thoughts,
            "update_log": update_log,
        },
    )
    text = '<function=response><parameter=text>first\n\nsecond'
    agent = FakeAgent()
    log = Log()
    item = log.log(type="agent", content=text, kvps={"reasoning": "kept", "tool_name": "response"})
    agent.loop_data.params_temporary["log_item_generating"] = item
    result = LLMResult.from_chat(response=text)
    data = run_hooks(agent, result)
    ContextDoctor(agent).execute(data)

    expected = {} if suppress_xml else {"thoughts": text.split("\n\n") if split_thoughts else [text]}
    formatted = json.dumps(expected, separators=(",", ":"))
    assert item.kvps == {"reasoning": "kept", **expected}
    assert item.content == (formatted if update_log else text)
    assert data["skip_default_processing"] is True
    assert result.response == formatted
    assert agent.history == [formatted]
    assert agent.warnings == [agent.read_prompt("fw.msg_thoughts_fallback.md")]
    assert len(agent.remembered) == 1


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("text, expected_args", [
    ('{"tool_name":"response","tool_args":{"text":"cut off', {"text": "cut off"}),
    ('{"tool_name":"x","tool_args":{"nested":{"values":[1,2', {"nested": {"values": [1, 2]}}),
    ('```json\n{"tool_name":"response","tool_args":{"text":"done"}}\n```', {"text": "done"}),
    ('{"tool_name":"response","tool_args":{"text":"one"}} '
     '{"tool_name":"response","tool_args":{"text":"two"}}', {"text": "one"}),
])
def test_context_doctor_retains_existing_salvage_behavior(mode, text, expected_args):
    agent = FakeAgent()
    result = LLMResult(response=text, mode=mode)
    assert not run_hooks(agent, result).get("skip_default_processing")
    assert json.loads(result.response)["tool_args"] == expected_args
    assert not agent.history and not agent.warnings


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("split_thoughts", [True, False])
def test_normal_json_repair_still_belongs_to_context_doctor(monkeypatch, mode, split_thoughts):
    monkeypatch.setattr(
        "plugins._context_doctor.extensions.python.message_loop_result._10_context_doctor.get_plugin_config",
        lambda *args, **kwargs: {"split_thoughts": split_thoughts},
    )
    result = LLMResult(
        response='{"thoughts":["first\\n\\nsecond"],"tool_name":"response","tool_args":{"text":"ok",},}',
        mode=mode,
    )
    agent = FakeAgent()
    assert not run_hooks(agent, result).get("skip_default_processing")
    assert json.loads(result.response) == {
        "thoughts": ["first", "second"] if split_thoughts else ["first\n\nsecond"],
        "tool_name": "response", "tool_args": {"text": "ok"},
    }
    assert not agent.warnings


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("doctor", [True, False])
@pytest.mark.parametrize("update_log", [None, False, True])
@pytest.mark.parametrize("text", [
    '<tool_call>{"name":"response","arguments":{"text":"done"}}</tool_call>',
    '<｜DSML｜ calls><｜DSML｜ invoke name="response">'
    '<｜DSML｜ parameter name="tool_args" string="false">{"text":"done"}</｜DSML｜ parameter>'
    '</｜DSML｜ invoke></｜DSML｜ calls>',
    '  {"name": "response", "arguments": {"text": "done"}}\n',
])
@pytest.mark.asyncio
async def test_recovered_response_executes_through_normal_dispatch(
    monkeypatch, mode, doctor, update_log, text
):
    async def no_op(*args, **kwargs):
        pass

    monkeypatch.setattr(extension, "call_extensions_async", no_op)
    monkeypatch.setattr(
        "plugins._context_doctor.extensions.python.message_loop_result._10_context_doctor.get_plugin_config",
        lambda *args, **kwargs: {"update_log": update_log} if update_log is not None else {},
    )
    monkeypatch.setattr(
        mcp_handler.MCPConfig,
        "get_instance",
        lambda: SimpleNamespace(get_tool=lambda *args: None),
    )
    agent = object.__new__(Agent)
    agent.data = {
        "responses_tool_name_map": (
            {"response": "response"} if mode == "responses" else {}
        )
    }
    agent.loop_data = LoopData()
    agent.agent_name = "A0"
    log = Log()
    agent.context = SimpleNamespace(log=log)
    generating = log.log(
        type="agent", id="generation", content=text, kvps={"reasoning": "kept"},
    )
    agent.loop_data.params_temporary["log_item_generating"] = generating
    agent.get_tool = lambda **kwargs: ResponseTool(agent=agent, **kwargs)
    agent.handle_intervention = no_op
    result = LLMResult(
        response=text,
        mode=mode,
    )

    assert not run_hooks(agent, result, doctor).get("skip_default_processing")
    assert generating.content == (result.response if doctor and update_log else text)
    assert generating.kvps["reasoning"] == "kept"
    recovery_notices = [entry for entry in log.logs if entry.content == "Recovered a complete leaked tool call."]
    assert len(recovery_notices) == 1
    assert recovery_notices[0].type == "util"
    assert await Agent.process_llm_result_tools(agent, result) == "done"
    responses = [item for item in log.logs if item.type == "response"]
    assert len(responses) == 1
    assert responses[0].content == "done"
    assert responses[0].id == "generation"
    assert responses[0].kvps["finished"] is True
    assert agent.loop_data.current_tool is None


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("missing", ["thoughts_bracket", "final_brace", "both"])
def test_context_doctor_repairs_missing_a0_delimiters_without_retry(mode, missing):
    expected = {
        "thoughts": ["Respond now"], "headline": "Done",
        "tool_name": "response", "tool_args": {"text": "done"},
    }
    text = json.dumps(expected)
    if missing in {"thoughts_bracket", "both"}:
        text = text.replace('"Respond now"]', '"Respond now"')
    if missing in {"final_brace", "both"}:
        text = text[:-1]
    agent = FakeAgent()
    result = LLMResult(response=text, mode=mode)
    data = run_hooks(agent, result)
    assert not data.get("skip_default_processing")
    assert json.loads(result.response) == expected
    assert not agent.warnings and not agent.history


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("doctor", [False, True])
@pytest.mark.parametrize("update_log", [False, True])
@pytest.mark.parametrize("fixture, tool_name, headline", [
    ("dsml_parallel_headline.txt", "parallel", "Reading the project file and searching for a relevant implementation"),
    ("dsml_text_editor_tool_name.txt", "text_editor", None),
])
@pytest.mark.asyncio
async def test_reported_dsml_calls_preserve_log_and_arguments(monkeypatch, mode, doctor, update_log, fixture, tool_name, headline):
    text = Path(__file__).with_name("fixtures").joinpath(fixture).read_text()
    args = json.loads(text.split('string="false">', 1)[1].split('</｜DSML｜ parameter>', 1)[0])
    expected = {"tool_name": tool_name, "tool_args": args}
    if headline is not None:
        expected["headline"] = headline
    monkeypatch.setattr(recovery, "build_responses_function_tools", lambda agent: ([], {tool_name: tool_name}))
    monkeypatch.setattr(
        "plugins._context_doctor.extensions.python.message_loop_result._10_context_doctor.get_plugin_config",
        lambda *args, **kwargs: {"update_log": update_log},
    )
    monkeypatch.setattr(extension, "call_extensions_async", AsyncMock())
    monkeypatch.setattr(
        mcp_handler.MCPConfig, "get_instance",
        lambda: SimpleNamespace(get_tool=lambda *args: None),
    )
    agent = object.__new__(Agent)
    agent.agent_name = "A0"
    agent.data = {"responses_tool_name_map": {tool_name: tool_name}}
    agent.loop_data = LoopData()
    agent.context = SimpleNamespace(log=Log())
    generating = agent.context.log.log(type="agent", content=text)
    agent.loop_data.params_temporary["log_item_generating"] = generating
    tool = SimpleNamespace(
        before_execution=AsyncMock(), after_execution=AsyncMock(),
        execute=AsyncMock(return_value=SimpleNamespace(break_loop=False)),
    )
    agent.get_tool = Mock(return_value=tool)
    agent.handle_intervention = AsyncMock()
    result = LLMResult(response=text, mode=mode)

    assert not run_hooks(agent, result, doctor).get("skip_default_processing")
    assert json.loads(result.response) == expected
    assert generating.content == (result.response if doctor and update_log else text)
    if doctor:
        heading = headline or f"Using {tool_name}"
        assert generating.heading == f"A0: {heading}"
        assert generating.kvps.get("headline") == headline
    await Agent.process_llm_result_tools(agent, result)
    agent.get_tool.assert_called_once()
    assert agent.get_tool.call_args.kwargs["name"] == tool_name
    tool.execute.assert_awaited_once_with(**args)


@pytest.mark.parametrize("mode, first_text, doctor, turns, warning_count", [
    ("chat_completions", '{"name":"response","arguments":{"text":"unfinished', True, 2, 0),
    ("chat_completions", '{"name":"response","arguments":{"text":"unfinished', False, 2, 1),
    *[
        (mode, text, doctor, 2, 0)
        for mode in ("chat_completions", "responses")
        for doctor in (False, True)
        for text in ("", "READY", '{"thoughts":["Continue checking"]}')
    ],
    *[
        (mode, text, True, 1, 0)
        for mode in ("chat_completions", "responses")
        for text in (
            '{"thoughts":["Respond now","tool_name":"response","tool_args":{"text":"done"}}',
            '{"thoughts":["Respond now"],"tool_name":"response","tool_args":{"text":"done"}',
            '{"thoughts":["Respond now","tool_name":"response","tool_args":{"text":"done"}',
        )
    ],
])
@pytest.mark.asyncio
async def test_message_loop_repairs_then_displays_response(
    monkeypatch, mode, first_text, doctor, turns, warning_count
):
    from helpers import history
    from extensions.python.response_stream._20_live_response import LiveResponse
    from extensions.python._functions.agent.Agent.hist_add_ai_response.end._10_log_plain_responses import (
        LogPlainResponses,
    )

    agent = object.__new__(Agent)
    agent.agent_name = "A0"
    agent.data = {"responses_tool_name_map": {"response": "response"}}
    agent.last_user_message = None
    agent.history = history.History(agent)
    agent.hist_add_message = agent.history.add_message
    agent.history.add_message(False, "Original question")
    agent.parse_prompt = lambda name, **kwargs: kwargs["message"]
    agent.read_prompt = lambda name, **kwargs: read_prompt_file(
        name, (["plugins/_context_doctor/prompts"] if doctor else []) + ["prompts"],
        **kwargs
    )
    log = Log()
    agent.context = SimpleNamespace(log=log, streaming_agent=None, task=None)
    agent.get_tool = lambda **kwargs: ResponseTool(agent=agent, **kwargs)
    calls = []
    prompts = []
    metadata = []
    complete = '<tool_call>{"name":"response","arguments":{"text":"done"}}</tool_call>'

    async def no_op(*args, **kwargs):
        return []

    async def fail(location, exception):
        raise exception

    async def prepare_prompt(**kwargs):
        return agent.history.current.output()

    async def call_model(*, messages, response_callback, reasoning_callback, **kwargs):
        assert len(calls) < turns, "The repaired response should finish without an extra model call"
        if calls and mode == "responses":
            assert agent.get_data(Agent.DATA_NAME_RESPONSES_STATE)["response_id"] == "turn-1"
        prompts.append(deepcopy(messages))
        text = (first_text, complete)[len(calls)]
        calls.append(text)
        middle = len(text) // 2
        assert await response_callback(text[:middle], text[:middle]) is None
        assert await response_callback(text[middle:], text) is None
        reasoning = "thinking" if not text else ""
        if reasoning:
            await reasoning_callback(reasoning, reasoning)
        result = LLMResult(
            response=text, reasoning=reasoning, mode=mode, response_id=f"turn-{len(calls)}",
            provider_model_key="test/model",
            output_items=[ResponseItem.from_any({
                "type": "reasoning", "id": "reasoning-1", "encrypted_content": "opaque",
                "summary": [{"type": "summary_text", "text": reasoning}],
            })] if reasoning else [],
        )
        metadata.append(deepcopy(result.metadata()))
        return result

    async def call_extensions(point, target=None, **kwargs):
        if point == "before_main_llm_call":
            agent.loop_data.params_temporary["log_item_generating"] = log.log(
                type="agent", id=f"turn-{len(calls) + 1}"
            )
        elif point == "response_stream":
            await LiveResponse(agent).execute(**kwargs)
        elif point == "message_loop_result":
            data = kwargs["result_data"]
            data.update(run_hooks(agent, data["llm_result"], doctor))

    def call_sync(point, target=None, **kwargs):
        if point == "_functions/agent/Agent/hist_add_ai_response/end":
            LogPlainResponses(agent).execute(**kwargs)
        elif point == "_functions/agent/Agent/hist_add_warning/end":
            response_loop.StopUnusableResponseLoop(agent).execute(**kwargs)

    monkeypatch.setattr(extension, "call_extensions_async", call_extensions)
    monkeypatch.setattr(extension, "call_extensions_sync", call_sync)
    monkeypatch.setattr(
        mcp_handler.MCPConfig, "get_instance",
        lambda: SimpleNamespace(get_tool=lambda *args: None),
    )
    agent.prepare_prompt = prepare_prompt
    agent.handle_intervention = no_op
    agent.handle_exception = fail
    agent.call_chat_model_turn = call_model

    assert await Agent.monologue.__wrapped__(agent) == "done"
    assert calls == [first_text, complete][:turns]
    responses = [item for item in log.logs if item.type == "response"]
    assert len(responses) == 1
    assert responses[0].id == f"turn-{turns}"
    assert responses[0].content == "done"
    assert responses[0].kvps["finished"] is True
    assert len([item for item in log.logs if item.type == "warning"]) == warning_count
    ai_messages = [message for message in agent.history.all_messages() if message.ai]
    assert len(ai_messages) == turns
    assert ai_messages[0].metadata == metadata[0]
    if turns == 2:
        assert prompts[0] and prompts[1][:len(prompts[0])] == prompts[0]
        if doctor or not first_text:
            expected = (
                json.loads(first_text) if first_text.startswith('{"thoughts"')
                else {"thoughts": [first_text or "thinking"]}
            )
            assert json.loads(ai_messages[0].content) == expected
            assert log.logs[0].kvps["thoughts"] == expected["thoughts"]
        else:
            assert ai_messages[0].content == first_text
    else:
        assert not agent.loop_data.params_persistent.get(response_loop.STATE_KEY)
        assert not [item for item in log.logs if item.type == "warning"]
    assert json.loads(ai_messages[-1].content)["tool_args"] == {"text": "done"}
    if mode == "responses":
        assert agent.get_data(Agent.DATA_NAME_RESPONSES_STATE)["response_id"] == f"turn-{turns}"


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("text", [
    "<function=response><parameter=text>cut off",
    '{"tool_name":"response","tool_args":{"text":"cut off',
    '<tool_call>{"name":"unoffered","arguments":{}}</tool_call>',
    "<function=response><parameter=text>one</parameter></function>"
    "<function=response><parameter=text>two</parameter></function>",
    '{"tool_name":"response","tool_args":{"text":"one"}} '
    '{"tool_name":"response","tool_args":{"text":"two"}}',
    '<｜DSML｜ calls><｜DSML｜ invoke name="response">'
    '<｜DSML｜ parameter name="tool_args" string="false">{"text":"done"}</｜DSML｜ parameter>'
    '<｜DSML｜ parameter name="tool_name" string="true">x</｜DSML｜ parameter>'
    '</｜DSML｜ invoke></｜DSML｜ calls>',
])
def test_failed_conversion_leaves_output_for_normal_processing(mode, text):
    agent = FakeAgent()
    result = LLMResult(response=text, mode=mode)
    data = {"llm_result": result}
    LeakedToolCall(agent).execute(data)
    assert not data.get("skip_default_processing")
    assert result.response == text
    assert not agent.history and not agent.warnings and not agent.logs
    assert not agent.loop_data.params_temporary


def test_context_doctor_fallback_retains_existing_retry_limit():
    agent = FakeAgent()
    for iteration in range(3):
        agent.loop_data.iteration = iteration
        result = LLMResult.from_chat(response="<function=response><parameter=text>cut off")
        if iteration == 2:
            with pytest.raises(HandledException):
                run_hooks(agent, result)
        else:
            assert run_hooks(agent, result)["skip_default_processing"] is True
        assert agent.history == ["{}"] * (iteration + 1)
        assert agent.warnings == [agent.read_prompt("fw.msg_thoughts_fallback.md")] * (iteration + 1)
    assert agent.loop_data.params_persistent[response_loop.STATE_KEY]["count"] == 3


def test_mixed_no_action_turns_share_limit_and_only_show_final_stop():
    agent = FakeAgent()
    results = [
        LLMResult.from_chat(response="Still checking"),
        LLMResult.from_chat(response="", reasoning="Need another check"),
        LLMResult.from_chat(response='{"thoughts":["Continue checking"]}'),
    ]
    notices = [
        agent.read_prompt("fw.msg_thoughts_fallback_response.md"),
        agent.read_prompt("fw.msg_reasoning_only_response.md"),
    ]
    for iteration, result in enumerate(results):
        agent.loop_data.iteration = iteration
        if iteration == 2:
            with pytest.raises(HandledException):
                run_hooks(agent, result)
        else:
            assert run_hooks(agent, result)["skip_default_processing"] is True

    assert len(agent.history) == 3
    assert agent.loop_data.params_persistent[response_loop.STATE_KEY]["count"] == 3
    assert agent.logs == [
        {"type": "util", "content": notices[0], "id": "warning"},
        {"type": "util", "content": notices[1], "id": "warning"},
        {
            "type": "warning",
            "content": agent.read_prompt("fw.msg_unusable_response_limit.md", limit=3),
        },
    ]


def test_diagnostics_do_not_include_argument_contents():
    agent = FakeAgent()
    result = LLMResult(
        response='<tool_call>{"name":"x","arguments":{"secret":"fixture-secret"}}</tool_call>'
    )
    run_hooks(agent, result)
    assert not agent.loop_data.params_temporary
    assert "fixture-secret" not in str(agent.logs)


@pytest.mark.parametrize(
    "item",
    [
        {
            "type": "function_call",
            "name": "x",
            "arguments": "{}",
            "call_id": "test-call",
        },
        {"type": "web_search_call", "id": "test-search"},
    ],
)
def test_native_transport_calls_are_not_recovered_twice(item):
    agent = FakeAgent()
    result = LLMResult(
        response="<function=x>", output_items=[ResponseItem.from_any(item)]
    )
    data = {"llm_result": result}
    LeakedToolCall(agent).execute(data)
    assert not data.get("skip_default_processing")
    assert not agent.history and not agent.warnings
    assert result.response == "<function=x>"


def test_discovered_recovery_hook_runs_before_context_doctor(monkeypatch):
    monkeypatch.setattr(extension.cache, "get", lambda *args, **kwargs: None)
    monkeypatch.setattr(extension.cache, "add", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        subagents,
        "get_paths",
        lambda *args: [
            "plugins/_context_doctor/extensions/python/message_loop_result",
            "extensions/python/message_loop_result",
        ],
    )
    names = [
        cls.__name__ for cls in extension._get_extension_classes("message_loop_result")
    ]
    assert (
        names.index("LeakedToolCall")
        < names.index("ContextDoctor")
        < names.index("EmptyResponse")
    )


@pytest.mark.parametrize(
    "text",
    [
        "Plain answer.",
        '{"tool_name":"response","tool_args":{"text":"done"}}',
        "<function=response><parameter=text>cut off",
        "Example: `<function=response></function>`",
        "<function=response></function><function=response></function>",
    ],
)
def test_chat_only_resolves_surface_for_a_complete_candidate(monkeypatch, text):
    def unexpected_build(agent):
        pytest.fail(
            "Ordinary, quoted, truncated or ambiguous text must not build schemas"
        )

    monkeypatch.setattr(recovery, "build_responses_function_tools", unexpected_build)
    agent = FakeAgent(name_map={})
    LeakedToolCall(agent).execute({"llm_result": LLMResult.from_chat(response=text)})


@pytest.mark.parametrize("surface", [{}, None, {"native_response": "response"}])
def test_chat_uses_current_surface_instead_of_a_stale_native_map(monkeypatch, surface):
    calls = []
    monkeypatch.setattr(
        recovery,
        "build_responses_function_tools",
        lambda agent: calls.append(agent) or ([], surface),
    )
    agent = FakeAgent(name_map={"native_response": "unoffered"})
    result = LLMResult.from_chat(
        response='{"name":"native_response","arguments":{"text":"done"}}'
    )
    data = run_hooks(agent, result, doctor=False)
    assert calls == [agent]
    if surface:
        assert not data.get("skip_default_processing")
        assert result.response == '{"tool_name":"response","tool_args":{"text":"done"}}'
    else:
        assert not data.get("skip_default_processing")
        assert result.response == '{"name":"native_response","arguments":{"text":"done"}}'
        assert not agent.history and not agent.warnings


def test_surface_discovery_failure_falls_through_without_disclosing_exception(monkeypatch):
    def failed_build(agent):
        raise RuntimeError("fixture-sensitive-provider-details")

    monkeypatch.setattr(recovery, "build_responses_function_tools", failed_build)
    agent = FakeAgent(name_map={})
    result = LLMResult.from_chat(
        response='{"name":"response","arguments":{"text":"done"}}'
    )
    data = run_hooks(agent, result, doctor=False)
    assert not data.get("skip_default_processing")
    assert result.response == '{"name":"response","arguments":{"text":"done"}}'
    assert not agent.history and not agent.warnings and not agent.logs


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("text", [
    "<function=x></function>",
    '<｜DSML｜ calls><｜DSML｜ invoke name="x"></｜DSML｜ invoke></｜DSML｜ calls>',
    '<｜DSML｜ calls><｜DSML｜ invoke name="x">'
    '<｜DSML｜ parameter name="tool_args" string="false">{}</｜DSML｜ parameter>'
    '<｜DSML｜ parameter name="tool_name" string="true">x</｜DSML｜ parameter>'
    '</｜DSML｜ invoke></｜DSML｜ calls>',
])
@pytest.mark.asyncio
async def test_recovered_call_still_obeys_execution_time_tool_policy(monkeypatch, mode, text):
    from helpers import tool_policy
    from helpers.errors import RepairableException
    from plugins._tool_access.extensions.python.tool_execute_before._10_enforce_tool_policy import (
        EnforceToolPolicy,
    )

    async def run_policy(point, agent, **kwargs):
        if point == "tool_execute_before":
            await EnforceToolPolicy(agent).execute(**kwargs)

    async def no_op(*args, **kwargs):
        pass

    class BlockedTool:
        before_execution = no_op

        async def execute(self, **kwargs):
            pytest.fail("A recovered call bypassed the execution policy")

    monkeypatch.setattr(extension, "call_extensions_async", run_policy)
    monkeypatch.setattr(tool_policy.subagents, "get_paths", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        tool_policy,
        "get_policy",
        lambda agent: {
            "mode": "custom",
            "default": "block",
            "mcp_default": "block",
            "allowed": [],
            "blocked": [],
        },
    )
    monkeypatch.setattr(
        mcp_handler.MCPConfig,
        "get_instance",
        lambda: SimpleNamespace(get_tool=lambda *args: None),
    )
    agent = object.__new__(Agent)
    agent.data = {"responses_tool_name_map": {"x": "x"}}
    agent.config = SimpleNamespace(profile="restricted")
    agent.context = SimpleNamespace(get_data=lambda key: None, log=SimpleNamespace(log=lambda **kwargs: None))
    agent.loop_data = LoopData()
    agent.get_tool = lambda **kwargs: BlockedTool()
    agent.handle_intervention = no_op
    result = LLMResult(response=text, mode=mode)
    data = {"llm_result": result}
    LeakedToolCall(agent).execute(data)
    assert json.loads(result.response) == {"tool_name": "x", "tool_args": {}}
    with pytest.raises(RepairableException, match='Tool "x" is blocked'):
        await Agent.process_llm_result_tools(agent, result)
    assert agent.loop_data.current_tool is None


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
def test_recovery_maps_aliases_before_and_after_action_normalization(monkeypatch, mode):
    names = {"native_x": "server.x"}
    monkeypatch.setattr(recovery, "build_responses_function_tools", lambda agent: ([], names))
    agent = FakeAgent(name_map=names)
    result = LLMResult(response='{"name":"native_x:read","arguments":{"path":"notes"}}', mode=mode)
    assert not run_hooks(agent, result).get("skip_default_processing")
    assert json.loads(result.response) == {
        "tool_name": "server.x", "tool_args": {"path": "notes", "action": "read"}
    }


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
@pytest.mark.parametrize("doctor", [True, False])
def test_provider_truncation_retains_existing_warning_owner(mode, doctor):
    agent = FakeAgent()
    result = LLMResult(
        response='<function=response><parameter=text>cut off', mode=mode,
        finish_reason="length",
    )
    data = run_hooks(agent, result, doctor)
    assert data["skip_default_processing"] is True
    assert agent.warnings == [agent.read_prompt("fw.msg_output_limit.md")]
    assert agent.loop_data.params_persistent[response_loop.STATE_KEY]["count"] == 1


def test_complete_recovered_call_survives_provider_output_limit():
    agent = FakeAgent()
    result = LLMResult(
        response='<tool_call>{"name":"response","arguments":{"text":"done"}}</tool_call>',
        finish_reason="length",
    )
    assert not run_hooks(agent, result).get("skip_default_processing")
    assert json.loads(result.response)["tool_args"] == {"text": "done"}
    assert agent.warnings == []


@pytest.mark.parametrize("name_map", [None, {}, [], {"x": None}, {1: "x"}])
def test_missing_or_invalid_offered_map_leaves_output_unchanged(name_map):
    agent = FakeAgent()
    agent.name_map = name_map
    text = '{"name":"x","arguments":{}}'
    result = LLMResult(response=text)
    data = run_hooks(agent, result, doctor=False)
    assert not data.get("skip_default_processing")
    assert result.response == text
    assert not agent.history and not agent.warnings


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
def test_existing_tool_is_not_converted_unless_offered(monkeypatch, mode):
    names = {"x": "x"}
    monkeypatch.setattr(recovery, "build_responses_function_tools", lambda agent: ([], names))
    agent = FakeAgent(name_map=names)
    text = '{"name":"response","arguments":{"text":"done"}}'
    result = LLMResult(response=text, mode=mode)
    data = run_hooks(agent, result, doctor=False)
    assert not data.get("skip_default_processing")
    assert result.response == text
    assert not agent.history and not agent.warnings
