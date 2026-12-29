import re

from helpers import dotenv

KEY_NAMES = {
    'brave': 'BRAVE_SEARCH_API_KEY',
    'perplexity': 'PERPLEXITY_SEARCH_API_KEY',
    'deepseek': 'DEEPSEEK_SEARCH_API_KEY',
}
SEARCH_OPTIONS = {
    'brave': ('brave_search_mode', ('web', 'news', 'images', 'videos')),
    'perplexity': ('perplexity_search_mode', ('fast', 'web', 'people')),
    'deepseek': ('deepseek_result_text', ('snippet', 'summary', 'content')),
}
API_KEY_PATTERN = re.compile(r'[A-Za-z0-9._~+/=-]+')
QUERY_LIMIT = 8192
QUERY_ERROR = 'Search query must contain between 1 and 8192 characters'


def validate_query(query):
    if not isinstance(query, str) or not query.strip() or len(query) > QUERY_LIMIT:
        raise ValueError(QUERY_ERROR)


def provider_label(provider):
    return 'DeepSeek Search' if provider == 'deepseek' else f'{provider.capitalize()} Search'


def get_provider(config):
    provider = config.get('provider', 'searxng')
    if provider not in ('searxng', *KEY_NAMES):
        raise ValueError('Unsupported web search provider.')
    return provider


def get_search_option(provider, config):
    field, choices = SEARCH_OPTIONS[provider]
    value = config.get(field, choices[0])
    if value not in choices:
        raise ValueError(f'Unsupported option for {provider_label(provider)}.')
    return value


def save_plugin_config(settings):
    config = {'provider': get_provider(settings)}
    for name, (field, _) in SEARCH_OPTIONS.items():
        if field in settings:
            config[field] = get_search_option(name, settings)

    keys = {}
    for name, env_name in KEY_NAMES.items():
        value = settings.get(f'{name}_api_key', '')
        if not isinstance(value, str):
            raise ValueError(f'Invalid {provider_label(name)} API key.')
        value = value.strip()
        if value:
            if not API_KEY_PATTERN.fullmatch(value):
                raise ValueError(f'Invalid {provider_label(name)} API key.')
            keys[env_name] = value
    for env_name, value in keys.items():
        dotenv.save_dotenv_value(env_name, value)
    return config
