from helpers import dotenv
import hashlib
import hmac


def get_credentials_hash():
    user = dotenv.get_dotenv_value(dotenv.KEY_AUTH_LOGIN)
    password = dotenv.get_dotenv_value(dotenv.KEY_AUTH_PASSWORD)
    if not user:
        return None
    return hashlib.sha256(f"{user}:{password}".encode()).hexdigest()


def get_session_token():
    """Return the value the login stores in the session.

    The credential hash is a password equivalent: an unsalted sha256 of
    "user:password". Flask signs the session cookie but does not encrypt it, so
    whatever the session holds is readable by anyone holding the cookie. A
    keyed derivation keeps the login provable without carrying the hash.
    """
    from flask import current_app

    credentials_hash = get_credentials_hash()
    if not credentials_hash:
        return None
    secret = current_app.secret_key or ""
    if isinstance(secret, bytes):
        secret = secret.decode()
    return hmac.new(secret.encode(), credentials_hash.encode(), hashlib.sha256).hexdigest()


def is_login_required():
    user = dotenv.get_dotenv_value(dotenv.KEY_AUTH_LOGIN)
    return bool(user)
