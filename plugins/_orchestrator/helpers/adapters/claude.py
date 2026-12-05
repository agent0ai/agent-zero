from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

from plugins._orchestrator.helpers.adapters.base import TerminalAgentAdapter


class ClaudeCodeAdapter(TerminalAgentAdapter):
    id = "claude"
    title = "Claude Code"
    binary = "claude"
    install_hint = "Install Claude Code yourself: https://code.claude.com/docs/en/setup"
    description = "Runs your own installed Claude Code in headless mode. Claude Code keeps its login, tools and billing."

    def auth_status(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        """Ask Claude Code for its own sign-in state; its credential stores are never opened."""
        disconnected = {"connected": False, "mode": "", "auth_path": ""}
        binary = shutil.which(self.resolve_binary(config))
        if not binary:
            return disconnected
        try:
            status = json.loads(
                subprocess.run(
                    [binary, "auth", "status", "--json"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                ).stdout
            )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {**disconnected, "error": f"Claude Code did not report its sign-in status: {exc}"}
        if not status.get("loggedIn"):
            return disconnected
        return {
            "connected": True,
            "mode": "external",
            "auth_path": f"Claude Code sign-in ({status.get('authMethod') or 'unknown method'})",
        }
