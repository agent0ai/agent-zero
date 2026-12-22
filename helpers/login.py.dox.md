# login.py DOX

## Purpose

- Own the `login.py` helper module.
- This module checks login requirements, submitted credentials and the session credential hash.
- Keep this file-level DOX profile synchronized with `login.py` because this directory is intentionally flat.

## Ownership

- `login.py` owns the runtime implementation.
- `login.py.dox.md` owns durable notes about responsibilities, contracts, side effects, and verification for that implementation.
- Top-level functions:
- `get_credentials_hash()`
- `check_credentials(username, password)`
- `is_login_required()`

## Runtime Contracts

- An empty `AUTH_LOGIN` (cleared in settings) turns sign-in off. A missing `AUTH_LOGIN` line beside a stored `AUTH_PASSWORD` means the line was lost: sign-in stays required, and no login can match until `usr/.env` is repaired. `is_login_required()` derives from `get_credentials_hash()`.
- `get_credentials_hash()` is stored in the Flask session cookie, which is signed but readable. It is HMAC-SHA256 keyed by `runtime.get_persistent_id()`, so holding a cookie does not allow offline password guessing. Changing that id or the credentials signs everyone out, as does a restart unless `FLASK_SECRET_KEY` is set.
- `check_credentials()` compares a submitted username and password with the stored ones in constant time; a missing stored value never matches.

- Helper modules own reusable framework APIs and must preserve public callers unless all callers, tests, and docs are updated together.
- Update this file whenever public functions, classes, persistence behavior, path/security assumptions, side effects, or cross-module contracts change.
- Observed side-effect areas: secret handling.
- Imported dependency areas include: `hashlib`, `hmac`, `helpers`.

## Key Concepts

- Important called helpers/classes observed in the source: `dotenv.get_dotenv_value`, `runtime.get_persistent_id`, `hmac.new`, `hmac.compare_digest`.
- Keep request/response, tool, or helper semantics documented here at the same time as source changes.

## Work Guidance

- Preserve public helper APIs used by core code and plugins unless every caller is updated.
- Keep path, auth, secret, persistence, network, and subprocess behavior explicit and bounded.
- Prefer adding cohesive helper functions here only when behavior is reused across modules.

## Verification

- Run targeted tests for changed helper behavior; run security regressions for auth, filesystem, WebSocket, tunnel, upload, or secret-handling helpers.
- Related tests observed by source search:
  - `tests/test_auth_lost_credentials.py`
  - `tests/test_http_auth_csrf.py`
  - `tests/test_oauth_gemini_api.py`
  - `tests/test_oauth_github_copilot.py`
  - `tests/test_oauth_providers.py`
  - `tests/test_oauth_xai_grok.py`
  - `tests/test_tunnel_remote_link.py`
  - `tests/test_ws_security.py`

## Child DOX Index

No child DOX files.
