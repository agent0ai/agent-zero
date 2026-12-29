"""Run SearXNG's WSGI search endpoint inside the guest without a listening port."""
import os
import json
import sys
import secrets

os.environ['SEARXNG_SETTINGS_PATH'] = '/plugin/sandbox/settings.yml'
os.environ['SEARXNG_SECRET'] = secrets.token_hex(32)


def configure_proxy_auth(proxy_url, proxy_auth):
    from searx.network import client

    proxy_kwargs = client._proxy_kwargs

    def authenticated_proxy_kwargs(proxies, enable_http):
        kwargs = proxy_kwargs(proxies, enable_http)
        if kwargs.get('proxy') == proxy_url:
            kwargs['proxy_auth'] = proxy_auth
        return kwargs

    client._proxy_kwargs = authenticated_proxy_kwargs


def handle(payload, proxy_auth=None):
    query = payload.get('query')
    if not isinstance(query, str) or not query.strip() or len(query) > 8192:
        raise ValueError('Search query must contain between 1 and 8192 characters')
    options = payload.get('options', {})
    if proxy_url := options.get('proxy_url'):
        from searx import settings

        settings['outgoing']['proxies'] = {'all://': [proxy_url]}
        if proxy_auth:
            configure_proxy_auth(proxy_url, proxy_auth)
    # Importing webapp initializes the SearXNG network clients.
    from searx.webapp import app

    form = {'q': query, 'format': 'json'}
    for field in ('categories', 'time_range', 'safesearch'):
        if field in options:
            form[field] = options[field]
    with app.test_client() as client:
        response = client.post('/search', data=form)
        if response.status_code != 200:
            raise RuntimeError(f'SearXNG returned HTTP {response.status_code}')
        result = response.get_json()
        if not isinstance(result, dict) or not isinstance(result.get('results'), list):
            raise RuntimeError('SearXNG returned an invalid search response')
        return {
            'query': query,
            'results': [{key: item.get(key, '') for key in ('title', 'url', 'content')}
                        for item in result['results'][:10]],
            'unresponsive_engines': result.get('unresponsive_engines', []),
        }


if __name__ == '__main__':
    options = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    proxy_auth = tuple(json.load(sys.stdin)) if sys.argv[3:] == ['--proxy-auth-stdin'] else None
    result = handle({'query': sys.argv[1], 'options': options}, proxy_auth)
    print(json.dumps(result, ensure_ascii=False), flush=True)
