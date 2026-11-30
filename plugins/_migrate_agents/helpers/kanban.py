from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Lock

from helpers import cache
from plugins._migrate_agents.helpers.migration import KanbanBoard


CACHE_AREA = "migrate_agents_kanban(plugins)"


@dataclass(slots=True)
class KanbanPreview:
    token: str
    directory: TemporaryDirectory
    pending: list[tuple[str, Path]]
    imported: list[dict] = field(default_factory=list)
    lock: Lock = field(default_factory=Lock)


def stage_kanban(session_key: str, boards: list[KanbanBoard]) -> str:
    token = token_urlsafe(24)
    directory = TemporaryDirectory(prefix="hermes-kanban-preview-")
    pending = []
    try:
        for index, board in enumerate(boards):
            snapshot = Path(directory.name) / f"{index}.db"
            snapshot.write_bytes(board.snapshot)
            pending.append((board.title, snapshot))
        cache.add(CACHE_AREA, session_key, KanbanPreview(token, directory, pending))
    except Exception:
        directory.cleanup()
        raise
    return token


def get_kanban_preview(session_key: str, token: str | None) -> KanbanPreview:
    staged = cache.get(CACHE_AREA, session_key)
    if staged is None or staged.token != token:
        raise ValueError("This Kanban preview has expired. Review your selected export again.")
    return staged
