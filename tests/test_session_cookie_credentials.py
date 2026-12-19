import base64
import zlib

from flask import Flask, session

from helpers import dotenv, login


def _decode_cookie(cookie: str) -> str:
    # Flask signs the session cookie but does not encrypt it, so the payload is
    # plain base64+zlib. Anything in there is readable by whoever holds it.
    payload = cookie.split(".")[1]
    return zlib.decompress(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).decode()


def test_session_cookie_does_not_carry_the_credential_hash(monkeypatch):
    credentials = {dotenv.KEY_AUTH_LOGIN: "admin", dotenv.KEY_AUTH_PASSWORD: "hunter2"}

    def fake_get_dotenv_value(key, default=None):
        return credentials.get(key, default)

    monkeypatch.setattr(dotenv, "get_dotenv_value", fake_get_dotenv_value)

    app = Flask("test_session_cookie")
    app.secret_key = "test-secret"

    with app.test_request_context("/"):
        credentials_hash = login.get_credentials_hash()
        assert credentials_hash is not None
        token = login.get_session_token()
        assert token and token != credentials_hash
        session["authentication"] = token
        cookie = app.session_interface.get_signing_serializer(app).dumps(dict(session))

    payload = _decode_cookie(cookie)
    assert credentials_hash not in payload
    assert "hunter2" not in payload
