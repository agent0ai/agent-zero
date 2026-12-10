from helpers import dotenv
import hashlib


def get_credentials_hash():
    user = dotenv.get_dotenv_value(dotenv.KEY_AUTH_LOGIN)
    password = dotenv.get_dotenv_value(dotenv.KEY_AUTH_PASSWORD)
    # An empty AUTH_LOGIN turns sign-in off. A missing one beside a password means the
    # line was lost, so sign-in stays on instead of opening the UI to everyone.
    if user == "" or (user is None and not password):
        return None
    return hashlib.sha256(f"{user}:{password}".encode()).hexdigest()


def is_login_required():
    return get_credentials_hash() is not None
