from helpers.extension import Extension
from plugins._model_config.helpers.model_config import (
    KEYLESS_API_KEY_PLACEHOLDER,
    provider_allows_missing_api_key,
)


class KeylessProviderKey(Extension):
    """Keep key-optional OpenAI-compatible endpoints usable without a key.

    Providers such as ``other`` are remapped to LiteLLM's ``openai`` provider,
    whose SDK refuses to send a request without a key, and whose key lookup
    would otherwise fall back to the stored OpenAI key.
    """

    def execute(self, data: dict, **kwargs):
        args = data.get("args", ())
        call_kwargs_in = data.get("kwargs", {})
        model_type = args[0] if args else call_kwargs_in.get("provider_type", "")
        provider_id = str(
            args[1] if len(args) > 1 else call_kwargs_in.get("original_provider", "")
        ).strip().lower()
        result = data.get("result")
        if not provider_id or not isinstance(result, tuple):
            return

        litellm_provider, call_kwargs = result
        # Other remapped self-hosted targets (e.g. hosted_vllm) already run keyless.
        if provider_id == "openai" or str(litellm_provider or "").lower() != "openai":
            return
        if not provider_allows_missing_api_key(provider_id, model_type):
            return
        if str(call_kwargs.get("api_key") or "").strip() not in ("", "None", "NA"):
            return
        call_kwargs["api_key"] = KEYLESS_API_KEY_PLACEHOLDER
