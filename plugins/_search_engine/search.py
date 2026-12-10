"""Web search CLI using the provider selected in Search Engine settings."""

import argparse
from contextlib import redirect_stdout
import json
import sys

import httpx
from filelock import Timeout

from helpers import dotenv, plugins
from helpers.sandbox import SandboxError
from plugins._search_engine.hooks import (
    API_KEY_PATTERN,
    KEY_NAMES,
    get_provider,
    get_search_option,
    provider_label,
)

MAX_RESULTS = 10
MAX_SNIPPET_LENGTH = 1200
TIMEOUT = 15


def get_api_key(provider):
    for name in (KEY_NAMES[provider], f'API_KEY_{provider.upper()}', f'{provider.upper()}_API_KEY'):
        key = (dotenv.get_dotenv_value(name) or '').strip()
        if key and key != 'None':
            if not API_KEY_PATTERN.fullmatch(key):
                raise ValueError(f'Invalid {provider_label(provider)} API key.')
            return key
    raise ValueError(f'Add a {provider_label(provider)} API key in Search Engine settings.')


def search_hosted(provider, query, key, config=None):
    label = provider_label(provider)
    option = get_search_option(provider, config or {})
    text_fields = ('snippet',)
    try:
        if provider == 'brave':
            text_fields = ('description',)
            params = {'q': query, 'count': MAX_RESULTS}
            if option == 'web':
                params['text_decorations'] = 'false'
            response = httpx.get(
                f'https://api.search.brave.com/res/v1/{option}/search',
                params=params,
                headers={'X-Subscription-Token': key},
                timeout=TIMEOUT,
            )
        else:
            if provider == 'deepseek':
                if len(query) > 128:
                    raise ValueError('DeepSeek Search queries must be at most 128 characters.')
                endpoint = 'https://api.deepseek.com/v1/tools/search'
                options = {'count': MAX_RESULTS}
                if option == 'content':
                    options['need_content'] = True
                    text_fields = ('content', 'summary', 'snippet')
                elif option == 'summary':
                    text_fields = ('summary', 'snippet')
            else:
                endpoint = 'https://api.perplexity.ai/search'
                options = {'search_type': option, 'max_results': MAX_RESULTS}
            response = httpx.post(
                endpoint,
                json={'query': query, **options},
                headers={'Authorization': f'Bearer {key}'},
                timeout=TIMEOUT,
            )
    except httpx.TimeoutException:
        raise ValueError(f'{label} timed out.') from None
    except httpx.RequestError:
        raise ValueError(f'Could not reach {label}.') from None

    if response.status_code in (401, 403):
        raise ValueError(f'{label} denied access. Check the API key and account permissions.')
    if response.status_code == 402:
        raise ValueError(f'{label} requires credits or an active plan.')
    if response.status_code == 429:
        raise ValueError(f'{label} rate limit reached. Try again later.')
    if not response.is_success:
        raise ValueError(f'{label} returned HTTP {response.status_code}.')

    invalid_response = f'{label} returned an invalid search response.'
    try:
        payload = response.json()
    except ValueError:
        raise ValueError(invalid_response) from None
    if not isinstance(payload, dict):
        raise ValueError(invalid_response)
    if provider == 'brave' and option == 'web':
        web = payload.get('web')
        # Brave omits the web section when the search yields no web results.
        if 'web' not in payload and payload.get('type') == 'search':
            web = {'results': []}
        items = web.get('results') if isinstance(web, dict) else None
    else:
        items = payload.get('results')
    if not isinstance(items, list):
        raise ValueError(invalid_response)

    results = []
    for item in items[:MAX_RESULTS]:
        if not isinstance(item, dict):
            raise ValueError(invalid_response)
        url = item.get('url')
        if not isinstance(url, str) or not url.lower().startswith(('http://', 'https://')):
            continue
        title = item.get('title')
        for field in text_fields:
            snippet = item.get(field)
            if isinstance(snippet, str) and snippet.strip():
                break
        else:
            snippet = ''
        results.append({
            'title': title if isinstance(title, str) else '',
            'url': url,
            'content': snippet[:MAX_SNIPPET_LENGTH],
        })
    return {'query': query, 'results': results, 'unresponsive_engines': []}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query', nargs='?')
    parser.add_argument('--status', action='store_true', help='Check provider readiness without making a search')
    args = parser.parse_args(argv)
    if (args.status and args.query is not None) or (not args.status and not args.query):
        parser.error('provide a query or --status')

    try:
        with redirect_stdout(sys.stderr):
            dotenv.load_dotenv()
            config = plugins.get_plugin_config('_search_engine') or {}
            provider = get_provider(config)
            if provider == 'searxng':
                from plugins._searxng import search as searxng

                manager = searxng.get_manager()
                if args.status:
                    result = searxng.status(manager)
                else:
                    result = searxng.search(args.query, manager, plugins.get_plugin_config('_searxng'))
            elif args.status:
                get_api_key(provider)
                result = {'state': 'idle', 'busy': False}
            else:
                if not args.query.strip() or len(args.query) > 8192:
                    raise ValueError('Search query must contain between 1 and 8192 characters')
                result = search_hosted(provider, args.query, get_api_key(provider), config)
    except (SandboxError, OSError, ValueError, Timeout) as exc:
        print(json.dumps({'error': str(exc)}), flush=True)
        return 1
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
