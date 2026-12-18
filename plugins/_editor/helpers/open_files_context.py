from __future__ import annotations

from typing import Any

from plugins._editor.helpers import markdown_sessions


def build_context(context_id: str = "", max_items: int = 20) -> str:
    files = markdown_sessions.get_manager().list_open(context_id=context_id, limit=max_items)
    if not files:
        return ""
    return "\n".join(
        ["Open in the user's Editor; content omitted:"]
        + [format_open_file_line(item) for item in files]
    )


def format_open_file_line(item: dict[str, Any]) -> str:
    flags = [
        flag
        for flag, on in (
            ("active", item.get("active")),
            ("unsaved edits", item.get("dirty")),
            ("changed on disk", item.get("external_modified")),
        )
        if on
    ]
    path = item.get("path") or item.get("title", "Untitled")
    return f"- {path} ({', '.join(flags)})" if flags else f"- {path}"
