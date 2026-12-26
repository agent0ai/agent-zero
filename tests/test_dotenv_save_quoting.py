"""save_dotenv_value must write values that python-dotenv reads back unchanged.

Values were written unquoted, so python-dotenv cut them at " #" and could not
parse a value starting with a quote: a UI password "hunter2 #1" was stored and
loaded as "hunter2".
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from helpers import dotenv  # noqa: E402


@pytest.fixture
def env_path(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("EXISTING_VALUE=kept\n", encoding="utf-8")
    monkeypatch.setattr(dotenv, "get_dotenv_file_path", lambda: str(path))
    monkeypatch.setattr(dotenv, "load_dotenv", lambda: None)
    return path


@pytest.mark.parametrize(
    "value",
    [
        "hunter2 #1",
        "#starts-with-hash",
        "no#space",
        " padded #1 ",
        "'leading single quote",
        '"wrapped in double quotes"',
        "'it''s' #1 \\",
        "back\\slash #1\\",
    ],
)
def test_save_dotenv_value_round_trips_special_values(env_path, value) -> None:
    dotenv.save_dotenv_value("AUTH_PASSWORD", value, reload_env=False)

    values = dotenv_values(str(env_path))
    assert values["AUTH_PASSWORD"] == value
    assert values["EXISTING_VALUE"] == "kept"


def test_save_dotenv_value_replaces_quoted_value(env_path) -> None:
    dotenv.save_dotenv_value("AUTH_PASSWORD", "first #1", reload_env=False)
    dotenv.save_dotenv_value("AUTH_PASSWORD", "second #2", reload_env=False)

    assert dotenv_values(str(env_path))["AUTH_PASSWORD"] == "second #2"
    assert env_path.read_text(encoding="utf-8").count("AUTH_PASSWORD=") == 1


def test_save_dotenv_value_keeps_plain_values_unquoted(env_path) -> None:
    dotenv.save_dotenv_value("API_KEY_OPENAI", "sk-abc_123.XYZ", reload_env=False)
    dotenv.save_dotenv_value("ALLOWED_ORIGINS", "*://localhost:*,http://a.example", reload_env=False)
    dotenv.save_dotenv_value("AUTH_LOGIN", "it's me", reload_env=False)

    text = env_path.read_text(encoding="utf-8")
    assert "API_KEY_OPENAI=sk-abc_123.XYZ\n" in text
    assert "ALLOWED_ORIGINS=*://localhost:*,http://a.example\n" in text
    assert "AUTH_LOGIN=it's me\n" in text
    assert dotenv_values(str(env_path))["AUTH_LOGIN"] == "it's me"
