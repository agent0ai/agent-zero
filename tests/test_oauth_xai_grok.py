from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plugins._oauth.helpers.providers.base import ProviderError, XAI_GROK_PROVIDER_ID
from plugins._oauth.helpers.providers import xai_grok as xai
from plugins._oauth.helpers.state import get_device_attempt, pop_device_attempt, put_device_attempt


TOKEN_ENDPOINT = "https://auth.x.ai/oauth2/token"


def _discovery() -> dict[str, str]:
    return {
        "device_authorization_endpoint": "https://auth.x.ai/oauth2/device/code",
        "token_endpoint": TOKEN_ENDPOINT,
    }


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.ok = 200 <= status_code < 300

    def json(self):
        return self._payload


def _fake_requests(monkeypatch, response, calls=None):
    class FakeRequests:
        @staticmethod
        def post(url, headers, data, timeout):
            if calls is not None:
                calls.append((url, data))
            return response

    monkeypatch.setitem(sys.modules, "requests", FakeRequests)


def _id_token(claims: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(claims).encode("utf-8")).decode("ascii").rstrip("=")
    return f"header.{body}.signature"


def _device_attempt(attempt_id: str, token_endpoint: str = TOKEN_ENDPOINT):
    return put_device_attempt(
        attempt_id,
        "device-code-1",
        "BERT-XS3Z",
        5,
        time.time() + 600,
        provider_id=XAI_GROK_PROVIDER_ID,
        extra={"token_endpoint": token_endpoint},
    )


def test_start_login_requests_device_code_without_network(monkeypatch):
    provider = xai.XaiGrokOAuthProvider()
    calls = []
    monkeypatch.setattr(provider, "discovery", _discovery)
    _fake_requests(
        monkeypatch,
        FakeResponse(
            {
                "device_code": "device-code-1",
                "user_code": "BERT-XS3Z",
                "verification_uri": "https://accounts.x.ai/oauth2/device",
                "verification_uri_complete": "https://accounts.x.ai/oauth2/device?user_code=BERT-XS3Z",
                "expires_in": 1800,
                "interval": 5,
            }
        ),
        calls,
    )

    result = provider.start_login({})

    try:
        assert result.ok is True
        assert result.provider_id == XAI_GROK_PROVIDER_ID
        assert result.flow == "device_code"
        assert result.user_code == "BERT-XS3Z"
        assert result.verification_url == "https://accounts.x.ai/oauth2/device?user_code=BERT-XS3Z"
        assert result.interval == 5
        assert calls == [
            (
                "https://auth.x.ai/oauth2/device/code",
                {"client_id": xai.XAI_CLIENT_ID, "scope": xai.XAI_SCOPE, "referrer": "agent-zero"},
            )
        ]
        attempt = get_device_attempt(result.attempt_id)
        assert attempt.device_auth_id == "device-code-1"
        assert attempt.extra == {"token_endpoint": TOKEN_ENDPOINT}
    finally:
        pop_device_attempt(result.attempt_id)


def test_start_login_rejects_verification_url_outside_x_ai(monkeypatch):
    provider = xai.XaiGrokOAuthProvider()
    monkeypatch.setattr(provider, "discovery", _discovery)
    _fake_requests(
        monkeypatch,
        FakeResponse(
            {
                "device_code": "device-code-1",
                "user_code": "BERT-XS3Z",
                "verification_uri": "https://evil.example/device",
            }
        ),
    )

    result = provider.start_login({})

    assert result.ok is False
    assert result.verification_url == ""
    assert "invalid OAuth endpoint" in result.error


@pytest.mark.parametrize(("error", "interval"), [("authorization_pending", 5), ("slow_down", 10)])
def test_poll_login_waits_and_honors_slow_down(monkeypatch, error, interval):
    provider = xai.XaiGrokOAuthProvider()
    _device_attempt("attempt-wait")
    _fake_requests(monkeypatch, FakeResponse({"error": error}, status_code=400))

    try:
        result = provider.poll_login({"attempt_id": "attempt-wait"})

        assert result.ok is True
        assert result.completed is False
        assert result.interval == interval
        assert get_device_attempt("attempt-wait").interval == interval
    finally:
        pop_device_attempt("attempt-wait")


def test_poll_login_stores_tokens_and_labels_account_by_email(tmp_path, monkeypatch):
    provider = xai.XaiGrokOAuthProvider()
    auth_path = tmp_path / "auth.json"
    calls = []
    _device_attempt("attempt-done")
    monkeypatch.setattr(provider, "auth_path", lambda: auth_path)
    _fake_requests(
        monkeypatch,
        FakeResponse(
            {
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "expires_in": 3600,
                "id_token": _id_token({"email": "user@example.com"}),
                "token_type": "Bearer",
            }
        ),
        calls,
    )

    result = provider.poll_login({"attempt_id": "attempt-done"})

    assert result.ok is True
    assert result.completed is True
    assert result.account_label == "user@example.com"
    assert calls == [
        (
            TOKEN_ENDPOINT,
            {
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": "device-code-1",
                "client_id": xai.XAI_CLIENT_ID,
            },
        )
    ]
    saved = json.loads(auth_path.read_text(encoding="utf-8"))
    assert saved["provider"] == XAI_GROK_PROVIDER_ID
    assert saved["access"] == "access-token"
    assert saved["refresh"] == "refresh-token"
    assert saved["token_endpoint"] == TOKEN_ENDPOINT
    assert saved["base_url"] == "https://api.x.ai/v1"
    assert get_device_attempt("attempt-done") is None
    assert provider.status()["account_label"] == "user@example.com"


def test_poll_login_does_not_send_device_code_to_malicious_token_endpoint(monkeypatch):
    provider = xai.XaiGrokOAuthProvider()
    calls = []
    _device_attempt("attempt-evil", "https://evil.example/oauth2/token")
    _fake_requests(monkeypatch, FakeResponse({"access_token": "x", "refresh_token": "y"}), calls)

    try:
        result = provider.poll_login({"attempt_id": "attempt-evil"})

        assert result.ok is False
        assert "invalid OAuth endpoint" in result.error
        assert calls == []
    finally:
        pop_device_attempt("attempt-evil")


def test_poll_login_http_403_explains_tier_restriction(monkeypatch):
    provider = xai.XaiGrokOAuthProvider()
    _device_attempt("attempt-denied")
    _fake_requests(monkeypatch, FakeResponse({}, status_code=403))

    try:
        result = provider.poll_login({"attempt_id": "attempt-denied"})

        assert result.ok is False
        assert "X Subscription tier" in result.error
        assert "API-key `xai` provider" in result.error
    finally:
        pop_device_attempt("attempt-denied")


def test_poll_login_reports_expired_attempt():
    result = xai.XaiGrokOAuthProvider().poll_login({"attempt_id": "missing"})

    assert result.ok is False
    assert result.expired is True


def test_callbacks_report_device_code_sign_in():
    provider = xai.XaiGrokOAuthProvider()

    assert provider.manual_callback({"callback": "code=abc"}).error == "Grok uses device-code sign-in."
    assert provider.complete_callback({"code": "abc"}).error == "Grok uses device-code sign-in."
    assert provider.metadata().supports_manual_callback is False


def test_models_returns_curated_list_without_network(monkeypatch):
    provider = xai.XaiGrokOAuthProvider()
    monkeypatch.setattr(provider, "read_auth", lambda: {})

    models = provider.models()

    assert models[:2] == ["grok-4.7", "grok-build-0.1"]
    assert "grok-code-fast-1" not in models
    assert provider.metadata().default_model == "grok-4.7"


def test_refresh_403_preserves_oauth_tier_guidance(monkeypatch):
    class FakeResponse:
        ok = False
        status_code = 403

        def json(self):
            return {"error": "forbidden"}

    class FakeRequests:
        @staticmethod
        def post(*args, **kwargs):
            return FakeResponse()

    monkeypatch.setitem(sys.modules, "requests", FakeRequests)

    provider = xai.XaiGrokOAuthProvider()
    monkeypatch.setattr(
        provider,
        "read_auth",
        lambda: {
            "access": "expired-access-token",
            "refresh": "refresh-token",
            "expires": 1,
            "token_endpoint": TOKEN_ENDPOINT,
        },
    )

    with pytest.raises(ProviderError) as exc_info:
        provider.ensure_fresh_auth()

    assert exc_info.value.status == 403
    assert exc_info.value.code == "oauth_tier_restricted"
    assert "X Subscription tier" in str(exc_info.value)
    assert "API-key `xai` provider" in str(exc_info.value)


def test_ensure_fresh_auth_rejects_malicious_stored_token_endpoint(monkeypatch):
    calls = []

    class FakeRequests:
        @staticmethod
        def post(*args, **kwargs):
            calls.append((args, kwargs))
            raise AssertionError("malicious token endpoint must not be called")

    monkeypatch.setitem(sys.modules, "requests", FakeRequests)

    provider = xai.XaiGrokOAuthProvider()
    monkeypatch.setattr(
        provider,
        "read_auth",
        lambda: {
            "access": "expired-access-token",
            "refresh": "refresh-token",
            "expires": 1,
            "token_endpoint": "https://evil.example/oauth/token",
        },
    )

    with pytest.raises(ProviderError) as exc_info:
        provider.ensure_fresh_auth()

    assert exc_info.value.code == "invalid_token_endpoint"
    assert calls == []


def test_models_does_not_send_bearer_token_to_malicious_base_url(monkeypatch):
    calls = []

    class FakeResponse:
        ok = True

        def json(self):
            return {"data": [{"id": "safe-model"}]}

    class FakeRequests:
        @staticmethod
        def get(url, headers, timeout):
            calls.append((url, headers, timeout))
            return FakeResponse()

    monkeypatch.setitem(sys.modules, "requests", FakeRequests)

    provider = xai.XaiGrokOAuthProvider()
    monkeypatch.setattr(
        provider,
        "read_auth",
        lambda: {
            "access": "access-token",
            "refresh": "refresh-token",
            "expires": int(time.time() * 1000) + 3_600_000,
            "base_url": "https://evil.example/v1",
        },
    )

    assert provider.models() == ["safe-model"]
    assert calls == [
        (
            "https://api.x.ai/v1/models",
            {"Accept": "application/json", "Authorization": "Bearer access-token"},
            30,
        )
    ]
