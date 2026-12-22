from __future__ import annotations

import re

import pytest

from helpers import secrets as secrets_module
from extensions.python.tool_execute_before._10_unmask_secrets import UnmaskToolSecrets


def _ph(key: str) -> str:
    # build the alias without a single contiguous literal in source
    return "\u00a7\u00a7" + "secret(" + key + ")"


def test_replace_placeholders_tolerates_unknown_keys_by_default(tmp_path):
    path = tmp_path / "secrets.env"
    path.write_text("KNOWN=value-123\n")
    manager = secrets_module.SecretsManager(str(path))

    text = "token=" + _ph("KNOWN") + " doc=" + _ph("NOT_A_REAL_KEY")
    assert manager.replace_placeholders(text) == "token=value-123 doc=" + _ph("NOT_A_REAL_KEY")


def test_replace_placeholders_strict_mode_still_raises(tmp_path):
    path = tmp_path / "secrets.env"
    path.write_text("KNOWN=value-123\n")
    manager = secrets_module.SecretsManager(str(path))

    with pytest.raises(secrets_module.RepairableException):
        manager.replace_placeholders(_ph("NOT_A_REAL_KEY"), strict=True)


def test_replace_placeholders_strict_mode_replaces_known_keys(tmp_path):
    path = tmp_path / "secrets.env"
    path.write_text("KNOWN=value-123\n")
    manager = secrets_module.SecretsManager(str(path))

    assert manager.replace_placeholders(_ph("KNOWN"), strict=True) == "value-123"


def test_unmask_extension_recurses_nested_tool_args():
    extension = UnmaskToolSecrets.__new__(UnmaskToolSecrets)
    manager = secrets_module.SecretsManager.__new__(secrets_module.SecretsManager)
    manager._cache = {"KNOWN": "resolved-secret", "PWD": "resolved-pass"}
    orig_load = manager.load_secrets
    manager.load_secrets = lambda: dict(manager._cache)

    tool_args = {
        "action": "type",
        "selector": "#email",
        "text": _ph("KNOWN"),
        "nested": {"deep": ["x " + _ph("PWD"), {"inner": _ph("UNKNOWN")}]},
        "untouched": 42,
    }
    extension._unmask_value(tool_args, manager)

    assert tool_args["text"] == "resolved-secret"
    assert tool_args["nested"]["deep"][0] == "x resolved-pass"
    assert tool_args["nested"]["deep"][1]["inner"] == _ph("UNKNOWN")
    assert tool_args["untouched"] == 42
    manager.load_secrets = orig_load
