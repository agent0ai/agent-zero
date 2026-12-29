from __future__ import annotations

import base64
import errno
import hashlib
import http.cookiejar
import json
import os
import secrets
import stat
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Iterable, Iterator, Mapping
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

import requests

from helpers import files
from plugins._oauth.helpers.config import codex_config
from plugins._oauth.helpers.providers.base import ProviderError

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None


AUTH_FILENAME = "auth.json"
INSTALLATION_ID_FILENAME = "installation_id"
ACCESS_EXPIRY_MARGIN = timedelta(minutes=5)
REFRESH_INTERVAL = timedelta(minutes=55)
DEFAULT_CODEX_MODEL = "gpt-5.5"
CODEX_ORIGINATOR = "codex_cli_rs"
# Auto mode follows the npm release channel of the Codex CLI.
CODEX_LATEST_URL = "https://registry.npmjs.org/@openai/codex/latest"
CODEX_FALLBACK_VERSION = "0.177.4"
CODEX_VERSION_TTL_SECONDS = 3600
CLIENT_METADATA_INSTALLATION_ID = "x-codex-installation-id"
CLIENT_METADATA_WINDOW_ID = "x-codex-window-id"
CLIENT_METADATA_KEYS = (
    "slug",
    "id",
    "display_name",
    "description",
    "visibility",
    "supported_in_api",
    "default_reasoning_level",
    "supported_reasoning_levels",
    "additional_speed_tiers",
    "service_tiers",
    "context_window",
    "max_context_window",
    "priority",
)
OAUTH_ERROR_KEYS = ("error_description", "error")
RECONNECT_MESSAGE = "Your Codex session has expired or was revoked. Reconnect your account to continue."
DEVICE_CODE_TIMEOUT_SECONDS = 15 * 60
WINDOWS_LOCK_RETRY_SECONDS = 0.05
USAGE_ENDPOINT_PATHS = (
    "/backend-api/codex/usage",
    "/backend-api/wham/usage",
    "/api/codex/usage",
)
_AUTH_THREAD_LOCK = threading.RLock()
# keep-alive pool for upstream calls; cookies are not persisted, so requests keep their explicit shape
_UPSTREAM_SESSION = requests.Session()
_latest_codex_version = ("", float("-inf"))
_UPSTREAM_SESSION.cookies.set_policy(http.cookiejar.DefaultCookiePolicy(allowed_domains=[]))


@dataclass(frozen=True)
class PkcePair:
    verifier: str
    challenge: str


@dataclass(frozen=True)
class EffectiveAuth:
    access_token: str
    account_id: str
    id_token: str = ""
    refresh_token: str = ""
    source_path: str = ""
    last_refresh: str = ""
    reconnect_required: bool = False


def generate_pkce() -> PkcePair:
    verifier = _base64url(secrets.token_bytes(64))
    challenge = _base64url(hashlib.sha256(verifier.encode("utf-8")).digest())
    return PkcePair(verifier=verifier, challenge=challenge)


def generate_state() -> str:
    return _base64url(secrets.token_bytes(32))


def build_authorize_url(redirect_uri: str, state: str, pkce: PkcePair) -> str:
    cfg = codex_config()
    query = {
        "response_type": "code",
        "client_id": cfg["client_id"],
        "redirect_uri": redirect_uri,
        "scope": " ".join(cfg["scopes"]),
        "code_challenge": pkce.challenge,
        "code_challenge_method": "S256",
        "id_token_add_organizations": "true",
        "codex_cli_simplified_flow": "true",
        "state": state,
        "originator": "codex_cli_rs",
    }
    if cfg["forced_workspace_id"]:
        query["allowed_workspace_id"] = cfg["forced_workspace_id"]

    return f'{cfg["issuer"]}/oauth/authorize?{urlencode(query)}'


def exchange_code_for_tokens(
    code: str,
    redirect_uri: str,
    verifier: str,
) -> dict[str, str]:
    cfg = codex_config()
    response = requests.post(
        cfg["token_url"],
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": cfg["client_id"],
            "code_verifier": verifier,
        },
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(_token_error_message(response))

    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("OAuth token endpoint returned a malformed response.")

    tokens = {
        "id_token": str(payload.get("id_token") or ""),
        "access_token": str(payload.get("access_token") or ""),
        "refresh_token": str(payload.get("refresh_token") or ""),
    }
    missing = [key for key, value in tokens.items() if not value]
    if missing:
        raise RuntimeError(f"OAuth token response is missing: {', '.join(missing)}")

    return tokens


def obtain_api_key(id_token: str) -> str:
    cfg = codex_config()
    response = requests.post(
        cfg["token_url"],
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "client_id": cfg["client_id"],
            "requested_token": "openai-api-key",
            "subject_token": id_token,
            "subject_token_type": "urn:ietf:params:oauth:token-type:id_token",
        },
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"API-key token exchange failed with status {response.status_code}.")
    payload = response.json()
    if not isinstance(payload, dict) or not payload.get("access_token"):
        raise RuntimeError("API-key token exchange returned a malformed response.")
    return str(payload["access_token"])


def complete_login(code: str, redirect_uri: str, verifier: str) -> EffectiveAuth:
    tokens = exchange_code_for_tokens(code, redirect_uri, verifier)
    return persist_exchanged_tokens(tokens)


def persist_exchanged_tokens(tokens: dict[str, str]) -> EffectiveAuth:
    id_token = tokens["id_token"]
    account_id = derive_account_id(id_token)
    if not account_id:
        raise RuntimeError("OAuth ID token did not include a ChatGPT account id.")

    cfg = codex_config()
    if cfg["forced_workspace_id"] and account_id != cfg["forced_workspace_id"]:
        raise RuntimeError(
            f'Login is restricted to workspace id {cfg["forced_workspace_id"]}.'
        )

    try:
        api_key = obtain_api_key(id_token)
    except Exception:
        api_key = ""

    auth_data = {
        "auth_mode": "chatgpt",
        "OPENAI_API_KEY": api_key or None,
        "tokens": {
            "id_token": id_token,
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
            "account_id": account_id,
        },
        "last_refresh": utc_now_iso(),
    }
    path = resolve_auth_write_path()
    write_auth_file(path, auth_data)
    return load_auth(ensure_fresh=False)


def request_device_code() -> dict[str, Any]:
    cfg = codex_config()
    base_url = cfg["issuer"].rstrip("/")
    response = requests.post(
        f"{base_url}/api/accounts/deviceauth/usercode",
        headers={"Content-Type": "application/json"},
        json={"client_id": cfg["client_id"]},
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(_token_error_message(response))

    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Device authorization returned a malformed response.")

    device_auth_id = _string(payload.get("device_auth_id"))
    user_code = _string(payload.get("user_code") or payload.get("usercode"))
    if not device_auth_id or not user_code:
        raise RuntimeError("Device authorization response did not include a code.")

    interval = _safe_int(payload.get("interval"), 5)
    expires_at = _device_expires_at(payload.get("expires_at"))
    return {
        "device_auth_id": device_auth_id,
        "user_code": user_code,
        "interval": interval,
        "expires_at": expires_at,
        "verification_url": f"{base_url}/codex/device",
    }


def poll_device_authorization(device_auth_id: str, user_code: str) -> dict[str, Any]:
    cfg = codex_config()
    base_url = cfg["issuer"].rstrip("/")
    response = requests.post(
        f"{base_url}/api/accounts/deviceauth/token",
        headers={"Content-Type": "application/json"},
        json={"device_auth_id": device_auth_id, "user_code": user_code},
        timeout=30,
    )

    if response.status_code in {403, 404}:
        return {"completed": False}
    if not response.ok:
        raise RuntimeError(_token_error_message(response))

    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Device authorization token response was malformed.")
    authorization_code = _string(payload.get("authorization_code"))
    verifier = _string(payload.get("code_verifier"))
    if not authorization_code or not verifier:
        raise RuntimeError("Device authorization response was missing token exchange data.")

    tokens = exchange_code_for_tokens(
        authorization_code,
        f"{base_url}/deviceauth/callback",
        verifier,
    )
    auth = persist_exchanged_tokens(tokens)
    return {"completed": True, "account_id": auth.account_id}


def load_auth(*, ensure_fresh: bool = True) -> EffectiveAuth:
    path = resolve_auth_write_path()
    with _auth_file_lock(path):
        data = _read_auth_file_unlocked(path)
        tokens = data.get("tokens") if isinstance(data, dict) else {}
        tokens = tokens if isinstance(tokens, dict) else {}

        access_token = _string(tokens.get("access_token"))
        id_token = _string(tokens.get("id_token"))
        refresh_token = _string(tokens.get("refresh_token"))
        account_id = _string(tokens.get("account_id")) or derive_account_id(id_token)
        last_refresh = _string(data.get("last_refresh")) if isinstance(data, dict) else ""
        reconnect_required = bool(data.get("reconnect_required"))

        if ensure_fresh and reconnect_required:
            raise ProviderError(RECONNECT_MESSAGE, status=401, code="reconnect_required")

        if ensure_fresh and refresh_token and should_refresh(access_token, last_refresh):
            try:
                refreshed = refresh_tokens(refresh_token)
            except ProviderError as exc:
                if exc.code == "reconnect_required":
                    data["reconnect_required"] = True
                    _write_auth_file_unlocked(path, data)
                    _notify_reconnect_required()
                raise
            access_token = refreshed.get("access_token") or access_token
            id_token = refreshed.get("id_token") or id_token
            refresh_token = refreshed.get("refresh_token") or refresh_token
            account_id = derive_account_id(id_token) or account_id
            last_refresh = utc_now_iso()
            data["tokens"] = {
                "id_token": id_token,
                "access_token": access_token,
                "refresh_token": refresh_token,
                "account_id": account_id,
            }
            data["last_refresh"] = last_refresh
            _write_auth_file_unlocked(path, data)

        if not access_token:
            raise RuntimeError("Codex/ChatGPT account access token not found. Connect the account first.")
        if not account_id:
            raise RuntimeError("Codex/ChatGPT account id not found. Connect the account again.")

        return EffectiveAuth(
            access_token=access_token,
            account_id=account_id,
            id_token=id_token,
            refresh_token=refresh_token,
            source_path=str(path),
            last_refresh=last_refresh,
            reconnect_required=reconnect_required,
        )


def status() -> dict[str, Any]:
    try:
        path = resolve_auth_write_path()
    except Exception as exc:
        return {
            "connected": False,
            "auth_file_path": "",
            "discovered_auth_files": [],
            "message": str(exc),
        }
    existing = [str(path)] if path.is_file() else []
    result: dict[str, Any] = {
        "connected": False,
        "auth_file_path": str(path),
        "discovered_auth_files": existing,
    }
    try:
        auth = load_auth(ensure_fresh=False)
    except Exception as exc:
        result["message"] = str(exc)
        return result

    id_claims = parse_jwt_claims(auth.id_token)
    access_claims = parse_jwt_claims(auth.access_token)
    auth_claims = _auth_claims(id_claims)
    result.update(
        {
            "connected": True,
            "reconnect_required": auth.reconnect_required,
            "auth_file_path": auth.source_path,
            "account_id": auth.account_id,
            "email": id_claims.get("email")
            or _record(id_claims.get("https://api.openai.com/profile")).get("email"),
            "plan_type": auth_claims.get("chatgpt_plan_type"),
            "user_id": auth_claims.get("chatgpt_user_id") or auth_claims.get("user_id"),
            "access_expires_at": _jwt_expiration_iso(access_claims),
            "last_refresh": auth.last_refresh,
        }
    )
    try:
        result["usage"] = fetch_usage()
    except ProviderError as exc:
        result["reconnect_required"] = exc.code == "reconnect_required"
        result["usage"] = {"available": False, "error": str(exc)}
    except Exception as exc:
        result["usage"] = {"available": False, "error": str(exc)}
    return result


def disconnect_auth() -> dict[str, Any]:
    cleared_paths: list[str] = []
    removed_paths: list[str] = []
    preserved_paths: list[str] = []

    path = resolve_auth_write_path()
    with _auth_file_lock(path):
        if not path.is_file():
            return {
                "disconnected": False,
                "cleared_auth_files": [],
                "removed_auth_files": [],
                "preserved_auth_files": [],
            }
        data = _read_auth_file_unlocked(path)
        if not isinstance(data, dict) or not _contains_chatgpt_auth(data):
            return {
                "disconnected": False,
                "cleared_auth_files": [],
                "removed_auth_files": [],
                "preserved_auth_files": [],
            }

        cleaned = dict(data)
        cleaned.pop("tokens", None)
        cleaned.pop("last_refresh", None)
        cleaned.pop("reconnect_required", None)
        if _string(cleaned.get("auth_mode")).lower() == "chatgpt":
            cleaned.pop("auth_mode", None)

        cleared_paths.append(str(path))
        if _has_meaningful_auth_data(cleaned):
            _write_auth_file_unlocked(path, cleaned)
            preserved_paths.append(str(path))
        else:
            path.unlink(missing_ok=True)
            removed_paths.append(str(path))

    return {
        "disconnected": bool(cleared_paths),
        "cleared_auth_files": cleared_paths,
        "removed_auth_files": removed_paths,
        "preserved_auth_files": preserved_paths,
    }


def fetch_usage() -> dict[str, Any]:
    cfg = codex_config()
    auth = load_auth()
    errors: list[str] = []
    headers = {
        "Authorization": f"Bearer {auth.access_token}",
        "ChatGPT-Account-Id": auth.account_id,
        "Accept": "application/json",
        "User-Agent": "codex-cli",
    }

    for url in usage_endpoint_candidates(cfg["upstream_base_url"]):
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=max(5, min(cfg["request_timeout_seconds"], 30)),
            )
        except Exception as exc:
            errors.append(str(exc))
            continue

        if not response.ok:
            errors.append(upstream_error_message(response, "Failed to load Codex usage."))
            continue

        try:
            payload = response.json()
        except Exception:
            payload = {}
        usage = normalize_usage_payload(payload, response.headers)
        if usage["available"]:
            usage["endpoint_path"] = urlparse(url).path
            return usage
        errors.append("Usage endpoint returned no rate-limit data.")

    suffix = f" {' '.join(errors[-2:])}" if errors else ""
    raise RuntimeError(f"Failed to load Codex usage.{suffix}")


def usage_endpoint_candidates(upstream_base_url: str) -> list[str]:
    parsed = urlparse(upstream_base_url)
    if not parsed.scheme or not parsed.netloc:
        return []

    root = f"{parsed.scheme}://{parsed.netloc}"
    paths = list(USAGE_ENDPOINT_PATHS)
    upstream_path = parsed.path.rstrip("/")
    if upstream_path and upstream_path.endswith("/codex"):
        paths.insert(0, f"{upstream_path}/usage")

    result: list[str] = []
    seen: set[str] = set()
    for path in paths:
        url = urljoin(root.rstrip("/") + "/", path.lstrip("/"))
        if url in seen:
            continue
        seen.add(url)
        result.append(url)
    return result


def normalize_usage_payload(
    payload: Mapping[str, Any] | None,
    headers: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    body = payload if isinstance(payload, Mapping) else {}
    rate_limit = _record(body.get("rate_limit")) or _record(body.get("rateLimits"))
    header_usage = _normalize_usage_headers(headers or {})

    primary = (
        _normalize_usage_window(rate_limit.get("primary_window"))
        or _normalize_usage_window(rate_limit.get("primary"))
        or _normalize_usage_window(body.get("primary_window"))
        or header_usage.get("primary")
    )
    secondary = (
        _normalize_usage_window(rate_limit.get("secondary_window"))
        or _normalize_usage_window(rate_limit.get("secondary"))
        or _normalize_usage_window(body.get("secondary_window"))
        or header_usage.get("secondary")
    )
    code_review = _normalize_code_review_usage(body.get("code_review_rate_limit"))
    additional = _normalize_additional_rate_limits(rate_limit.get("additional_rate_limits"))
    credits = _normalize_credits(body.get("credits"))
    plan_type = (
        _string(body.get("plan_type"))
        or _string(body.get("planType"))
        or _string(header_usage.get("plan_type"))
    )

    return {
        "available": bool(primary or secondary or code_review or additional),
        "plan_type": plan_type,
        "primary": primary,
        "secondary": secondary,
        "code_review": code_review,
        "additional": additional,
        "credits": credits,
        "rate_limit_reached_type": _string(
            rate_limit.get("rate_limit_reached_type")
            or rate_limit.get("rateLimitReachedType")
            or body.get("rate_limit_reached_type")
            or body.get("rateLimitReachedType")
        ),
    }


def refresh_tokens(refresh_token: str) -> dict[str, str]:
    cfg = codex_config()
    response = requests.post(
        cfg["token_url"],
        headers={
            "Content-Type": "application/json",
            "User-Agent": resolve_agent_zero_user_agent(),
        },
        json={
            "client_id": cfg["client_id"],
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
        timeout=30,
    )
    if not response.ok:
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        error = payload.get("error") if isinstance(payload, dict) else None
        code = (error.get("code") or error.get("type")) if isinstance(error, dict) else error
        message = _token_error_message(response)
        if code in (
            "invalid_grant", "refresh_token_expired", "refresh_token_reused", "refresh_token_invalidated",
        ) or "invalid refresh token" in message.lower():
            raise ProviderError(RECONNECT_MESSAGE, status=401, code="reconnect_required")
        raise RuntimeError(message)

    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("OAuth refresh endpoint returned a malformed response.")

    return {
        "id_token": _string(payload.get("id_token")),
        "access_token": _string(payload.get("access_token")),
        "refresh_token": _string(payload.get("refresh_token")) or refresh_token,
    }


def _notify_reconnect_required() -> None:
    from helpers.notification import NotificationManager, NotificationPriority, NotificationType

    NotificationManager.send_notification(
        type=NotificationType.WARNING,
        priority=NotificationPriority.HIGH,
        title="Reconnect Codex",
        message=RECONNECT_MESSAGE + """
<div class="toast-action-row"><button type="button" class="button confirm"
@click.stop="(await import('/components/plugins/plugin-settings-store.js')).store.openConfig('_oauth'); $store.notificationStore.dismissToast('toast-oauth-codex-reconnect')">Open OAuth settings</button></div>""",
        display_time=0,
        id="oauth-codex-reconnect",
        group="oauth-codex-reconnect",
    )


def resolve_agent_zero_user_agent() -> str:
    try:
        from helpers import git

        version = git.get_version()
    except Exception:
        version = "unknown"
    return f"agent-zero/{version or 'unknown'}"


def should_refresh(access_token: str, last_refresh: str) -> bool:
    if not access_token:
        return True

    claims = parse_jwt_claims(access_token)
    exp = claims.get("exp")
    if isinstance(exp, (int, float)):
        expires_at = datetime.fromtimestamp(float(exp), tz=timezone.utc)
        if expires_at <= datetime.now(timezone.utc) + ACCESS_EXPIRY_MARGIN:
            return True

    refreshed_at = parse_iso(last_refresh)
    if refreshed_at is not None:
        return refreshed_at <= datetime.now(timezone.utc) - REFRESH_INTERVAL
    return False


def request_codex(
    path: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | str | None = None,
    stream: bool = False,
    params: dict[str, str] | None = None,
) -> requests.Response:
    cfg = codex_config()
    auth = load_auth()
    target = build_upstream_url(path, cfg["upstream_base_url"])
    request_headers = sanitize_forward_headers(headers or {})
    metadata = client_metadata_from_body(body) or build_client_metadata()
    request_headers.update(
        {
            "Authorization": f"Bearer {auth.access_token}",
            "chatgpt-account-id": auth.account_id,
            "OpenAI-Beta": "responses=experimental",
            "originator": CODEX_ORIGINATOR,
            CLIENT_METADATA_INSTALLATION_ID: metadata[CLIENT_METADATA_INSTALLATION_ID],
            CLIENT_METADATA_WINDOW_ID: metadata[CLIENT_METADATA_WINDOW_ID],
            "session-id": metadata["session_id"],
            "thread-id": metadata["thread_id"],
        }
    )
    client_version = resolve_codex_version()
    if client_version:
        request_headers["version"] = client_version

    return _UPSTREAM_SESSION.request(
        method,
        target,
        headers=request_headers,
        data=body,
        params=params,
        timeout=max(5, cfg["request_timeout_seconds"]),
        stream=stream,
    )


def fetch_model_catalog() -> list[dict[str, Any]]:
    cfg = codex_config()
    configured = cfg["models"]
    if configured:
        return [
            {"slug": model, "id": model, "display_name": model}
            for model in configured
        ]

    client_version = resolve_codex_version()
    params = {"client_version": client_version} if client_version else None
    response = request_codex(
        "/models",
        params=params,
    )
    if not response.ok:
        raise RuntimeError(upstream_error_message(response, "Failed to load Codex models."))

    payload = response.json()
    raw_models = payload.get("models") if isinstance(payload, dict) else None
    if raw_models is None and isinstance(payload, dict):
        raw_models = payload.get("data")
    if not isinstance(raw_models, list):
        raise RuntimeError("Codex returned a malformed models response.")

    catalog: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_models:
        if isinstance(item, dict):
            slug = _string(item.get("slug") or item.get("id"))
            model = {
                key: item[key]
                for key in CLIENT_METADATA_KEYS
                if key in item
            }
        else:
            slug = _string(item)
            model = {}
        if slug and slug not in seen:
            seen.add(slug)
            model["slug"] = slug
            model.setdefault("id", slug)
            model.setdefault("display_name", slug)
            catalog.append(model)
    if not catalog:
        raise RuntimeError("Codex returned an empty models list.")
    return catalog


def fetch_models() -> list[str]:
    return [model["slug"] for model in fetch_model_catalog()]


def prepare_responses_body(body: dict[str, Any], *, force_stream: bool) -> dict[str, Any]:
    normalized = dict(body)
    settings = codex_config()
    tools = normalized.get("tools")
    if isinstance(tools, list):
        normalized["tools"] = [
            {
                **tool,
                "strict": True,
                "parameters": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                    "additionalProperties": False,
                },
            }
            if isinstance(tool, dict)
            and tool.get("type") == "function"
            and tool.get("name") == "response"
            else tool
            for tool in tools
        ]
    reasoning_effort = normalized.pop("reasoning_effort", None)
    reasoning = normalized.get("reasoning")
    if isinstance(reasoning, dict):
        reasoning = dict(reasoning)
    elif "reasoning" not in normalized:
        reasoning = {}
        effort = reasoning_effort or settings.get("reasoning_effort", "high")
        if effort != "default":
            reasoning["effort"] = effort
    else:
        reasoning = None
    if reasoning is not None:
        summary = settings.get("reasoning_summary", "auto")
        if summary != "off":
            reasoning.setdefault("summary", summary)
        if reasoning:
            normalized["reasoning"] = reasoning
        else:
            normalized.pop("reasoning", None)

    verbosity = normalized.pop("verbosity", None) or settings.get(
        "text_verbosity", "medium"
    )
    text_config = normalized.get("text")
    if isinstance(text_config, dict):
        text_config = dict(text_config)
        if verbosity != "default":
            text_config.setdefault("verbosity", verbosity)
        normalized["text"] = text_config
    elif "text" not in normalized and verbosity != "default":
        normalized["text"] = {"verbosity": verbosity}
    input_value = normalized.get("input")
    if isinstance(input_value, str):
        normalized["input"] = (
            [{"role": "user", "content": input_value}] if input_value else []
        )
    elif not isinstance(input_value, list):
        normalized["input"] = []
    normalized.setdefault("instructions", "")
    normalized.setdefault("store", False)
    metadata = normalized.get("client_metadata")
    if isinstance(metadata, dict) and (session_id := _string(metadata.get("session_id"))):
        cache_key = session_id if len(session_id) <= 64 else hashlib.sha256(session_id.encode()).hexdigest()
        normalized.setdefault("prompt_cache_key", cache_key)
    normalized["client_metadata"] = merge_client_metadata(metadata)
    if force_stream:
        normalized["stream"] = True
    if isinstance(normalized.get("reasoning"), dict):
        include = normalized.get("include")
        values = list(include) if isinstance(include, list) else []
        if "reasoning.encrypted_content" not in values:
            values.append("reasoning.encrypted_content")
        normalized["include"] = values
    normalized.pop("max_output_tokens", None)
    return normalized


def build_client_metadata() -> dict[str, str]:
    request_id = f"agent-zero-{uuid.uuid4()}"
    return {
        CLIENT_METADATA_INSTALLATION_ID: resolve_installation_id(),
        "session_id": request_id,
        "thread_id": request_id,
        CLIENT_METADATA_WINDOW_ID: "agent-zero",
    }


def merge_client_metadata(value: Any) -> dict[str, str]:
    metadata = {
        str(key): str(item)
        for key, item in (value.items() if isinstance(value, dict) else [])
        if item is not None and str(item)
    }
    defaults = build_client_metadata()
    for key in ("session_id", "thread_id"):
        if key in metadata:
            defaults[key] = metadata[key]
    metadata.update(defaults)
    return metadata


def client_metadata_from_body(body: bytes | str | None) -> dict[str, str] | None:
    if body is None:
        return None
    try:
        text = body.decode("utf-8") if isinstance(body, bytes) else body
        payload = json.loads(text)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    metadata = payload.get("client_metadata")
    if not isinstance(metadata, dict):
        return None
    result = {
        str(key): str(value)
        for key, value in metadata.items()
        if value is not None and str(value)
    }
    required = {
        CLIENT_METADATA_INSTALLATION_ID,
        "session_id",
        "thread_id",
        CLIENT_METADATA_WINDOW_ID,
    }
    return result if required.issubset(result) else None


def collect_completed_response(response: requests.Response) -> dict[str, Any]:
    latest_response: dict[str, Any] | None = None
    latest_error: Any = None
    text_pieces: list[str] = []
    latest_usage: dict[str, Any] | None = None
    completed_items: dict[int, dict[str, Any]] = {}
    for event in iter_sse_events(response):
        data = event.get("data")
        if not data:
            continue
        try:
            parsed = json.loads(data)
        except json.JSONDecodeError:
            continue
        if not isinstance(parsed, dict):
            continue
        if event.get("event") == "error":
            latest_error = parsed
            continue
        text_pieces.extend(extract_sse_text_deltas(parsed, event.get("event", "")))
        if (parsed.get("type") or event.get("event")) == "response.output_item.done":
            output_index = parsed.get("output_index")
            item = parsed.get("item")
            if isinstance(output_index, int) and isinstance(item, dict):
                completed_items[output_index] = item
        usage = parsed.get("usage")
        if isinstance(usage, dict):
            latest_usage = usage
        candidate = parsed.get("response")
        if isinstance(candidate, dict):
            latest_response = candidate

    if (
        latest_response is not None
        and completed_items
        and not latest_response.get("output")
    ):
        latest_response = dict(latest_response)
        latest_response["output"] = [
            completed_items[index] for index in sorted(completed_items)
        ]

    if text_pieces:
        text = "".join(text_pieces)
        if latest_response is not None:
            completed = dict(latest_response)
            if not response_text(completed):
                completed["output_text"] = text
            return completed
        result: dict[str, Any] = {"output_text": "".join(text_pieces)}
        if latest_usage:
            result["usage"] = latest_usage
        return result
    if latest_response is not None:
        return latest_response
    suffix = f" Last error: {json.dumps(latest_error)}" if latest_error else ""
    raise RuntimeError(f"No completed response found in Codex SSE stream.{suffix}")


def iter_sse_events(response: requests.Response) -> Iterable[dict[str, str]]:
    buffer = ""
    for chunk in response.iter_content(chunk_size=8192, decode_unicode=True):
        if not chunk:
            continue
        if isinstance(chunk, bytes):
            chunk = chunk.decode(response.encoding or "utf-8", errors="replace")
        buffer += chunk
        while "\n\n" in buffer or "\r\n\r\n" in buffer:
            sep = "\r\n\r\n" if "\r\n\r\n" in buffer else "\n\n"
            block, buffer = buffer.split(sep, 1)
            event = parse_sse_block(block)
            if event:
                yield event
    event = parse_sse_block(buffer)
    if event:
        yield event


def parse_sse_block(block: str) -> dict[str, str]:
    event: dict[str, str] = {}
    data_lines: list[str] = []
    for line in block.splitlines():
        if line.startswith("event:"):
            event["event"] = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    if data_lines:
        event["data"] = "\n".join(data_lines)
    return event


def extract_sse_text_deltas(payload: dict[str, Any], event_type: str = "") -> list[str]:
    pieces: list[str] = []

    choices = payload.get("choices")
    if isinstance(choices, list):
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            delta = choice.get("delta")
            if isinstance(delta, dict):
                _append_text_value(pieces, delta.get("content"))
            elif isinstance(delta, str):
                pieces.append(delta)

            message = choice.get("message")
            if isinstance(message, dict):
                _append_text_value(pieces, message.get("content"))

    delta = payload.get("delta")
    if isinstance(delta, str):
        pieces.append(delta)
    elif isinstance(delta, dict):
        _append_text_value(pieces, delta.get("content"))
        _append_text_value(pieces, delta.get("text"))

    if (payload.get("type") or event_type) in {
        "response.output_text.delta",
        "response.text.delta",
    }:
        _append_text_value(pieces, payload.get("text"))

    return [piece for piece in pieces if piece]


def _append_text_value(pieces: list[str], value: Any) -> None:
    if isinstance(value, str):
        pieces.append(value)
        return
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                pieces.append(item)
            elif isinstance(item, dict):
                _append_text_value(pieces, item.get("text"))
                _append_text_value(pieces, item.get("content"))


def chat_messages_to_response_body(body: dict[str, Any]) -> dict[str, Any]:
    messages = body.get("messages")
    if not isinstance(messages, list):
        raise RuntimeError("`messages` must be an array.")
    if body.get("tools"):
        raise RuntimeError("Codex/ChatGPT account wrapper does not yet support tool calls.")

    instructions: list[str] = []
    response_input: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "user")
        content = message.get("content", "")
        if role in {"system", "developer"}:
            text = normalize_message_content(content)
            if text:
                instructions.append(text)
            continue
        response_input.append(
            {"role": role, "content": response_message_content(content)}
        )

    response_body: dict[str, Any] = {
        "model": body.get("model") or DEFAULT_CODEX_MODEL,
        "input": response_input,
        "instructions": "\n\n".join(instructions),
        "store": False,
    }
    for key in ("client_metadata", "prompt_cache_key"):
        if key in body:
            response_body[key] = body[key]
    if body.get("temperature") is not None:
        response_body["temperature"] = body["temperature"]
    if body.get("top_p") is not None:
        response_body["top_p"] = body["top_p"]
    if body.get("reasoning_effort") is not None:
        response_body["reasoning"] = {"effort": body["reasoning_effort"]}
    return response_body


def normalize_message_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    if content is None:
        return ""
    return str(content)


def response_message_content(content: Any) -> str | list[dict[str, Any]]:
    if not isinstance(content, list):
        return normalize_message_content(content)

    converted: list[dict[str, Any]] = []
    has_media = False
    for item in content:
        if isinstance(item, str):
            if item:
                converted.append({"type": "input_text", "text": item})
            continue
        if not isinstance(item, dict):
            continue

        item_type = str(item.get("type") or "").strip()
        if item_type == "text":
            text = item.get("text")
            if isinstance(text, str) and text:
                converted.append({"type": "input_text", "text": text})
            continue
        if item_type == "input_text":
            text = item.get("text")
            if isinstance(text, str) and text:
                converted.append({"type": "input_text", "text": text})
            continue
        if item_type == "image_url":
            image_url = item.get("image_url")
            url = ""
            detail = item.get("detail")
            if isinstance(image_url, dict):
                url = str(image_url.get("url") or "").strip()
                detail = image_url.get("detail", detail)
            elif isinstance(image_url, str):
                url = image_url.strip()
            if url:
                converted.append(
                    {
                        "type": "input_image",
                        "image_url": url,
                        "detail": str(detail or "auto"),
                    }
                )
                has_media = True
            continue
        if item_type == "input_image":
            image_url = item.get("image_url")
            file_id = item.get("file_id")
            image: dict[str, Any] = {"type": "input_image"}
            if isinstance(image_url, str) and image_url.strip():
                image["image_url"] = image_url.strip()
            if isinstance(file_id, str) and file_id.strip():
                image["file_id"] = file_id.strip()
            if "image_url" in image or "file_id" in image:
                image["detail"] = str(item.get("detail") or "auto")
                converted.append(image)
                has_media = True
            continue

        text = item.get("text")
        if isinstance(text, str) and text:
            converted.append({"type": "input_text", "text": text})
            continue
        nested_content = item.get("content")
        if isinstance(nested_content, str) and nested_content:
            converted.append({"type": "input_text", "text": nested_content})

    if has_media:
        return converted
    return "\n".join(
        part["text"]
        for part in converted
        if part.get("type") == "input_text" and isinstance(part.get("text"), str)
    )


def response_text(response: dict[str, Any]) -> str:
    value = response.get("output_text")
    if isinstance(value, str):
        return value

    pieces: list[str] = []
    output = response.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        text = block.get("text")
                        if isinstance(text, str):
                            pieces.append(text)
    return "".join(pieces)


def build_upstream_url(path: str, base_url: str) -> str:
    if path.startswith("http://") or path.startswith("https://"):
        parsed = urlparse(path)
        path = parsed.path
        if parsed.query:
            path = f"{path}?{parsed.query}"
    if path == "/v1":
        path = "/"
    elif path.startswith("/v1/"):
        path = path[3:]
    return urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))


def sanitize_forward_headers(headers: dict[str, str]) -> dict[str, str]:
    blocked = {
        "authorization",
        "chatgpt-account-id",
        "host",
        "openai-beta",
        "content-length",
        "connection",
    }
    return {
        key: value
        for key, value in headers.items()
        if key.lower() not in blocked and value is not None
    }


def response_headers(response: requests.Response) -> dict[str, str]:
    blocked = {
        "connection",
        "content-encoding",
        "content-length",
        "transfer-encoding",
    }
    return {
        key: value
        for key, value in response.headers.items()
        if key.lower() not in blocked
    }


def upstream_error_message(response: requests.Response, fallback: str) -> str:
    text = response.text
    if not text:
        return fallback
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return text
    if isinstance(payload, dict):
        detail = payload.get("detail")
        if isinstance(detail, str):
            return detail
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"]
        if isinstance(error, str):
            return error
    return text


def resolve_codex_version() -> str:
    configured = codex_config()["codex_version"]
    if configured:
        return configured
    global _latest_codex_version
    version, checked_at = _latest_codex_version
    if time.monotonic() - checked_at > CODEX_VERSION_TTL_SECONDS:
        try:
            response = requests.get(CODEX_LATEST_URL, timeout=3)
            version = _extract_semver(response.json().get("version", "")) or version
        except Exception:
            pass
        _latest_codex_version = (version or CODEX_FALLBACK_VERSION, time.monotonic())
    return _latest_codex_version[0]


def resolve_installation_id() -> str:
    for path in installation_id_candidates():
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if value:
            return value

    value = str(uuid.uuid4())
    path = plugin_installation_id_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return value


def installation_id_candidates() -> list[Path]:
    candidates = [plugin_installation_id_path()]
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        candidates.append(Path(codex_home).expanduser() / INSTALLATION_ID_FILENAME)
    candidates.append(Path.home() / ".codex" / INSTALLATION_ID_FILENAME)
    return candidates


def plugin_installation_id_path() -> Path:
    return Path(files.get_abs_path("usr", "plugins", "_oauth", "codex", INSTALLATION_ID_FILENAME))


def resolve_auth_file_candidates() -> list[Path]:
    return [resolve_auth_write_path()]


def resolve_auth_write_path() -> Path:
    explicit = codex_config()["auth_file_path"]
    path = (
        Path(explicit).expanduser()
        if explicit
        else Path(files.get_abs_path("usr", "plugins", "_oauth", "codex", AUTH_FILENAME))
    )
    return _validate_private_auth_path(path)


def read_auth_file() -> tuple[Path, dict[str, Any]]:
    path = resolve_auth_write_path()
    with _auth_file_lock(path):
        return path, _read_auth_file_unlocked(path)


def write_auth_file(path: Path, data: dict[str, Any]) -> None:
    with _auth_file_lock(path):
        _write_auth_file_unlocked(path, data)


@contextmanager
def _auth_file_lock(path: Path) -> Iterator[None]:
    lock_path = _auth_lock_path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _AUTH_THREAD_LOCK:
        with lock_path.open("a+b") as handle:
            _lock_file(handle)
            try:
                yield
            finally:
                _unlock_file(handle)


def _lock_file(handle: BinaryIO) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return
    if msvcrt is not None:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        while True:
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EDEADLK}:
                    raise
                time.sleep(WINDOWS_LOCK_RETRY_SECONDS)
                handle.seek(0)
    raise RuntimeError("This platform does not support locking the Agent Zero OAuth auth file.")


def _unlock_file(handle: BinaryIO) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _read_auth_file_unlocked(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:
        return {}


def _write_auth_file_unlocked(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp")
    try:
        try:
            descriptor = os.open(temporary_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EROFS}:
                raise
            _write_auth_file_in_place(path, data)
            return
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.replace(temporary_path, path)
        except OSError as exc:
            if exc.errno != errno.EBUSY:
                raise
            # Linux rejects replacement when a supported custom auth path is a file bind mount.
            _write_auth_file_in_place(path, data)
        try:
            path.chmod(0o600)
        except OSError:
            pass
    finally:
        temporary_path.unlink(missing_ok=True)


def _write_auth_file_in_place(path: Path, data: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _validate_private_auth_path(path: Path) -> Path:
    resolved_path = path.expanduser().resolve(strict=False)
    for candidate in _known_codex_auth_paths():
        if _path_key(resolved_path) == _path_key(candidate) or _same_existing_file(
            resolved_path, candidate
        ):
            raise _private_auth_path_error()
    try:
        if resolved_path.stat().st_nlink > 1:
            raise _private_auth_path_error()
    except FileNotFoundError:
        pass
    return resolved_path


def _private_auth_path_error() -> RuntimeError:
    return RuntimeError(
        "Agent Zero OAuth credentials must use an Agent Zero-owned auth file. "
        "Choose a private auth_file_path or leave it empty for the default private store."
    )


def _known_codex_auth_paths() -> list[Path]:
    candidates = [
        Path.home() / ".codex" / AUTH_FILENAME,
        Path.home() / ".chatgpt-local" / AUTH_FILENAME,
    ]
    for env_name in ("CODEX_HOME", "CHATGPT_LOCAL_HOME"):
        env_home = os.getenv(env_name)
        if env_home:
            candidates.append(Path(env_home).expanduser() / AUTH_FILENAME)
    return _unique_paths(candidates)


def _path_key(path: Path) -> str:
    return os.path.normcase(str(path.expanduser().resolve(strict=False)))


def _same_existing_file(path: Path, candidate: Path) -> bool:
    try:
        return path.samefile(candidate)
    except OSError:
        return False


def _auth_lock_path(path: Path) -> Path:
    digest = hashlib.sha256(_path_key(path).encode("utf-8")).hexdigest()
    return Path(files.get_abs_path("usr", "plugins", "_oauth", "codex", "locks", f"{digest}.lock"))


def parse_jwt_claims(token: str) -> dict[str, Any]:
    if not token or token.count(".") != 2:
        return {}
    try:
        payload = token.split(".")[1]
        padding = "=" * ((4 - len(payload) % 4) % 4)
        decoded = base64.urlsafe_b64decode((payload + padding).encode("ascii"))
        value = json.loads(decoded)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def derive_account_id(id_token: str) -> str:
    return _string(_auth_claims(parse_jwt_claims(id_token)).get("chatgpt_account_id"))


def parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _auth_claims(claims: dict[str, Any]) -> dict[str, Any]:
    return _record(claims.get("https://api.openai.com/auth"))


def _record(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _string(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _jwt_expiration_iso(claims: dict[str, Any]) -> str:
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)):
        return ""
    return datetime.fromtimestamp(float(exp), tz=timezone.utc).isoformat()


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _token_error_message(response: requests.Response) -> str:
    try:
        payload = response.json()
    except Exception:
        payload = None
    if isinstance(payload, dict):
        for key in OAUTH_ERROR_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"]
        if isinstance(error, str):
            return error
    return f"OAuth token endpoint returned status {response.status_code}: {response.text}"


def _extract_semver(value: str) -> str:
    import re

    match = re.search(r"\b\d+\.\d+\.\d+\b", value or "")
    return match.group(0) if match else ""


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _device_expires_at(value: Any) -> float:
    if isinstance(value, str):
        parsed = parse_iso(value)
        if parsed is not None:
            return parsed.timestamp()
    return time.time() + DEVICE_CODE_TIMEOUT_SECONDS


def _unique_paths(paths: list[Path]) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
    return result


def _contains_chatgpt_auth(data: dict[str, Any]) -> bool:
    tokens = _record(data.get("tokens"))
    if _string(data.get("auth_mode")).lower() == "chatgpt":
        return True
    return any(
        _string(tokens.get(key))
        for key in ("access_token", "refresh_token", "id_token", "account_id")
    )


def _has_meaningful_auth_data(data: dict[str, Any]) -> bool:
    for value in data.values():
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, (dict, list, tuple, set)) and not value:
            continue
        return True
    return False


def _normalize_usage_headers(headers: Mapping[str, Any]) -> dict[str, Any]:
    lowered = {str(key).lower(): value for key, value in headers.items()}
    primary = _normalize_usage_window(
        {
            "used_percent": lowered.get("x-codex-primary-used-percent"),
            "window_minutes": lowered.get("x-codex-primary-window-minutes"),
            "reset_at": lowered.get("x-codex-primary-resets-at")
            or lowered.get("x-codex-primary-reset-at"),
        }
    )
    secondary = _normalize_usage_window(
        {
            "used_percent": lowered.get("x-codex-secondary-used-percent"),
            "window_minutes": lowered.get("x-codex-secondary-window-minutes"),
            "reset_at": lowered.get("x-codex-secondary-resets-at")
            or lowered.get("x-codex-secondary-reset-at"),
        }
    )
    return {
        "primary": primary,
        "secondary": secondary,
        "plan_type": _string(lowered.get("x-codex-plan-type")),
    }


def _normalize_code_review_usage(value: Any) -> dict[str, Any] | None:
    data = _record(value)
    if not data:
        return None
    window = (
        _normalize_usage_window(data.get("primary_window"))
        or _normalize_usage_window(data.get("primary"))
        or _normalize_usage_window(data)
    )
    if window:
        window["name"] = _string(data.get("name")) or "Code review"
    return window


def _normalize_additional_rate_limits(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, Any]] = []
    for item in value:
        data = _record(item)
        if not data:
            continue
        window = (
            _normalize_usage_window(data.get("primary_window"))
            or _normalize_usage_window(data.get("primary"))
            or _normalize_usage_window(data)
        )
        if not window:
            continue
        name = (
            _string(data.get("name"))
            or _string(data.get("model"))
            or _string(data.get("limit_name"))
            or _string(data.get("limitName"))
            or _string(data.get("id"))
        )
        if name:
            window["name"] = name
        result.append(window)
    return result


def _normalize_usage_window(value: Any) -> dict[str, Any] | None:
    data = _record(value)
    used_percent = _number(
        _first_present(
            data.get("used_percent"),
            data.get("usedPercent"),
            data.get("utilization"),
            data.get("usage_percent"),
        )
    )
    if used_percent is None:
        return None

    window_seconds = _number(
        _first_present(
            data.get("limit_window_seconds"),
            data.get("window_seconds"),
            data.get("windowSeconds"),
            data.get("windowDurationSeconds"),
        )
    )
    window_minutes = _number(
        _first_present(
            data.get("window_minutes"),
            data.get("windowMinutes"),
            data.get("windowDurationMins"),
        )
    )
    if window_seconds is None and window_minutes is not None:
        window_seconds = window_minutes * 60
    if window_minutes is None and window_seconds is not None:
        window_minutes = window_seconds / 60

    reset_at = _epoch_seconds(
        _first_present(
            data.get("reset_at"),
            data.get("resets_at"),
            data.get("resetsAt"),
            data.get("resetAt"),
        )
    )
    used = max(0.0, min(100.0, used_percent))
    return {
        "used_percent": _clean_number(used),
        "remaining_percent": _clean_number(max(0.0, 100.0 - used)),
        "reset_at": reset_at,
        "resets_at_iso": _epoch_iso(reset_at),
        "window_seconds": _clean_number(window_seconds) if window_seconds is not None else None,
        "window_minutes": _clean_number(window_minutes) if window_minutes is not None else None,
        "label": _usage_window_label(window_seconds, window_minutes),
    }


def _normalize_credits(value: Any) -> dict[str, Any] | None:
    data = _record(value)
    if not data:
        return None
    balance = _number(data.get("balance"))
    return {
        "has_credits": bool(data.get("has_credits") or data.get("hasCredits")),
        "unlimited": bool(data.get("unlimited")),
        "balance": _clean_number(balance) if balance is not None else None,
    }


def _usage_window_label(seconds: float | None, minutes: float | None) -> str:
    if seconds is None and minutes is not None:
        seconds = minutes * 60
    if seconds is None:
        return ""
    if 17_940 <= seconds <= 18_060:
        return "5h"
    if 604_000 <= seconds <= 605_000:
        return "7d"
    if seconds >= 86_400 and seconds % 86_400 == 0:
        return f"{int(seconds // 86_400)}d"
    if seconds >= 3_600 and seconds % 3_600 == 0:
        return f"{int(seconds // 3_600)}h"
    if seconds >= 60 and seconds % 60 == 0:
        return f"{int(seconds // 60)}m"
    return ""


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().rstrip("%")
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _first_present(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and value == "":
            continue
        return value
    return None


def _epoch_seconds(value: Any) -> float | None:
    number = _number(value)
    if number is None or number <= 0:
        return None
    if number > 1_000_000_000_000:
        number = number / 1000
    return number


def _epoch_iso(value: float | None) -> str:
    if value is None:
        return ""
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
    except (OSError, ValueError):
        return ""


def _clean_number(value: float | None) -> int | float | None:
    if value is None:
        return None
    if float(value).is_integer():
        return int(value)
    return round(float(value), 2)
