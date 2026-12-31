from pathlib import Path
from types import SimpleNamespace
import json
import multiprocessing

import httpx
import pytest

from plugins._search_engine import hooks as search_hooks, search as web_search
from plugins._searxng import search as cli


class Manager:
    def __init__(self, root):
        self.config = SimpleNamespace(instances_dir=root)
        self.events = []
        self.installed = ''
        self.fail_install = False
        self.fail_search = False
        self.search_args = []
        self.search_proxy_auth = None

    def create(self, name, **kwargs):
        assert kwargs['service'] is True and kwargs['share_usr'] is False
        assert kwargs['sandbox_type'] == 'permanent'
        assert [mount.destination for mount in kwargs['mounts']] == ['/plugin', '/worker']
        self.events.append('create')
        path = self.config.instances_dir / name
        path.mkdir()
        (path / 'metadata.json').write_text('{}')

    def stop(self, name):
        self.events.append('stop')

    def start(self, name):
        self.events.append('start')

    def set_command(self, name, command):
        assert command == []

    def set_mounts(self, name, mounts):
        pass

    def read_file(self, name, path):
        return self.installed

    def exec(self, name, argv, timeout, *, stdin=None):
        if argv[0] == 'sh':
            assert stdin is None
            assert timeout == 1800
            assert cli.status(self)['state'] == 'installing'
            assert cli.status(self)['busy'] is True
            self.events.append('install')
            if self.fail_install:
                return SimpleNamespace(exit_code=1, stdout='', stderr='install failed')
            self.installed = argv[-1]
            return SimpleNamespace(exit_code=0, stdout='', stderr='')
        assert timeout == 60
        assert cli.status(self)['state'] == 'searching'
        self.events.append('search')
        self.search_args = argv[2:]
        self.search_proxy_auth = json.load(stdin) if stdin is not None else None
        if self.fail_search:
            return SimpleNamespace(exit_code=1, stdout='', stderr=json.dumps(self.search_proxy_auth))
        return SimpleNamespace(exit_code=0, stdout=json.dumps({'query': argv[2], 'results': []}), stderr='')


def test_cold_install_and_warm_reuse(tmp_path, capsys):
    manager = Manager(tmp_path)
    assert cli.search('test', manager) == {'query': 'test', 'results': []}
    assert manager.events == ['create', 'install', 'search', 'stop']
    assert manager.search_args == ['test']
    assert cli.status(manager)['state'] == 'idle'
    assert cli.status(manager)['busy'] is False
    manager.events.clear()
    cli.search('another query', manager)
    assert manager.events == ['stop', 'start', 'search', 'stop']
    assert 'First use may take' in capsys.readouterr().err


def test_failed_install_stops_and_retries(tmp_path):
    manager = Manager(tmp_path)
    manager.fail_install = True
    with pytest.raises(cli.SandboxError, match='install failed'):
        cli.search('test', manager)
    assert manager.events[-1] == 'stop'
    assert not manager.installed
    assert cli.status(manager)['state'] == 'error'
    manager.fail_install = False
    cli.search('retry', manager)
    assert manager.events.count('install') == 2
    assert cli.status(manager)['state'] == 'idle'


@pytest.mark.parametrize('query', ['', ' ', None, 42, 'x' * 8193])
def test_invalid_query_never_touches_sandbox(query):
    with pytest.raises(ValueError, match='Search query'):
        cli.search(query, None)


def _hold_setup(root, ready, release):
    manager = SimpleNamespace(config=SimpleNamespace(instances_dir=Path(root)))
    with cli.locked(manager) as path:
        cli._write_status(path, 'installing', 'Installing test dependencies')
        ready.set()
        release.wait(20)


def _wait_for_setup(root, waiting, entered):
    manager = SimpleNamespace(config=SimpleNamespace(instances_dir=Path(root)))
    waiting.set()
    with cli.locked(manager):
        entered.set()


def test_process_lock_reports_installing_and_serializes_callers(tmp_path):
    context = multiprocessing.get_context('spawn')
    ready, release, waiting, entered = (context.Event() for _ in range(4))
    owner = context.Process(target=_hold_setup, args=(str(tmp_path), ready, release))
    waiter = context.Process(target=_wait_for_setup, args=(str(tmp_path), waiting, entered))
    manager = Manager(tmp_path)
    owner.start()
    try:
        assert ready.wait(20)
        assert cli.status(manager)['state'] == 'installing'
        assert cli.status(manager)['busy'] is True
        waiter.start()
        assert waiting.wait(20)
        assert not entered.wait(.3)
        release.set()
        assert entered.wait(20)
    finally:
        release.set()
        owner.join(20)
        if owner.is_alive():
            owner.kill()
            owner.join()
        if waiter.pid:
            waiter.join(20)
            if waiter.is_alive():
                waiter.kill()
                waiter.join()
    assert owner.exitcode == waiter.exitcode == 0
    assert cli.status(manager)['state'] == 'interrupted'
    assert cli.status(manager)['busy'] is False


def test_killed_installer_releases_lock_and_reports_interrupted(tmp_path):
    context = multiprocessing.get_context('spawn')
    ready, release = context.Event(), context.Event()
    owner = context.Process(target=_hold_setup, args=(str(tmp_path), ready, release))
    owner.start()
    try:
        assert ready.wait(20)
        owner.kill()
        owner.join(20)
        manager = Manager(tmp_path)
        assert cli.status(manager)['state'] == 'interrupted'
        cli.search('retry after kill', manager)
        assert manager.events.count('install') == 1
    finally:
        if owner.is_alive():
            owner.kill()
        owner.join()


def test_default_cli_status_never_starts_a_sandbox(monkeypatch, tmp_path, capsys):
    manager = Manager(tmp_path)
    monkeypatch.setattr(cli, 'get_manager', lambda: manager)
    monkeypatch.setattr(web_search.dotenv, 'load_dotenv', lambda: None)
    monkeypatch.setattr(web_search.plugins, 'get_plugin_config', lambda _: {})
    monkeypatch.setenv('BRAVE_SEARCH_API_KEY', 'available-key')
    monkeypatch.setenv('DEEPSEEK_SEARCH_API_KEY', 'available-key')
    assert cli.main(['--status']) == 0
    assert json.loads(capsys.readouterr().out) == {'state': 'idle', 'busy': False}
    assert manager.events == []


def test_search_cli_passes_saved_searxng_options_to_guest(monkeypatch, tmp_path, capsys):
    manager = Manager(tmp_path)
    options = {
        'categories': 'news', 'time_range': 'week', 'safesearch': '2',
        'proxy_url': 'socks5h://proxy.example:1080',
    }
    configs = {'_search_engine': {'provider': 'searxng'}, '_searxng': options}
    monkeypatch.setattr(cli, 'get_manager', lambda: manager)
    monkeypatch.setattr(web_search.dotenv, 'load_dotenv', lambda: None)
    monkeypatch.setattr(web_search.plugins, 'get_plugin_config', configs.__getitem__)

    assert web_search.main(['a query']) == 0
    assert json.loads(capsys.readouterr().out)['query'] == 'a query'
    query, encoded_options = manager.search_args
    assert query == 'a query'
    assert json.loads(encoded_options) == options
    assert manager.search_proxy_auth is None


def test_search_cli_keeps_searxng_auth_out_of_argv_and_errors(monkeypatch, tmp_path, capsys):
    manager = Manager(tmp_path)
    settings = {'proxy_url': 'https://proxy.example:3128', 'proxy_username': 'proxy-account', 'proxy_password': 'tést-pass:@'}
    configs = {'_search_engine': {'provider': 'searxng'}, '_searxng': settings}
    monkeypatch.setattr(cli, 'get_manager', lambda: manager)
    monkeypatch.setattr(web_search.dotenv, 'load_dotenv', lambda: None)
    monkeypatch.setattr(web_search.plugins, 'get_plugin_config', configs.__getitem__)

    manager.fail_search = True
    assert web_search.main(['a query']) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)['error'] == 'SearXNG proxy search failed. Check the proxy connection and credentials.'
    assert manager.search_args == ['a query', json.dumps({'proxy_url': settings['proxy_url']}), '--proxy-auth-stdin']
    assert manager.search_proxy_auth == [settings['proxy_username'], settings['proxy_password']]
    assert 'proxy-account' not in output.out + output.err
    assert 'pass:@' not in output.out + output.err
    assert manager.events[-1] == 'stop'

    settings['proxy_url'] = ''
    manager.fail_search = False
    assert web_search.main(['a query']) == 0
    assert manager.search_args == ['a query']
    assert manager.search_proxy_auth is None


def test_hooks_are_lazy_and_share_the_cli_lock(monkeypatch, tmp_path):
    from plugins._searxng import hooks
    manager = Manager(tmp_path)
    monkeypatch.setattr(cli, 'get_manager', lambda: manager)
    assert hooks.install()['installed_on_demand'] is True
    assert manager.events == []
    cli.search('test', manager)
    hooks.disable()
    assert manager.events[-1] == 'stop'
    manager.delete = lambda name, **kwargs: manager.events.append(('delete', name, kwargs))
    hooks.uninstall()
    assert manager.events[-1] == ('delete', cli.NAME, {'missing_ok': True})


@pytest.fixture
def select_hosted(monkeypatch):
    def select(provider, **options):
        monkeypatch.setattr(web_search.dotenv, 'load_dotenv', lambda: None)
        monkeypatch.setattr(web_search.plugins, 'get_plugin_config', lambda _: {'provider': provider, **options})
        monkeypatch.setattr(cli, 'get_manager', lambda: pytest.fail('hosted search started SearXNG'))
        for name in (search_hooks.KEY_NAMES[provider], f'API_KEY_{provider.upper()}', f'{provider.upper()}_API_KEY'):
            monkeypatch.delenv(name, raising=False)
    return select


@pytest.mark.parametrize(
    'provider,method,url,header,snippet_field',
    [
        ('brave', 'GET', 'https://api.search.brave.com/res/v1/web/search', 'X-Subscription-Token', 'description'),
        ('perplexity', 'POST', 'https://api.perplexity.ai/search', 'Authorization', 'snippet'),
        ('deepseek', 'POST', 'https://api.deepseek.com/v1/tools/search', 'Authorization', 'snippet'),
    ],
)
def test_hosted_cli_request_and_legacy_result_shape(
    provider, method, url, header, snippet_field, select_hosted, monkeypatch, capsys,
):
    select_hosted(provider)
    monkeypatch.setenv(search_hooks.KEY_NAMES[provider], 'search-key')
    query = 'news in São Paulo'
    expected = [{'title': f'Result {i}', 'url': f'https://example.com/{i}', 'content': 'Excerpt'} for i in range(12)]
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == method
        assert str(request.url.copy_with(query=None)) == url
        results = [{'title': item['title'], 'url': item['url'], snippet_field: item['content']} for item in expected]
        results[0][snippet_field] = 'x' * 1500
        if provider == 'brave':
            assert request.headers[header] == 'search-key'
            assert request.url.params['q'] == query
            assert request.url.params['count'] == '10'
            return httpx.Response(200, json={'web': {'results': results}})
        assert request.headers[header] == 'Bearer search-key'
        if provider == 'deepseek':
            assert json.loads(request.content) == {'query': query, 'count': 10}
        else:
            assert json.loads(request.content) == {'query': query, 'search_type': 'fast', 'max_results': 10}
        return httpx.Response(200, json={'results': results})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        monkeypatch.setattr(web_search.httpx, method.lower(), getattr(client, method.lower()))
        assert web_search.main([query]) == 0
        expected[0]['content'] = 'x' * 1200
        assert json.loads(capsys.readouterr().out) == {
            'query': query, 'results': expected[:10], 'unresponsive_engines': [],
        }
        assert web_search.main(['--status']) == 0
        assert json.loads(capsys.readouterr().out) == {'state': 'idle', 'busy': False}
    assert len(calls) == 1


@pytest.mark.parametrize('mode', ['web', 'people'])
def test_perplexity_cli_sends_selected_search_mode(mode, select_hosted, monkeypatch, capsys):
    select_hosted('perplexity', perplexity_search_mode=mode)
    monkeypatch.setenv('PERPLEXITY_SEARCH_API_KEY', 'search-key')

    def reply(url, *, json, **kwargs):
        assert url == 'https://api.perplexity.ai/search'
        assert json == {'query': 'example', 'search_type': mode, 'max_results': 10}
        return httpx.Response(200, json={'results': []})

    monkeypatch.setattr(web_search.httpx, 'post', reply)
    assert web_search.main(['example']) == 0
    assert json.loads(capsys.readouterr().out)['results'] == []


@pytest.mark.parametrize('mode', ['news', 'images', 'videos'])
def test_brave_cli_uses_dedicated_search_endpoint(mode, select_hosted, monkeypatch, capsys):
    select_hosted('brave', brave_search_mode=mode)
    monkeypatch.setenv('BRAVE_SEARCH_API_KEY', 'search-key')

    def reply(url, *, params, **kwargs):
        assert url == f'https://api.search.brave.com/res/v1/{mode}/search'
        assert params == {'q': 'example', 'count': 10}
        return httpx.Response(200, json={'results': [{'title': 'Example', 'url': 'https://example.com'}]})

    monkeypatch.setattr(web_search.httpx, 'get', reply)
    assert web_search.main(['example']) == 0
    assert json.loads(capsys.readouterr().out)['results'] == [
        {'title': 'Example', 'url': 'https://example.com', 'content': ''},
    ]


@pytest.mark.parametrize('mode,expected', [
    ('summary', ['Summary', 'Summary', 'Snippet']),
    ('content', ['x' * 1200, 'Summary', 'Snippet']),
])
def test_deepseek_cli_selects_bounded_result_text(mode, expected, select_hosted, monkeypatch, capsys):
    select_hosted('deepseek', deepseek_result_text=mode)
    monkeypatch.setenv('DEEPSEEK_SEARCH_API_KEY', 'search-key')

    def reply(url, *, json, **kwargs):
        options = {'need_content': True} if mode == 'content' else {}
        assert json == {'query': 'example', 'count': 10, **options}
        return httpx.Response(200, json={'results': [
            {'url': 'https://example.com/1', 'content': 'x' * 1500, 'summary': 'Summary', 'snippet': 'Snippet'},
            {'url': 'https://example.com/2', 'content': '', 'summary': 'Summary', 'snippet': 'Snippet'},
            {'url': 'https://example.com/3', 'content': None, 'summary': ' ', 'snippet': 'Snippet'},
        ]})

    monkeypatch.setattr(web_search.httpx, 'post', reply)
    assert web_search.main(['example']) == 0
    assert [item['content'] for item in json.loads(capsys.readouterr().out)['results']] == expected


@pytest.mark.parametrize(
    'response,message',
    [
        (httpx.Response(200, json={'type': 'search'}), None),
        (httpx.Response(200, content=b'secret body'), 'invalid search response'),
        (httpx.Response(401, text='secret body'), 'denied access'),
        (httpx.Response(429, text='secret body'), 'rate limit'),
        (httpx.ReadTimeout('secret body'), 'timed out'),
    ],
)
def test_hosted_errors_are_json_and_keep_upstream_details_private(
    response, message, select_hosted, monkeypatch, capsys,
):
    select_hosted('brave')
    monkeypatch.setenv('BRAVE_SEARCH_API_KEY', 'search-key')

    def reply(*args, **kwargs):
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(web_search.httpx, 'get', reply)
    code = web_search.main(['private query'])
    output = capsys.readouterr().out
    if message is None:
        assert code == 0 and json.loads(output)['results'] == []
    else:
        assert code == 1 and message in json.loads(output)['error']
        assert not any(value in output for value in ('secret body', 'private query', 'search-key'))


def test_hosted_missing_key_fails_before_network(select_hosted, monkeypatch, capsys):
    select_hosted('perplexity')
    monkeypatch.setattr(web_search.httpx, 'post', lambda *args, **kwargs: pytest.fail('query sent without a key'))
    assert web_search.main(['query']) == 1
    assert 'Search Engine settings' in json.loads(capsys.readouterr().out)['error']


def test_deepseek_query_limit_and_standard_api_key(select_hosted, monkeypatch, capsys):
    select_hosted('deepseek')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'existing-key')
    calls = []

    def reply(url, **kwargs):
        assert kwargs['headers']['Authorization'] == 'Bearer existing-key'
        calls.append(kwargs['json']['query'])
        return httpx.Response(200, json={'results': []})

    monkeypatch.setattr(web_search.httpx, 'post', reply)
    assert web_search.main(['é' * 129]) == 1
    assert '128 characters' in json.loads(capsys.readouterr().out)['error']
    assert not calls
    assert web_search.main(['é' * 128]) == 0
    assert json.loads(capsys.readouterr().out) == {'query': 'é' * 128, 'results': [], 'unresponsive_engines': []}
    assert calls == ['é' * 128]


def test_save_search_settings_keeps_keys_out_of_plugin_config(monkeypatch):
    writes = []
    monkeypatch.setattr(search_hooks.dotenv, 'save_dotenv_value', lambda name, key: writes.append((name, key)))
    assert search_hooks.save_plugin_config({'provider': 'brave', 'brave_api_key': ' brave-key '}) == {'provider': 'brave'}
    assert search_hooks.save_plugin_config({'provider': 'perplexity', 'perplexity_api_key': ' '}) == {'provider': 'perplexity'}
    assert search_hooks.save_plugin_config({'provider': 'deepseek', 'deepseek_api_key': 'deepseek-key'}) == {'provider': 'deepseek'}
    with pytest.raises(ValueError, match='Invalid Perplexity'):
        search_hooks.save_plugin_config({'provider': 'perplexity', 'perplexity_api_key': 'key\nOTHER=1'})
    with pytest.raises(ValueError, match='Unsupported'):
        search_hooks.save_plugin_config({'provider': 'unknown', 'brave_api_key': 'new-key'})
    assert writes == [('BRAVE_SEARCH_API_KEY', 'brave-key'), ('DEEPSEEK_SEARCH_API_KEY', 'deepseek-key')]


def test_save_search_settings_preserves_all_provider_options_and_rejects_invalid_values(monkeypatch):
    monkeypatch.setattr(search_hooks.dotenv, 'save_dotenv_value', lambda *args: pytest.fail('unexpected key write'))
    settings = {
        'provider': 'perplexity',
        'perplexity_search_mode': 'people',
        'brave_search_mode': 'videos',
        'deepseek_result_text': 'summary',
    }
    assert search_hooks.save_plugin_config(settings) == settings
    with pytest.raises(ValueError, match='Unsupported option for Brave Search'):
        search_hooks.save_plugin_config({**settings, 'brave_search_mode': '../web', 'brave_api_key': 'new-key'})
