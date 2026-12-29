from types import SimpleNamespace

import pytest

import plugins._search_engine.helpers.search_handler as search_handler_module
from plugins._search_engine.helpers.search_handler import SEARCH_ENGINE_RESULTS, SearchEngine
from plugins._search_engine.hooks import QUERY_ERROR


class _FakeLog:
    def log(self, **kwargs) -> dict:
        return kwargs


class _FakeAgent:
    def __init__(self) -> None:
        self.context = SimpleNamespace(log=_FakeLog())
        self.interventions = 0

    async def handle_intervention(self, *args, **kwargs) -> None:
        self.interventions += 1


def _make_tool(args: dict | None = None) -> SearchEngine:
    return SearchEngine(
        agent=_FakeAgent(), name="search_engine", method="execute", args=args or {}, message="search", loop_data=None
    )


def test_format_result_joins_title_url_and_content() -> None:
    formatted = _make_tool().format_result(
        {"results": [{"title": "T", "url": "https://x", "content": "C"}]},
    )

    assert formatted == "T\nhttps://x\nC"


def test_format_result_caps_results_at_limit() -> None:
    items = [{"title": f"t{i}", "url": f"u{i}", "content": "c"} for i in range(30)]

    formatted = _make_tool().format_result({"results": items})

    assert formatted.count("\n\n") == SEARCH_ENGINE_RESULTS - 1
    assert "t29" not in formatted
    assert "t9" in formatted


def test_format_result_skips_non_dict_entries() -> None:
    items = ["garbage", {"title": "ok", "url": "u", "content": "c"}, None, 42]

    formatted = _make_tool().format_result({"results": items})

    assert formatted == "ok\nu\nc"


def test_format_result_handles_error_results() -> None:
    formatted = _make_tool().format_result(RuntimeError("boom"))

    assert formatted == "Search Engine search failed: boom"


def test_format_result_handles_missing_and_none_results() -> None:
    assert _make_tool().format_result({}) == ""
    assert _make_tool().format_result(None) == ""


def test_log_object_uses_search_type_and_headline():
    tool = _make_tool({"query": "agent zero docs"})

    entry = tool.get_log_object()

    assert entry["type"] == "search_engine"
    assert entry["heading"] == "icon://search Searching: agent zero docs"
    assert entry["kvps"]["query"] == "agent zero docs"


def test_get_heading_falls_back_without_query():
    assert _make_tool({}).get_heading() == "icon://search Searching"


@pytest.mark.anyio
async def test_execute_returns_formatted_results(monkeypatch):
    async def fake_cli(query: str, progress=None):
        return {"results": [{"title": "T", "url": "U", "content": "C"}]}

    monkeypatch.setattr(search_handler_module, "run_cli", fake_cli)
    tool = _make_tool()

    response = await tool.execute(query="test")

    assert response.break_loop is False
    assert response.message == "T\nU\nC"
    assert tool.agent.interventions == 1


@pytest.mark.anyio
async def test_execute_survives_search_failure(monkeypatch):
    async def failing_cli(query: str, progress=None):
        raise RuntimeError("searxng down")

    monkeypatch.setattr(search_handler_module, "run_cli", failing_cli)

    response = await _make_tool().execute(query="test")

    assert response.break_loop is False
    assert "search failed" in response.message.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize('fails', [False, True])
async def test_setup_notice_is_logged_and_cleared(monkeypatch, fails):
    from plugins._searxng.search import NOTICE

    async def fake_cli(query, progress):
        progress(NOTICE)
        if fails:
            raise RuntimeError('setup failed')
        progress('Searching the web')
        return {'results': []}

    updates = []
    tool = _make_tool({'query': 'test'})
    tool.log = SimpleNamespace(update=lambda **kwargs: updates.append(kwargs))
    monkeypatch.setattr(search_handler_module, 'run_cli', fake_cli)
    response = await tool.execute(query='test')
    assert updates[0] == {'kvps': {'query': 'test', 'Search status': NOTICE}}
    assert updates[-1] == {'kvps': {'query': 'test'}}
    assert response.break_loop is False
    assert NOTICE not in response.message


@pytest.mark.asyncio
@pytest.mark.parametrize('query', [None, '', '   ', 'x' * 8193])
async def test_run_search_rejects_invalid_queries_without_running_the_cli(monkeypatch, query):
    async def fail_cli(_query, _progress):
        raise AssertionError('cli must not run for invalid queries')

    monkeypatch.setattr(search_handler_module, 'run_cli', fail_cli)

    response = await _make_tool().execute(query=query)

    assert QUERY_ERROR in response.message


def test_empty_results_explain_blocked_engines():
    result = {'results': [], 'unresponsive_engines': [['google', 'CAPTCHA'], ['bing', 'HTTP 403']]}
    assert _make_tool().format_result(result) == (
        'No search results found. Unavailable engines: google: CAPTCHA; bing: HTTP 403')
    assert _make_tool().format_result({'results': []}) == 'No search results found.'


def test_parse_result_reads_last_json_line():
    payload = search_handler_module.parse_result(
        'noise\n{"query": "q", "results": [{"title": "T", "url": "U", "content": "C"}]}', '', 0
    )

    assert payload['results'][0]['title'] == 'T'


def test_parse_result_raises_on_error_payload():
    with pytest.raises(RuntimeError, match='No search provider configured'):
        search_handler_module.parse_result('{"error": "No search provider configured."}', '', 1)


def test_parse_result_raises_without_payload():
    with pytest.raises(RuntimeError, match='sandbox exploded'):
        search_handler_module.parse_result('', 'traceback\nsandbox exploded', 1)
    with pytest.raises(RuntimeError, match='without a result'):
        search_handler_module.parse_result('not json', '', 0)


@pytest.mark.asyncio
async def test_cancellation_clears_setup_notice(monkeypatch):
    import asyncio

    async def cancelled_cli(query, progress):
        progress('Preparing search engine')
        raise asyncio.CancelledError()

    updates = []
    tool = _make_tool({'query': 'test'})
    tool.log = SimpleNamespace(update=lambda **kwargs: updates.append(kwargs))
    monkeypatch.setattr(search_handler_module, 'run_cli', cancelled_cli)
    with pytest.raises(asyncio.CancelledError):
        await tool.execute(query='test')
    assert updates[-1] == {'kvps': {'query': 'test'}}
