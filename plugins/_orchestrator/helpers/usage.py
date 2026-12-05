"""Welcome-screen rows for the usage snapshot that Claude Code's own status line feeds.

A cached reading with a timestamp, written by the a0-harness collector. Never a live query.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

WINDOWS = (("five_hour", "Claude Code 5-hour"), ("seven_day", "Claude Code 7-day"))
NO_READING = "No reading yet. Open Claude Code once to refresh."
HAS_RESET = "Window has reset since the last reading"
STALE_AFTER = 24 * 3600


def _age(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h" if minutes < 48 * 60 else f"{minutes // 1440}d"


def usage_rows(snapshot: dict[str, Any] | None, now: float | None = None) -> list[dict[str, Any]]:
    """Apply the display rules to one snapshot; `None` means there is no reading."""
    now = time.time() if now is None else now
    windows = snapshot.get("windows") if isinstance(snapshot, dict) else None
    windows = windows if isinstance(windows, dict) else {}
    rows = []
    for key, title in WINDOWS:
        row: dict[str, Any] = {"key": f"claude-code-{key}", "title": title}
        window = windows.get(key)
        try:
            used, resets_at = float(window["used_percentage"]), float(window["resets_at"])
            captured_at = float(window.get("captured_at") or snapshot["captured_at"])
        except (KeyError, TypeError, ValueError):
            rows.append({**row, "message": NO_READING})
            continue
        if resets_at <= now:
            rows.append({**row, "message": HAS_RESET})
            continue
        age = now - captured_at
        stale = " · stale" if age > STALE_AFTER else ""
        rows.append({
            **row,
            "remaining_percent": round(max(0.0, min(100.0, 100 - used))),
            "reset_at": int(resets_at),
            "detail": f"Reported by Claude Code, as of {_age(age)} ago{stale}",
        })
    if all("message" in row and row["message"] == NO_READING for row in rows):
        return [{"key": "claude-code", "title": "Claude Code usage", "message": NO_READING}]
    return rows


def _host_execution_withdrawn() -> bool:
    try:
        from plugins._a0_connector.helpers.ws_runtime import launcher_gateway_status

        gateway = launcher_gateway_status().get("gateway")
    except Exception:
        return False
    if not isinstance(gateway, dict):
        return False
    scopes = gateway.get("scopes")
    return gateway.get("master_enabled") is False or not (isinstance(scopes, dict) and scopes.get("code_execution"))


def claude_usage_windows() -> list[dict[str, Any]]:
    """Rows for the welcome account card; empty when the widget does not apply."""
    from helpers import files
    from helpers.plugins import get_plugin_config

    config = (get_plugin_config("_orchestrator") or {}).get("claude") or {}
    if config.get("auth_mode") == "api_key":
        return []
    home = Path(files.get_abs_path("usr", ".a0-harness"))
    try:
        snapshot = json.loads((home / "usage" / "claude-code.json").read_text())
    except (OSError, ValueError):
        snapshot = None
    if snapshot is None and not (home / "statusline-backup.json").is_file():
        return []
    return usage_rows(None if _host_execution_withdrawn() else snapshot)
