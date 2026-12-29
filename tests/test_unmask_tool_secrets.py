"""Secret placeholders in tool arguments are resolved before the tool runs."""

import asyncio
from types import SimpleNamespace

import pytest

from extensions.python.tool_execute_before import _10_unmask_secrets as hook
from helpers import secrets


@pytest.fixture
def unmask(tmp_path, monkeypatch):
    path = tmp_path / "secrets.env"
    path.write_text("TOKEN=synthetic-token\nPASSWORD=synthetic-password\n")
    monkeypatch.setattr(hook, "get_secrets_manager", lambda context: secrets.SecretsManager(str(path)))
    extension = hook.UnmaskToolSecrets(agent=SimpleNamespace(context=None))

    def run(tool_args):
        asyncio.run(extension.execute(tool_args=tool_args))
        return tool_args

    return run


def test_placeholders_inside_nested_arguments_are_resolved(unmask):
    args = unmask({
        "url": "https://example.invalid/login",
        "headers": {"Authorization": "Bearer §§secret(TOKEN)"},
        "actions": [{"type": "fill", "text": "§§secret(PASSWORD)"}, ("press", "Enter")],
        "retries": 2,
    })

    assert args == {
        "url": "https://example.invalid/login",
        "headers": {"Authorization": "Bearer synthetic-token"},
        "actions": [{"type": "fill", "text": "synthetic-password"}, ("press", "Enter")],
        "retries": 2,
    }


@pytest.mark.parametrize("args", [
    {"text": "§§secret(TOKN)"},
    {"actions": [{"text": "§§secret(TOKN)"}]},
])
def test_an_unknown_secret_name_stops_the_tool_and_lists_the_known_ones(unmask, args):
    with pytest.raises(secrets.RepairableException, match="TOKEN"):
        unmask(args)
