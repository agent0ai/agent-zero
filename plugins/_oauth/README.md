# OAuth Connections

Generic local OAuth bridge for Agent Zero.

Tokens in `auth.json` are password-equivalent credentials. Keep this plugin on trusted local machines only. Do not configure `auth_file_path` to share a rotating refresh-token file with Codex CLI or another client.

The settings UI groups providers as account-backed connections. More than one account provider can be connected at the same time, and the Main/Utility model slots can choose models from any connected OAuth provider.

Each model slot has its own provider selector. The selector lists connected OAuth accounts only, so Main and Utility can use different account-backed providers when more than one account is connected.

OAuth-backed model providers do not require users to enter API keys. Agent Zero supplies a local dummy key only at runtime after the selected account provider is connected, so unconnected providers stay blank in API-key surfaces.

Existing account connections and model settings continue to work without signing in again or entering a new key. Local model calls authenticate automatically, including when older settings contain a placeholder API key. External clients must use the proxy token configured in OAuth Connections.

On a VPS, browser access through a reverse proxy or tunnel keeps the same OAuth connection and model setup. Agent Zero authenticates its server-side model calls automatically. The proxy routes do not trust loopback addresses because public requests forwarded by a local reverse proxy can also arrive from loopback. External clients that previously relied on tokenless loopback access must supply the configured proxy token.

## Providers

### Codex/ChatGPT (`codex_oauth`)

- Uses the existing Codex device-code flow.
- Onboarding suggests `gpt-6.1-terra` for Main and `gpt-6-luna` for Utility when available in your account. You can choose other models from the live list.
- Shows the sign-in code in a selectable box with a copy button that briefly turns into a green checkmark after copying.
- Writes Codex-compatible credentials to an Agent Zero-owned `auth.json` file.
- Refreshes local tokens when needed.
- If a refresh token expires or is revoked, shows an **Open OAuth settings** toast. Choose **Reconnect** on the Codex row and complete sign-in, then retry your request. No manual disconnect is needed; cancelling sign-in preserves the saved credentials and model choices.
- Exposes the local OpenAI-compatible wrapper at `/oauth/codex/v1`.
- Keeps default reasoning effort, visible reasoning summaries, and answer verbosity editable below the quota before and after connecting. Save applies these defaults while preserving explicit per-request settings.

### GitHub Copilot (`github_copilot_oauth`)

- Uses GitHub's OAuth device flow.
- Exchanges the GitHub access token for a Copilot API token.
- Stores credentials under `usr/plugins/_oauth/github_copilot/auth.json`.

### Google Cloud Gemini (`gemini_api_oauth`)

- Uses Google's OAuth authorization-code flow with PKCE.
- Requires a user-provided Google Cloud OAuth client with the Generative Language API enabled.
- Proxies the official Gemini OpenAI-compatible endpoint at `/oauth/gemini-api/v1`.
- Stores credentials under `usr/plugins/_oauth/gemini_api/auth.json`.
- Uses Gemini API billing and quotas. It does not use Antigravity, Gemini Code Assist, Gemini CLI, Google AI Pro, or Google AI Ultra subscription quota.

### Grok (`xai_grok_oauth`)

- Uses the device-code flow: Agent Zero shows a code, the sign-in page opens with it filled in, and the connection completes once you approve it. No callback has to reach Agent Zero, so it works the same locally, in Docker, and on a remote host.
- Signs in with the account behind your X Subscription (Free, Plus, Premium, Super, Ultra) or an earlier SuperGrok or X Premium plan. Which tiers may use third-party sign-in is decided on the provider's side; a denied sign-in or request points to the tier, and the API-key `xai` provider remains the alternative.
- Sends requests to the Grok API at `api.x.ai` through `/oauth/xai-grok/v1`.
- Stores credentials under `usr/plugins/_oauth/xai_grok/auth.json`.

## Usage Plan Metadata

The status API exposes `usage_plan_catalog` for subscription and billing context. It covers only connectable providers: Codex, GitHub Copilot, Google Cloud Gemini, and Grok.

The same status response also includes `oauth_accounts`, a compact summary used by the settings modal, welcome discovery card, and onboarding wizard. Keep that summary provider-registry driven so new OAuth providers appear consistently across those surfaces.

## Remote Google Cloud Callback

When Agent Zero is running on a remote host, the browser may complete the Google authorization step somewhere other than the machine serving the local callback route. In that case, paste the callback value into the Google Cloud Gemini card.

The card accepts any of these formats:

- Full callback URL.
- Query string such as `?code=...&state=...`.
- Bare authorization code.
