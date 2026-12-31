from __future__ import annotations

import io
import json
import runpy
import sys
from types import ModuleType, SimpleNamespace

import pytest
from pathlib import Path

from plugins._searxng.hooks import save_plugin_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def guest_handler(monkeypatch):
    response = SimpleNamespace(status_code=200, get_json=lambda: {'results': []})
    calls = []
    class Client:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def post(self, path, data):
            calls.append((path, data))
            return response
    searx = ModuleType('searx')
    searx.settings = {'outgoing': {'proxies': None}}
    monkeypatch.setitem(sys.modules, 'searx', searx)
    monkeypatch.setitem(sys.modules, 'searx.webapp', SimpleNamespace(app=SimpleNamespace(test_client=Client)))
    monkeypatch.setenv('SEARXNG_SETTINGS_PATH', '')
    monkeypatch.setenv('SEARXNG_SECRET', '')
    module = runpy.run_path(str(PROJECT_ROOT / 'plugins/_searxng/sandbox/search.py'))
    return module['handle'], response, calls


def test_guest_calls_real_search_endpoint(guest_handler):
    handle, response, calls = guest_handler
    assert handle({'query': 'a query'}) == {'query': 'a query', 'results': [], 'unresponsive_engines': []}
    assert calls == [('/search', {'q': 'a query', 'format': 'json'})]
    assert sys.modules['searx'].settings['outgoing']['proxies'] is None


def test_guest_passes_supported_filters_to_search_endpoint(guest_handler):
    handle, _, calls = guest_handler
    filters = {'categories': 'images', 'time_range': 'week', 'safesearch': '2'}
    handle({'query': 'a query', 'options': {**filters, 'format': 'html', 'engines': 'other'}})
    assert calls == [('/search', {'q': 'a query', 'format': 'json', **filters})]


def test_guest_configures_proxy_before_loading_webapp(guest_handler, monkeypatch):
    handle, _, calls = guest_handler
    proxy = 'socks5h://proxy.example:1080'
    app = sys.modules['searx.webapp'].app
    webapp = ModuleType('searx.webapp')

    def get_webapp_attribute(name):
        if name != 'app':
            raise AttributeError(name)
        assert sys.modules['searx'].settings['outgoing']['proxies'] == {'all://': [proxy]}
        return app

    webapp.__getattr__ = get_webapp_attribute
    monkeypatch.setitem(sys.modules, 'searx.webapp', webapp)
    handle({'query': 'a query', 'options': {'proxy_url': proxy, 'categories': 'news'}})
    assert calls == [('/search', {'q': 'a query', 'format': 'json', 'categories': 'news'})]


def test_guest_reads_proxy_auth_from_stdin_and_scopes_it_to_the_saved_proxy(guest_handler, monkeypatch):
    _, _, calls = guest_handler
    proxy = 'socks5h://proxy.example:1080'
    proxy_auth = ('proxy-user', 'pass@word')
    network = ModuleType('searx.network')
    network.client = SimpleNamespace(_proxy_kwargs=lambda proxies, _: {'proxy': proxies['all://']} if proxies else {})
    monkeypatch.setitem(sys.modules, 'searx.network', network)
    monkeypatch.setattr(sys, 'argv', ['search.py', 'a query', json.dumps({'proxy_url': proxy}), '--proxy-auth-stdin'])
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(proxy_auth)))
    runpy.run_path(str(PROJECT_ROOT / 'plugins/_searxng/sandbox/search.py'), run_name='__main__')

    assert network.client._proxy_kwargs({'all://': proxy}, True) == {'proxy': proxy, 'proxy_auth': proxy_auth}
    other_proxy = 'http://other.example:3128'
    assert network.client._proxy_kwargs({'all://': other_proxy}, True) == {'proxy': other_proxy}
    assert network.client._proxy_kwargs({}, True) == {}
    assert calls == [('/search', {'q': 'a query', 'format': 'json'})]


def test_searxng_saves_only_validated_nondefault_filters():
    assert save_plugin_config({'categories': 'general', 'time_range': '', 'safesearch': '0'}) == {}
    assert save_plugin_config({'categories': 'news', 'time_range': '', 'safesearch': '1'}) == {
        'categories': 'news', 'safesearch': '1',
    }
    with pytest.raises(ValueError, match='Invalid SearXNG safesearch'):
        save_plugin_config({'categories': 'news', 'safesearch': '3'})


def test_searxng_normalizes_proxy_url_and_saves_blank_as_direct():
    assert save_plugin_config({'proxy_url': '   '}) == {}
    assert save_plugin_config({'proxy_url': ' https://[::1]:3128/ '}) == {'proxy_url': 'https://[::1]:3128'}


def test_searxng_saves_proxy_auth_separately_and_clears_it_with_the_url():
    config = {'proxy_url': 'http://proxy.example:3128', 'proxy_username': 'proxy-user', 'proxy_password': 'pass@word'}
    assert save_plugin_config(config) == config
    assert save_plugin_config({**config, 'proxy_url': ''}) == {}
    with pytest.raises(ValueError, match='proxy username'):
        save_plugin_config({**config, 'proxy_username': ''})
    with pytest.raises(ValueError, match='username only'):
        save_plugin_config({**config, 'proxy_url': 'socks4://proxy.example:1080'})


@pytest.mark.parametrize('url', [
    'proxy.example:3128', 'ftp://proxy.example', 'http://', 'http://proxy.example:65536',
    'http://proxy.example:3128/path', 'http://proxy.example:3128?query=1',
    'http://proxy.\nexample:3128', 'http://user:test-token@proxy.example:3128', None,
])
def test_searxng_rejects_invalid_proxy_urls_without_echoing_them(url):
    with pytest.raises(ValueError, match='outbound proxy URL') as exc:
        save_plugin_config({'proxy_url': url})
    assert 'test-token' not in str(exc.value)


def test_guest_caps_and_projects_search_results(guest_handler):
    handle, response, _ = guest_handler
    response.get_json = lambda: {
        'results': [{'title': str(i), 'url': 'https://example.com', 'content': 'snippet', 'unused': True}
                    for i in range(15)],
        'unresponsive_engines': [['duckduckgo', 'CAPTCHA']],
    }
    result = handle({'query': 'test'})
    assert len(result['results']) == 10
    assert result['results'][0] == {'title': '0', 'url': 'https://example.com', 'content': 'snippet'}
    assert result['unresponsive_engines'] == [['duckduckgo', 'CAPTCHA']]


def test_guest_rejects_http_and_malformed_responses(guest_handler):
    handle, response, _ = guest_handler
    response.status_code = 503
    with pytest.raises(RuntimeError, match='HTTP 503'):
        handle({'query': 'test'})
    response.status_code = 200
    response.get_json = lambda: {'error': 'unexpected'}
    with pytest.raises(RuntimeError, match='invalid search response'):
        handle({'query': 'test'})


@pytest.mark.parametrize('query', ['', ' ', None, 123, 'x' * 8193])
def test_guest_rejects_invalid_queries(guest_handler, query):
    handle, _, calls = guest_handler
    with pytest.raises(ValueError, match='Search query'):
        handle({'query': query})
    assert calls == []


def test_searxng_assets_are_plugin_owned() -> None:
    expected = [
        "plugins/_searxng/plugin.yaml",
        "plugins/_searxng/hooks.py",
        "plugins/_searxng/sandbox/install.sh",
        "plugins/_searxng/sandbox/requirements.txt",
        "plugins/_searxng/sandbox/settings.yml",
        "plugins/_searxng/sandbox/search.py",
        "plugins/_searxng/README.md",
        "plugins/_searxng/search.py",
        "plugins/_search_engine/skills/web-search/SKILL.md",
        "plugins/_search_engine/helpers/search_handler.py",
        "plugins/_search_engine/extensions/python/skill_tools/_10_search_engine.py",
    ]
    removed_core = [
        "plugins/_searxng/tools/search_engine.py",
        "plugins/_searxng/prompts/agent.system.tool.search_engine.md",
        "plugins/_search_engine/tools/search_engine.py",
        "plugins/_search_engine/prompts/agent.system.tool.search_engine.md",
        "helpers/searxng.py",
        "helpers/searxng.py.dox.md",
        "tools/search_engine.py",
        "tools/search_engine.py.dox.md",
        "tools/knowledge_tool._py",
        "prompts/agent.system.tool.search_engine.md",
    ]

    for relative_path in expected:
        assert (PROJECT_ROOT / relative_path).is_file(), relative_path
    for relative_path in removed_core:
        assert not (PROJECT_ROOT / relative_path).exists(), relative_path


def test_outer_docker_images_have_no_searxng_runtime() -> None:
    removed_paths = [
        "docker/base/fs/ins/install_searxng.sh",
        "docker/base/fs/ins/install_searxng2.sh",
        "docker/base/fs/etc/searxng/settings.yml",
        "docker/base/fs/etc/searxng/limiter.toml",
        "docker/run/fs/exe/run_searxng.sh",
        "docker/run/fs/etc/searxng/settings.yml",
        "docker/run/fs/etc/searxng/limiter.toml",
    ]
    for relative_path in removed_paths:
        assert not (PROJECT_ROOT / relative_path).exists(), relative_path

    docker_files = [
        path
        for path in (PROJECT_ROOT / "docker/run").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]
    docker_files.append(PROJECT_ROOT / "Dockerfile")
    combined = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore") for path in docker_files
    )

    forbidden = [
        "install_searxng",
        "run_searxng",
        "SEARXNG_SETTINGS_PATH",
        "/etc/searxng",
        "/usr/local/searxng",
        "searx-pyenv",
        "[program:run_searxng]",
    ]
    for marker in forbidden:
        assert marker not in combined, marker
