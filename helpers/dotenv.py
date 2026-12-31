import contextlib
import os
import re
import tempfile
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

def _replace_file(path: str, text: str):
    """Swap in the whole new file, so a crash mid-write cannot leave it cut short."""
    fd, tmp_path = tempfile.mkstemp(prefix=".env.", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        # Keep the owner and mode, so a host user can still edit a bind-mounted file.
        info = os.stat(path)
        os.chmod(tmp_path, info.st_mode & 0o7777)
        with contextlib.suppress(PermissionError):
            os.chown(tmp_path, info.st_uid, info.st_gid)
        os.replace(tmp_path, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_path)


def _format_value(value: str) -> str:
    """Write a value so python-dotenv reads it back unchanged.

    Unquoted, python-dotenv cuts a value at " #" and reads a leading quote as
    the start of a quoted value, so such values are single-quoted with
    backslashes and single quotes escaped. Other values stay unquoted.
    """
    if "#" not in value and value.lstrip()[:1] not in ("'", '"'):
        return value
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def save_dotenv_value(key: str, value: str, reload_env: bool = True):
    if value is None:
        value = ""
    # A symlinked usr/.env is updated at its target, and stays a link.
    dotenv_path = os.path.realpath(get_dotenv_file_path())
    with _write_lock:
        if not os.path.isfile(dotenv_path):
            with open(dotenv_path, "w", encoding="utf-8") as f:
                f.write("")
        with open(dotenv_path, encoding="utf-8") as f:
            lines = f.readlines()
        found = False
        for i, line in enumerate(lines):
            if re.match(rf"^\s*{key}\s*=", line):
                lines[i] = f"{key}={_format_value(value)}\n"
                found = True
        if not found:
            lines.append(f"\n{key}={_format_value(value)}\n")
        _replace_file(dotenv_path, "".join(lines))
    # Import here because the secrets manager also reads dotenv configuration.
    from helpers.secrets import SecretsManager
    SecretsManager._invalidate_all_caches()
    if reload_env:
        load_dotenv()
