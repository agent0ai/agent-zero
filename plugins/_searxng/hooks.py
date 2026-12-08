"""Manage SearXNG settings and sandbox lifecycle."""

from urllib.parse import urlsplit

SEARCH_FILTERS = {
    'categories': ('general', 'news', 'images', 'videos'),
    'time_range': ('', 'day', 'week', 'month', 'year'),
    'safesearch': ('0', '1', '2'),
}
PROXY_SCHEMES = ('http', 'https', 'socks4', 'socks5', 'socks5h')
PROXY_URL_ERROR = 'Enter a valid HTTP, HTTPS, or SOCKS outbound proxy URL, or leave it blank.'


def get_proxy_url(value):
    if not isinstance(value, str):
        raise ValueError(PROXY_URL_ERROR)
    value = value.strip()
    if not value:
        return ''
    if len(value) > 2048 or not value.isprintable() or any(char.isspace() for char in value):
        raise ValueError(PROXY_URL_ERROR)
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        raise ValueError(PROXY_URL_ERROR) from None
    if url.username is not None:
        raise ValueError('Enter the outbound proxy URL without embedded credentials.')
    if (url.scheme not in PROXY_SCHEMES or not url.hostname or port == 0
            or url.netloc.endswith(':') or '\\' in url.netloc
            or url.path not in ('', '/') or url.query or url.fragment):
        raise ValueError(PROXY_URL_ERROR)
    return f'{url.scheme}://{url.netloc}'


def get_search_options(settings):
    options = {}
    for field, choices in SEARCH_FILTERS.items():
        value = settings.get(field, choices[0])
        if value not in choices:
            raise ValueError(f'Invalid SearXNG {field.replace("_", " ")}.')
        if value != choices[0]:
            options[field] = value
    proxy_url = get_proxy_url(settings.get('proxy_url', ''))
    if proxy_url:
        options['proxy_url'] = proxy_url
    return options


def save_plugin_config(settings):
    return get_search_options(settings)


def install():
    return {'sandbox': True, 'installed_on_demand': True}


def disable():
    from plugins._searxng.search import NAME, get_manager, locked
    manager = get_manager()
    with locked(manager):
        if (manager.config.instances_dir / NAME / 'metadata.json').is_file():
            manager.stop(NAME)


def uninstall():
    from plugins._searxng.search import NAME, get_manager, locked
    manager = get_manager()
    with locked(manager):
        manager.delete(NAME, missing_ok=True)
