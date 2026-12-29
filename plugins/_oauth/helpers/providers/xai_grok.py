from __future__ import annotations

import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from plugins._oauth.helpers.providers.base import (
    DUMMY_API_KEY,
    XAI_GROK_PROVIDER_ID,
    CallbackResult,
    LoginPollResult,
    LoginStartResult,
    OAuthProviderMetadata,
    ProviderError,
    provider_auth_path,
    read_json_file,
    write_private_json,
)
from plugins._oauth.helpers.providers.common import (
    as_int as _as_int,
    error_message as _error_message,
    expires_ms as _expires_ms,
    json_payload as _json_payload,
    jwt_claims as _jwt_claims,
    models_from_payload as _models_from_payload,
)
from plugins._oauth.helpers.state import get_device_attempt, pop_device_attempt, put_device_attempt


XAI_ISSUER = "https://auth.x.ai"
XAI_DISCOVERY_URL = f"{XAI_ISSUER}/.well-known/openid-configuration"
XAI_CLIENT_ID = "b1a00492-073a-47ea-816f-4c329264a828"
XAI_SCOPE = "openid profile email offline_access grok-cli:access api:access"
XAI_REFERRER = "agent-zero"
XAI_DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
XAI_API_BASE = "https://api.x.ai/v1"
# Main model first, then the lighter one onboarding suggests for Utility.
CURATED_MODELS = [
    "grok-4.7",
    "grok-build-0.1",
    "grok-4.6",
    "grok-4.5",
    "grok-4.3",
]
ACCOUNT_LABEL = "Grok"
NOT_CONNECTED_MESSAGE = "Grok is not connected yet."
DEVICE_ONLY_MESSAGE = "Grok uses device-code sign-in."
OAUTH_TIER_WARNING = (
    "Grok account access depends on your X Subscription tier. "
    "If sign-in or a request is denied, the separate API-key `xai` provider may work."
)
REFRESH_MARGIN_MS = 60_000


class XaiGrokOAuthProvider:
    provider_id = XAI_GROK_PROVIDER_ID

    def auth_path(self) -> Path:
        return provider_auth_path("xai_grok")

    def read_auth(self) -> dict[str, Any]:
        return read_json_file(self.auth_path())

    def write_auth(self, data: dict[str, Any]) -> None:
        write_private_json(self.auth_path(), data)

    def discovery(self) -> dict[str, str]:
        import requests

        response = requests.get(
            XAI_DISCOVERY_URL,
            headers={"Accept": "application/json"},
            timeout=30,
        )
        payload = _json_payload(response)
        if not response.ok:
            raise ProviderError(
                _error_message(payload, f"Grok discovery failed with status {response.status_code}."),
                code="discovery_failed",
                status=response.status_code,
            )
        device_endpoint = str(payload.get("device_authorization_endpoint") or "").strip()
        token_endpoint = str(payload.get("token_endpoint") or "").strip()
        if not device_endpoint or not token_endpoint:
            raise ProviderError(
                "Grok discovery response was missing OAuth endpoints.",
                code="discovery_malformed",
                status=502,
            )
        _validate_xai_endpoint(device_endpoint)
        _validate_xai_endpoint(token_endpoint)
        return {
            "device_authorization_endpoint": device_endpoint,
            "token_endpoint": token_endpoint,
        }

    def metadata(self) -> OAuthProviderMetadata:
        return OAuthProviderMetadata(
            provider_id=XAI_GROK_PROVIDER_ID,
            display_name="Grok",
            short_name="Grok",
            model_provider_id=XAI_GROK_PROVIDER_ID,
            icon="xai",
            logo="/plugins/_oauth/webui/assets/grok.svg",
            logo_mono=True,
            auth_flow="device_code",
            default_model=CURATED_MODELS[0],
            default_models=list(CURATED_MODELS),
            proxy_base_path="/oauth/xai-grok",
            warning=OAUTH_TIER_WARNING,
        )

    def status(self) -> dict[str, Any]:
        auth = self.read_auth()
        access = str(auth.get("access") or "")
        refresh = str(auth.get("refresh") or "")
        result = {
            **self.metadata().to_dict(),
            "connected": bool(access and refresh),
            "account_label": _account_label(auth) if access or refresh else "",
            "base_url": str(auth.get("base_url") or XAI_API_BASE),
            "auth_file_path": str(self.auth_path()),
        }
        warning = str(auth.get("warning") or "")
        if warning:
            result["warning"] = warning
        elif access and refresh and _as_int(auth.get("expires"), 0) <= int(time.time() * 1000):
            result["warning"] = "The Grok access token is expired and will be refreshed on the next request."
        return result

    def start_login(self, input: dict[str, Any] | None = None, request: Any = None) -> LoginStartResult:
        del input, request
        try:
            endpoints = self.discovery()
            device = _post_device_code(endpoints["device_authorization_endpoint"])
            device_code = str(device.get("device_code") or "")
            user_code = str(device.get("user_code") or "")
            verification_url = str(device.get("verification_uri_complete") or device.get("verification_uri") or "")
            if not device_code or not user_code or not verification_url:
                raise ProviderError("Grok device-code response was malformed.", code="device_malformed", status=502)
            _validate_xai_endpoint(verification_url, code="device_invalid_endpoint")
            attempt = put_device_attempt(
                secrets.token_urlsafe(24),
                device_code,
                user_code,
                _as_positive_int(device.get("interval"), 5),
                time.time() + _as_positive_int(device.get("expires_in"), 900),
                provider_id=XAI_GROK_PROVIDER_ID,
                extra={"token_endpoint": endpoints["token_endpoint"]},
            )
        except Exception as exc:
            return LoginStartResult(
                ok=False,
                provider_id=XAI_GROK_PROVIDER_ID,
                flow="device_code",
                error=str(exc),
                message=str(exc),
            )

        return LoginStartResult(
            ok=True,
            provider_id=XAI_GROK_PROVIDER_ID,
            flow="device_code",
            attempt_id=attempt.attempt_id,
            verification_url=verification_url,
            user_code=attempt.user_code,
            interval=attempt.interval,
            expires_at=attempt.expires_at,
        )

    def poll_login(self, input: dict[str, Any] | None = None, request: Any = None) -> LoginPollResult:
        del request
        attempt_id = str((input or {}).get("attempt_id") or "").strip()
        if not attempt_id:
            return _poll_error("Missing device authorization attempt.")

        attempt = get_device_attempt(attempt_id)
        if attempt is None:
            return _poll_error("Device authorization expired.", expired=True)
        if attempt.provider_id != XAI_GROK_PROVIDER_ID:
            return _poll_error("Device authorization provider mismatch.")

        token_endpoint = str(attempt.extra.get("token_endpoint") or "")
        try:
            payload = _post_device_poll(token_endpoint, attempt.device_auth_id)
        except Exception as exc:
            return _poll_error(str(exc))

        error = str(payload.get("error") or "")
        if error in {"authorization_pending", "slow_down"}:
            interval = attempt.interval
            if error == "slow_down":
                interval += 5
                put_device_attempt(
                    attempt.attempt_id,
                    attempt.device_auth_id,
                    attempt.user_code,
                    interval,
                    attempt.expires_at,
                    provider_id=XAI_GROK_PROVIDER_ID,
                    extra=attempt.extra,
                )
            return LoginPollResult(
                ok=True,
                provider_id=XAI_GROK_PROVIDER_ID,
                completed=False,
                interval=interval,
                expires_at=attempt.expires_at,
            )
        if error in {"expired_token", "access_denied"}:
            pop_device_attempt(attempt_id)
            return _poll_error(
                "Device authorization expired." if error == "expired_token" else "Grok sign-in was declined.",
                expired=error == "expired_token",
            )
        if error:
            return _poll_error(_error_message(payload, error))

        try:
            _validate_token_payload(payload, require_refresh=True)
            auth = _auth_from_token_payload(payload, token_endpoint)
            self.write_auth(auth)
        except Exception as exc:
            return _poll_error(str(exc))

        pop_device_attempt(attempt_id)
        return LoginPollResult(
            ok=True,
            provider_id=XAI_GROK_PROVIDER_ID,
            completed=True,
            account_label=_account_label(auth),
        )

    def complete_callback(
        self,
        args: dict[str, Any],
        request: Any = None,
    ) -> CallbackResult:
        del args, request
        return CallbackResult(ok=False, provider_id=XAI_GROK_PROVIDER_ID, error=DEVICE_ONLY_MESSAGE)

    def manual_callback(self, input: dict[str, Any], request: Any = None) -> LoginPollResult:
        del input, request
        return _poll_error(DEVICE_ONLY_MESSAGE)

    def ensure_fresh_auth(self) -> dict[str, Any]:
        auth = self.read_auth()
        access = str(auth.get("access") or "")
        refresh = str(auth.get("refresh") or "")
        if not access or not refresh:
            return auth

        expires = _as_int(auth.get("expires"), 0)
        if expires and expires > int(time.time() * 1000) + REFRESH_MARGIN_MS:
            return auth

        token_endpoint = str(auth.get("token_endpoint") or "")
        if not token_endpoint:
            token_endpoint = self.discovery()["token_endpoint"]
        _validate_xai_endpoint(token_endpoint, code="invalid_token_endpoint")
        try:
            refreshed = self._refresh_tokens(token_endpoint, refresh, auth)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                f"Grok token refresh failed: {exc}",
                code="auth_refresh_failed",
                status=401,
            ) from exc
        self.write_auth(refreshed)
        return refreshed

    def _refresh_tokens(self, token_endpoint: str, refresh: str, existing: dict[str, Any]) -> dict[str, Any]:
        import requests

        response = requests.post(
            token_endpoint,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh,
                "client_id": XAI_CLIENT_ID,
            },
            timeout=30,
        )
        payload = _json_payload(response)
        if not response.ok:
            if response.status_code == 403:
                raise ProviderError(
                    OAUTH_TIER_WARNING,
                    code="oauth_tier_restricted",
                    status=403,
                )
            raise ProviderError(
                _error_message(payload, f"Grok token refresh failed with status {response.status_code}."),
                code="token_refresh_failed",
                status=response.status_code,
            )
        _validate_token_payload(payload, require_refresh=False)
        merged = dict(existing)
        merged.update(_auth_from_token_payload(payload, token_endpoint, fallback_refresh=refresh))
        if not payload.get("id_token") and existing.get("id_token"):
            merged["id_token"] = existing["id_token"]
        if not payload.get("token_type") and existing.get("token_type"):
            merged["token_type"] = existing["token_type"]
        return merged

    def models(self) -> list[str]:
        if not self.read_auth():
            return list(CURATED_MODELS)
        try:
            auth = self.ensure_fresh_auth()
        except Exception:
            return list(CURATED_MODELS)
        access = str(auth.get("access") or "")
        if not access:
            return list(CURATED_MODELS)

        base_url = safe_api_base_url(auth.get("base_url"))
        try:
            import requests

            response = requests.get(
                f"{base_url}/models",
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {access}",
                },
                timeout=30,
            )
            if not response.ok:
                return list(CURATED_MODELS)
            parsed = _models_from_payload(response.json())
            return parsed or list(CURATED_MODELS)
        except Exception:
            return list(CURATED_MODELS)

    def disconnect(self) -> dict[str, Any]:
        path = self.auth_path()
        existed = path.exists()
        try:
            path.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        return {
            "disconnected": existed,
            "removed_auth_files": [str(path)] if existed else [],
        }

    def api_key(self) -> str:
        return DUMMY_API_KEY

    def register_routes(self, app: Any) -> None:
        from plugins._oauth.helpers import routes

        route_defs = [
            ("/oauth/xai-grok/health", "oauth_xai_grok_health", routes.xai_grok_health, ["GET"]),
            (
                "/oauth/xai-grok/v1/models",
                "oauth_xai_grok_models",
                routes.xai_grok_models,
                ["GET", "OPTIONS"],
            ),
            (
                "/oauth/xai-grok/v1/chat/completions",
                "oauth_xai_grok_chat_completions",
                routes.xai_grok_chat_completions,
                ["POST", "OPTIONS"],
            ),
            (
                "/oauth/xai-grok/v1/responses",
                "oauth_xai_grok_responses",
                routes.xai_grok_responses,
                ["POST", "OPTIONS"],
            ),
        ]
        for rule, endpoint, view_func, methods in route_defs:
            if endpoint in app.view_functions:
                continue
            app.add_url_rule(rule, endpoint, view_func, methods=methods)


def _post_device_code(device_endpoint: str) -> dict[str, Any]:
    import requests

    response = requests.post(
        device_endpoint,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={"client_id": XAI_CLIENT_ID, "scope": XAI_SCOPE, "referrer": XAI_REFERRER},
        timeout=30,
    )
    payload = _json_payload(response)
    if not response.ok:
        if response.status_code == 403:
            raise ProviderError(OAUTH_TIER_WARNING, code="oauth_tier_restricted", status=403)
        raise ProviderError(
            _error_message(payload, f"Grok device-code request failed with status {response.status_code}."),
            code="device_code_failed",
            status=response.status_code,
        )
    return payload


def _post_device_poll(token_endpoint: str, device_code: str) -> dict[str, Any]:
    import requests

    _validate_xai_endpoint(token_endpoint, code="invalid_token_endpoint")
    response = requests.post(
        token_endpoint,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={
            "grant_type": XAI_DEVICE_GRANT,
            "device_code": device_code,
            "client_id": XAI_CLIENT_ID,
        },
        timeout=30,
    )
    payload = _json_payload(response)
    # A pending or declined authorization arrives as an OAuth error body on a 4xx status.
    if response.ok or payload.get("error"):
        return payload
    if response.status_code == 403:
        raise ProviderError(OAUTH_TIER_WARNING, code="oauth_tier_restricted", status=403)
    raise ProviderError(
        f"Grok device poll failed with status {response.status_code}.",
        code="device_poll_failed",
        status=response.status_code,
    )


def _poll_error(message: str, *, expired: bool = False) -> LoginPollResult:
    return LoginPollResult(ok=False, provider_id=XAI_GROK_PROVIDER_ID, expired=expired, error=message)


def _account_label(auth: dict[str, Any]) -> str:
    claims = _jwt_claims(str(auth.get("id_token") or ""))
    return str(claims.get("email") or ACCOUNT_LABEL)


def _auth_from_token_payload(
    payload: dict[str, Any],
    token_endpoint: str,
    *,
    fallback_refresh: str = "",
) -> dict[str, Any]:
    return {
        "provider": XAI_GROK_PROVIDER_ID,
        "type": "oauth",
        "access": str(payload.get("access_token") or ""),
        "refresh": str(payload.get("refresh_token") or fallback_refresh or ""),
        "expires": _expires_ms(payload),
        "id_token": str(payload.get("id_token") or ""),
        "token_type": str(payload.get("token_type") or "Bearer"),
        "token_endpoint": token_endpoint,
        "base_url": XAI_API_BASE,
    }


def _validate_token_payload(payload: dict[str, Any], *, require_refresh: bool) -> None:
    if not isinstance(payload, dict):
        raise ProviderError("Grok token endpoint returned a malformed response.", code="token_malformed", status=502)
    missing = []
    if not str(payload.get("access_token") or ""):
        missing.append("access_token")
    if require_refresh and not str(payload.get("refresh_token") or ""):
        missing.append("refresh_token")
    if missing:
        raise ProviderError(
            f"Grok token response is missing: {', '.join(missing)}",
            code="token_malformed",
            status=502,
        )


def safe_api_base_url(value: Any) -> str:
    text = str(value or "").strip().rstrip("/")
    if not text:
        return XAI_API_BASE
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and (host == "api.x.ai" or host.endswith(".api.x.ai")):
        return text
    return XAI_API_BASE


def _validate_xai_endpoint(value: str, *, code: str = "discovery_invalid_endpoint") -> None:
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host == "x.ai" or host.endswith(".x.ai")):
        raise ProviderError(
            "Grok sign-in returned an invalid OAuth endpoint.",
            code=code,
            status=502,
        )


def _as_positive_int(value: Any, default: int) -> int:
    parsed = _as_int(value, default)
    return parsed if parsed > 0 else default
