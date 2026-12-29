import pytest

import models
from helpers import extension
from plugins._model_config.extensions.python._functions.models._merge_provider_defaults.end import (
    _10_keyless_provider_key as keyless_key,
)
from plugins._model_config.helpers.model_config import KEYLESS_API_KEY_PLACEHOLDER


@pytest.fixture
def stored_keys(monkeypatch):
    keys: dict[str, str] = {}
    hooks = {"_functions/models/_merge_provider_defaults/end": [keyless_key.KeylessProviderKey]}
    monkeypatch.setattr(extension, "_get_extension_classes", lambda point, **kwargs: hooks.get(point, []))
    monkeypatch.setattr(models, "get_api_key_raw", lambda service: keys.get(service, "None"))
    return keys


def _chat_key(provider: str, **kwargs):
    return models.get_chat_model(provider, "local-model", **kwargs).kwargs.get("api_key")


def test_other_without_key_sends_placeholder(stored_keys):
    assert _chat_key("other", api_base="http://127.0.0.1:9999/v1") == KEYLESS_API_KEY_PLACEHOLDER
    embedding = models.get_embedding_model("other", "local-embed", api_base="http://127.0.0.1:9999/v1")
    assert embedding.kwargs.get("api_key") == KEYLESS_API_KEY_PLACEHOLDER


def test_other_never_borrows_the_openai_key(stored_keys):
    stored_keys["openai"] = "sk-openai-secret"
    assert _chat_key("other", api_base="http://127.0.0.1:9999/v1") == KEYLESS_API_KEY_PLACEHOLDER


def test_other_uses_its_own_or_explicit_key(stored_keys):
    stored_keys["openai"] = "sk-openai-secret"
    stored_keys["other"] = "sk-local"
    assert _chat_key("other") == "sk-local"
    assert _chat_key("other", api_key="sk-explicit") == "sk-explicit"


def test_key_required_providers_keep_existing_lookup(stored_keys):
    # Same-vendor remaps may still use the LiteLLM provider's key.
    stored_keys["zai"] = "zai-key"
    assert _chat_key("zai_coding") == "zai-key"
    # Unmapped providers without a key still send none.
    assert _chat_key("openrouter") is None
