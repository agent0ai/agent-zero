from helpers import dotenv, runtime
import hashlib
import hmac


def get_credentials_hash():
    user = dotenv.get_dotenv_value(dotenv.KEY_AUTH_LOGIN)
    password = dotenv.get_dotenv_value(dotenv.KEY_AUTH_PASSWORD)
    # An empty AUTH_LOGIN turns sign-in off. A missing one beside a password means the
    # line was lost, so sign-in stays on instead of opening the UI to everyone.
    if user == "" or (user is None and not password):
        return None
    # Flask signs the session cookie but does not encrypt it, so this value is readable
    # by whoever holds the cookie. Keying it with the private instance id stops them
    # from guessing the password offline.
    key = runtime.get_persistent_id().encode()
    return hmac.new(key, f"{user}:{password}".encode(), hashlib.sha256).hexdigest()


def check_credentials(username: str, password: str) -> bool:
    expected = (
        dotenv.get_dotenv_value(dotenv.KEY_AUTH_LOGIN),
        dotenv.get_dotenv_value(dotenv.KEY_AUTH_PASSWORD),
    )
    # A list, not a generator: both are compared, so timing does not tell which one failed.
    matches = [
        value is not None and hmac.compare_digest(given.encode(), value.encode())
        for given, value in zip((username, password), expected)
    ]
    return all(matches)


def is_login_required():
    return get_credentials_hash() is not None
