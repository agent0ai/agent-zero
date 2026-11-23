import os
import re
import threading
from typing import Any

from .files import get_abs_path
from dotenv import load_dotenv as _load_dotenv

KEY_AUTH_LOGIN = "AUTH_LOGIN"
KEY_AUTH_PASSWORD = "AUTH_PASSWORD"
KEY_RFC_PASSWORD = "RFC_PASSWORD"
KEY_ROOT_PASSWORD = "ROOT_PASSWORD"

# Writers read, edit and rewrite the whole file; unserialized, one drops another's new key.
_write_lock = threading.Lock()

def load_dotenv():
    _load_dotenv(get_dotenv_file_path(), override=True)


def get_dotenv_file_path():
    return get_abs_path("usr/.env")

def get_dotenv_value(key: str, default: Any = None):
    # load_dotenv()       
    return os.getenv(key, default)

def save_dotenv_value(key: str, value: str, reload_env: bool = True):
    if value is None:
        value = ""
    dotenv_path = get_dotenv_file_path()
    with _write_lock:
        if not os.path.isfile(dotenv_path):
            with open(dotenv_path, "w", encoding="utf-8") as f:
                f.write("")
        with open(dotenv_path, "r+", encoding="utf-8") as f:
            lines = f.readlines()
            found = False
            for i, line in enumerate(lines):
                if re.match(rf"^\s*{key}\s*=", line):
                    lines[i] = f"{key}={value}\n"
                    found = True
            if not found:
                lines.append(f"\n{key}={value}\n")
            f.seek(0)
            f.writelines(lines)
            f.truncate()
    # Import here because the secrets manager also reads dotenv configuration.
    from helpers.secrets import SecretsManager
    SecretsManager._invalidate_all_caches()
    if reload_env:
        load_dotenv()
