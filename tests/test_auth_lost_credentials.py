"""A lost AUTH_LOGIN line must not turn sign-in off, and .env writes must not cut the file short."""

import hashlib
import os

import pytest

from helpers import dotenv, login


@pytest.mark.parametrize(("user", "password", "required"), [
    (None, "secret", True),     # AUTH_LOGIN line lost, password left: stay locked
    ("", "secret", False),      # username cleared in settings: sign-in off, as before
    (None, None, False),        # never configured
    ("admin", None, True),
    ("admin", "secret", True),
])
def test_login_required_survives_a_lost_login_line(monkeypatch, user, password, required):
    for key, value in ((dotenv.KEY_AUTH_LOGIN, user), (dotenv.KEY_AUTH_PASSWORD, password)):
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)

    assert login.is_login_required() is required
    if user and password:
        # Unchanged for complete credentials, so existing sessions stay signed in.
        assert login.get_credentials_hash() == hashlib.sha256(f"{user}:{password}".encode()).hexdigest()


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    monkeypatch.setattr(dotenv, "load_dotenv", lambda: None)
    # Until a test names its file, writes fail instead of reaching the real usr/.env.
    monkeypatch.setattr(dotenv, "get_dotenv_file_path", lambda: str(tmp_path / "missing" / ".env"))

    def use(path):
        monkeypatch.setattr(dotenv, "get_dotenv_file_path", lambda: str(path))
        return path

    return use


def test_save_updates_a_symlinked_env_at_its_target(tmp_path, env_file):
    target = tmp_path / "real.env"
    target.write_text("AUTH_LOGIN=admin\n", encoding="utf-8")
    (tmp_path / "usr").mkdir()
    link = tmp_path / "usr" / ".env"
    link.symlink_to(target)

    env_file(link)
    dotenv.save_dotenv_value("AUTH_PASSWORD", "secret", reload_env=False)

    assert link.is_symlink()
    assert "AUTH_LOGIN=admin" in target.read_text() and "AUTH_PASSWORD=secret" in target.read_text()


def test_save_keeps_the_file_mode(tmp_path, env_file):
    path = env_file(tmp_path / ".env")
    path.write_text("AUTH_LOGIN=admin\n", encoding="utf-8")
    path.chmod(0o640)

    dotenv.save_dotenv_value("AUTH_PASSWORD", "secret", reload_env=False)

    assert path.stat().st_mode & 0o777 == 0o640
    assert path.read_text() == "AUTH_LOGIN=admin\n\nAUTH_PASSWORD=secret\n"


def test_failed_write_leaves_the_file_whole(tmp_path, env_file, monkeypatch):
    path = env_file(tmp_path / ".env")
    path.write_text("AUTH_LOGIN=admin\nAUTH_PASSWORD=secret\n", encoding="utf-8")

    def disk_full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(dotenv.os, "replace", disk_full)
    with pytest.raises(OSError):
        dotenv.save_dotenv_value("AUTH_LOGIN", "someone-else", reload_env=False)

    assert path.read_text() == "AUTH_LOGIN=admin\nAUTH_PASSWORD=secret\n"
    assert os.listdir(tmp_path) == [".env"]
