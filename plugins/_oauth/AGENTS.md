# OAuth Plugin DOX

## Purpose

- Own account-backed OAuth model-provider connections for Agent Zero.
- Provide local OpenAI-compatible proxy endpoints for connectable account providers.
- Keep provider-specific OAuth behavior inside this plugin, not in core model code.
- Preserve Codex/ChatGPT compatibility while allowing additional providers through the provider registry.

## Ownership

- `plugin.yaml`, `default_config.yaml`, and `README.md` own the plugin manifest, settings defaults, and user-facing connection notes.
- `conf/model_providers.yaml` owns OAuth-backed model provider definitions and their `api_key_mode: oauth` metadata.
- `api/` owns provider-aware settings modal endpoints such as status, login start, polling, manual callback, models, and disconnect.
- `helpers/providers/` owns provider implementations, provider metadata, registry wiring, token storage helpers, and provider-specific endpoint validation.
- `helpers/summary.py` owns the shared provider-status/account summary shape consumed by the status API, discovery cards, onboarding, and OAuth settings UI.
- `helpers/routes.py` owns local OAuth callback and OpenAI-compatible proxy routes mounted by the route bootstrap extension.
- `webui/config.html` and `webui/oauth-config-store.js` own the OAuth Connections settings UI.
- `webui/assets/` owns the provider logos and their `ATTRIBUTION.md`.
- `extensions/python/_functions/models/get_api_key/end/` owns the dummy API-key extension used by OAuth model providers.
- `extensions/python/_functions/models/_merge_provider_defaults/end/` supplies internal proxy credentials after model-slot and provider defaults are merged, including legacy inline keys.
- `tests/test_oauth_*.py` and `tests/test_oauth_reconnect.mjs` own provider contract, security, UI, and compatibility regressions.

## Local Contracts

- Core model code such as `models.py` must stay provider-agnostic. Do not add Codex, GitHub Copilot, Gemini, xAI, or other OAuth provider knowledge outside plugin-owned config or plugin hooks.
- A blank `codex.codex_version` (the default) sends the npm `latest` version of `@openai/codex` for upstream version headers and catalog discovery, cached in-process for an hour; registry failures fall back to `CODEX_FALLBACK_VERSION` in `helpers/codex.py`. An explicit setting pins the version. `startup_migration/_10_codex_version_auto.py` resets saved values matching a previously shipped default pin to blank; extend its set only if a pin is ever shipped again.
- Add OAuth model providers in `_oauth/conf/model_providers.yaml`, not `_model_config/provider_metadata.yaml`.
- Provider cards and model slot actions must be driven by backend provider status. Do not reintroduce hardcoded frontend provider lists or fallback provider catalogs.
- OAuth account surfaces in settings, discovery, and onboarding must use the provider registry/status summary rather than Codex-only frontend state.
- OAuth settings pending-auth controls such as device codes, manual callback input, and provider setup fields must render inline under the relevant provider row, not as a detached section below all providers.
- Codex response defaults stay visible and editable in its provider row below usage quotas, regardless of connection status or selected provider; setup and pending-auth controls retain their own visibility rules. Provider details use theme text and muted-text colors instead of inheriting the global connected-state green.
- Device challenge codes use a selectable standalone box and an accessible copy button, reusing the shared clipboard and button-feedback helpers: successful copies briefly show a green checkmark and retain OAuth notifications.
- OAuth device-code polling must honor provider `interval`, `expires_at`, and `slow_down` updates; do not poll immediately or keep a stale fixed interval after a provider asks the client to slow down.
- Browser-callback polling loads status silently, so an unreachable or restarting server raises no toast per tick. A failed manual refresh or device poll reports once, without a Copy button.
- OAuth settings model slots must keep provider choice editable per slot, list only connected OAuth account providers, and persist the selected provider IDs into `chat_model.provider` and `utility_model.provider`.
- When exactly one OAuth provider is connected, use it as an unsaved default only for empty slots or slots already using that provider. A different saved provider must keep the explicit `Choose connected provider` prompt until the user opts into the switch.
- Provider metadata names its brand mark in `logo`, a plugin-owned asset URL, and sets `logo_mono` for single-colour marks. Status and the account summary pass both through, so settings, discovery and onboarding render logos without a frontend provider map. Logos sit on a theme-tinted tile; mono marks are drawn in black and inverted on dark themes. A provider without a logo falls back to its Material Symbol.
- A connected provider's logo tile carries a status dot: green when connected, the warning colour when reconnect is required. Usage meters turn to the warning colour at 25% left and the error colour at 10%. A model slot shows the logo of its connected provider inside the provider field.
- OAuth provider rows show a status pill only for connected accounts; model catalogs open from the model-slot field or its embedded magnifier, not from provider-row model-check actions.
- OAuth model-slot fields must match `_model_config` input and below-field dropdown geometry while opening the catalog when the field is clicked.
- OAuth settings must dispatch `model-setup-changed` when a provider connection completes; provider defaults may be inferred from one connected account, but model-name selection remains explicit.
- `helpers/providers/registry.py` is the source of truth for connectable OAuth providers.
- The models API must preserve the legacy plain `models` slug list and may add `model_metadata` entries for richer provider catalogs.
- Codex metadata recommends `gpt-6.1-terra` for Main and `gpt-6-luna` for Utility during onboarding. An explicit configured model list keeps its own ordering; these recommendations do not replace or restrict the live account catalog.
- OAuth provider config must not expose the dummy `oauth` API key in `conf/model_providers.yaml`; `get_api_key` supplies a runtime credential after the account provider reports connected. OAuth model calls to this process's loopback WebUI port and provider proxy path receive the internal credential after defaults are merged, replacing legacy keys and auth headers only in runtime kwargs. Saved settings and explicit credentials for other endpoints stay intact.
- Usage-plan metadata belongs only to connectable providers. Do not add metadata-only subscription families for providers this plugin cannot connect.
- API handlers should remain provider-aware. Missing or blank `provider_id` defaults to Codex only for existing backward compatibility; falsey non-string IDs must not silently default.
- Codex success contracts must preserve legacy fields such as `account_id` while allowing newer fields such as `account_label`.
- Do not modify Codex chat-to-responses multimodal conversion without preserving the image/text regression coverage in `tests/test_oauth_codex.py`.
- Token files are password-equivalent credentials. Store them under plugin-owned `usr/plugins/_oauth/<provider>/auth.json` paths with private permissions, and do not share rotating refresh-token files with external CLIs.
- Stored upstream base URLs and OAuth token endpoints must be validated against provider-owned allowlists before sending bearer or refresh tokens.
- Browser callback providers must support manual callback paste when the browser cannot reach the local callback route.
- Grok signs in with the device-code flow against the endpoints from `auth.x.ai` discovery, using the shared public client with `referrer=agent-zero`. Discovery, verification, and token endpoints must be HTTPS on `x.ai` before any request or link is used. It has no callback route. The account label is the email claim of the ID token. Requests go to the Grok API at `api.x.ai` in Responses mode; the provider ID and `/oauth/xai-grok` path stay as they are for saved model settings.
- Grok's curated models list the main model first and the lighter Utility suggestion second; the live `/models` catalog replaces the list once connected. Its plan metadata describes the X Subscription tiers; which tiers may sign in is not published, so a 403 is reported as a tier restriction that points to the API-key `xai` provider.
- Local proxy routes require the process-generated internal credential supplied automatically to Agent Zero model calls or an explicitly configured proxy token, regardless of source address. Loopback alone is never sufficient authorization, and routes must not add broad CORS access.
- Keep the internal proxy credential in the stable framework runtime module so bundled-plugin reloads preserve existing model clients; restarting the process generates a new credential automatically.
- Codex Responses proxy requests must include Codex client metadata and compatibility headers such as `client_metadata`, `x-codex-installation-id`, `originator`, `session-id`, and `thread-id`, and must forward `input` as a list for upstream Codex compatibility.
- `chat_model_call_before/_20_codex_session.py` gives Codex main-model turns stable per-chat, per-agent session/thread IDs for cache routing. Preserve explicit caller session/thread IDs through both proxy routes, including Chat Completions conversion, while keeping installation/window metadata plugin-owned.
- Default `prompt_cache_key` to a caller-supplied session ID (hash IDs longer than 64 characters); preserve explicit keys and do not derive keys from randomly generated fallback metadata. Codex provider defaults use local Responses state because its backend requires `store: false`.
- Codex Responses proxy requests must translate the legacy top-level `reasoning_effort` field to `reasoning.effort`; an explicit native `reasoning` field takes precedence.
- Codex Responses proxy defaults for reasoning effort, reasoning summary, and text verbosity come from the `codex` plugin config; explicit native request values take precedence.
- Codex request shaping tightens an already-advertised native `response` tool to a strict required `text` schema; it must not add tools omitted by the framework tool policy.
- Non-streaming Codex proxy responses must retain completed SSE output items when the final `response.completed` envelope omits them.
- The Codex Chat compatibility route maps real Responses usage to Chat token/detail fields. Honor `stream_options.include_usage` with a terminal empty-choices usage chunk; never fabricate missing totals. The Codex main-model hook requests usage in Chat mode unless the caller supplies stream options. Responses mode keeps its existing request shape.
- Chat compatibility replies preserve incomplete finish reasons and do not turn failed responses into successful stops. Streaming forwards upstream errors, rejects premature EOF as an error, and closes the upstream stream on completion or cancellation.
- Native OAuth streaming responses attach upstream cleanup to the Flask response lifecycle, including closure before the first chunk, cancellation, completion, and read errors.
- `codex.request_codex` sends through the module-level keep-alive `_UPSTREAM_SESSION` with cookie persistence disabled, so each request carries only its explicit headers; tests stub `_UPSTREAM_SESSION.request`.
- OAuth providers intentionally using Responses must set `a0_api_mode: responses`; all others inherit the Chat Completions default, since a local proxy route alone does not prove upstream support.

## Work Guidance

- When adding a connectable provider, add the provider class, registry entry, model-provider config, default settings, route registration, logo asset with attribution, UI support when needed, tests, and README/DOX updates together.
- Keep provider classes explicit about their auth endpoints, scopes, refresh behavior, and safe API hosts.
- Use shared helpers only for duplicated mechanics such as callback parsing, attempt lookup, model-list parsing, and JSON/error helpers.
- Keep provider policy visible in each provider module; avoid abstracting away endpoint validation or billing/quota caveats.
- Prefer plugin-local imports such as `plugins._oauth.helpers...` for bundled plugin code.
- Keep `_oauth` account providers separate from API-key providers in core configuration.
- Keep the OAuth settings page account-backed only. API-key and local provider setup belongs in model configuration and onboarding.
- Treat Gemini API OAuth as a Google Cloud OAuth-client flow. Do not conflate it with Antigravity, Gemini Code Assist, Gemini CLI, Google AI Pro, or Google AI Ultra subscription quota.
- Treat Claude Code subscription auth and Antigravity product auth as non-connectable unless their vendors provide an explicit third-party provider contract.
- Keep user-facing errors safe: report setup or tier restrictions without exposing tokens, callback secrets, or raw auth payloads.
- Codex refresh-token rejection raises a safe `reconnect_required` HTTP 401, marks the private auth file, and sends one actionable notification per failed connection. Marked credentials must not refresh again until successful sign-in replaces them or disconnect clears them; transient upstream failures must not mark credentials. Status retains account metadata and exposes `reconnect_required`.
- Codex Reconnect reuses device sign-in without deleting stored credentials or model choices. Pending device controls remain visible for connected accounts; only successful sign-in replaces tokens and clears the reconnect marker.
- The model-key hook uses the provider's optional `is_connected()` check when available, with provider status as the fallback. Codex owns its local connection check with refresh disabled. Usage fetches belong to account status, and request-time credential validation and refresh belong to the proxy.

## Verification

- Run `pytest tests/test_oauth_*.py` after backend provider, route, token, or UI contract changes.
- Proxy security tests must isolate extension discovery and provider state; passing must not depend on a saved account connection or plugin toggles in `usr/`.
- `tests/test_oauth_vps_compatibility.py` covers forwarded/public-host requests, installed-SDK HTTP streaming for all account providers, and existing clients across bundled-plugin reloads.
- Run `node tests/test_oauth_reconnect.mjs` after changing reconnect, pending-auth controls, or cancellation.
- Run `pytest tests/test_plugin_scan_prompt.py` after plugin structure, extension, or docs changes.
- Run onboarding or model-config tests when provider metadata, `api_key_mode`, or model-provider config changes.
- Run `git diff --check` before committing.
- For security-sensitive changes, include regressions that prove bearer tokens are not sent to malicious stored endpoints.
- For Codex changes, include `tests/test_oauth_codex.py` and preserve `account_id` and multimodal image bridge regressions.

## Child DOX Index

No child DOX files.
