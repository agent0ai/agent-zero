from __future__ import annotations

import math
import threading
import time
from datetime import datetime, timezone

from agent import AgentContext, AgentContextType
from helpers import kvp, persist_chat, projects
from helpers.task_scheduler import TaskScheduler
from plugins._sidebar_folders.api.move_chat import chat_family, parent_id

STORE_KEY = "plugin_sidebar_archive"
ALLOWED_IDLE_DAYS = (10, 30)
MAX_ID_LEN = 512
MAX_BULK_IDS = 10000
_lock = threading.RLock()


class ArchiveValidationError(ValueError):
    """Raised on invalid input arguments (HTTP 400)."""


class ArchiveNotFoundError(LookupError):
    """Raised when a target chat context does not exist (HTTP 404)."""


class ArchiveConflictError(RuntimeError):
    """Raised when a chat family cannot be archived due to state/type (HTTP 409)."""


def _require_context_id(context_id: object) -> str:
    if not isinstance(context_id, str) or not context_id.strip() or len(context_id) > MAX_ID_LEN:
        raise ArchiveValidationError("Invalid context_id")
    return context_id


def _normalize(saved: object) -> dict[str, float]:
    if not isinstance(saved, dict):
        return {}
    raw = saved.get("archived")
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, float] = {}
    for chat_id, ts in raw.items():
        if not isinstance(chat_id, str) or not chat_id.strip() or len(chat_id) > MAX_ID_LEN:
            continue
        try:
            clean_ts = float(ts)
        except (TypeError, ValueError):
            continue
        if math.isfinite(clean_ts) and clean_ts > 0:
            cleaned[chat_id] = clean_ts
    return cleaned


def _save_archived(archived: dict[str, float]) -> None:
    kvp.set_persistent(STORE_KEY, {"archived": dict(archived)})


def _prune_stale(archived: dict[str, float]) -> tuple[dict[str, float], bool]:
    """Prune archived IDs absent from both memory and disk, without wiping on cold boot or partial loads."""
    all_contexts = AgentContext.all()
    if not all_contexts or not archived:
        return archived, False
    live_ids = {ctx.id for ctx in all_contexts}
    pruned = {
        cid: ts
        for cid, ts in archived.items()
        if cid in live_ids or persist_chat.chat_file_exists(cid)
    }
    changed = len(pruned) != len(archived)
    if changed:
        _save_archived(pruned)
    return pruned, changed


def _build_family_index(all_contexts: list) -> tuple[dict[str, object], dict[object, list]]:
    by_id = {item.id: item for item in all_contexts}
    children: dict[object, list] = {}
    for item in all_contexts:
        children.setdefault(parent_id(item), []).append(item)
    return by_id, children


def _family_from_index(context, by_id: dict[str, object], children: dict[object, list]) -> list:
    seen = set()
    while parent_id(context) in by_id:
        if context.id in seen:
            raise ValueError("Invalid chat parent cycle")
        seen.add(context.id)
        context = by_id[parent_id(context)]
    family = [context]
    seen = {context.id}
    for item in family:
        for child in children.get(item.id, []):
            if child.id not in seen:
                seen.add(child.id)
                family.append(child)
    return family


def _family_block_reason(family: list, scheduler) -> str | None:
    if family[0].type != AgentContextType.USER or any(
        scheduler.get_task_by_uuid(item.id) for item in family
    ):
        return "Scheduled tasks cannot be archived"
    if any(item.is_running() for item in family):
        return "Stop the chat and its parallel calls before archiving it"
    return None


def _unpin_chats(chat_ids: list[str]) -> list[str]:
    if not chat_ids:
        return []
    try:
        from plugins._pin_to_top.helpers import pins as pin_helpers
    except ImportError:
        return []

    unpinned: list[str] = []
    with pin_helpers._lock:
        saved = pin_helpers.kvp.get_persistent(pin_helpers.STORE_KEY, {})
        pins = pin_helpers._normalize(saved)
        chat_pins = pins["chat"]
        for cid in chat_ids:
            if cid in chat_pins:
                del chat_pins[cid]
                unpinned.append(cid)
        if unpinned:
            pin_helpers.kvp.set_persistent(
                pin_helpers.STORE_KEY, {**pins, "no_project_pin_initialized": True}
            )
    return unpinned


def _to_timestamp(value: object) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            return 0.0
    return 0.0


def _member_activity_timestamp(ctx) -> float:
    last_ts = _to_timestamp(getattr(ctx, "last_message", None))
    if last_ts > 0:
        return last_ts
    return _to_timestamp(getattr(ctx, "created_at", None))


def _context_project_name(ctx) -> str:
    proj = ctx.get_data(projects.CONTEXT_DATA_KEY_PROJECT)
    if isinstance(proj, str):
        return proj
    out_proj = ctx.get_output_data(projects.CONTEXT_DATA_KEY_PROJECT)
    if isinstance(out_proj, dict) and isinstance(out_proj.get("name"), str):
        return out_proj["name"]
    return ""


def get_archived(*, prune: bool = True) -> dict[str, float]:
    """Return the persisted archived chat map {chat_id: unix_timestamp}."""
    with _lock:
        archived = _normalize(kvp.get_persistent(STORE_KEY, {}))
        if prune:
            archived, _ = _prune_stale(archived)
        return dict(archived)


def archive_chat(context_id: str) -> dict:
    """Archive a single chat and its full family, auto-unpinning any pinned members."""
    cid = _require_context_id(context_id)
    with _lock:
        context = AgentContext.get(cid)
        if context is None:
            raise ArchiveNotFoundError("Chat not found")
        try:
            family = chat_family(context)
        except ValueError as exc:
            raise ArchiveValidationError("Invalid chat family") from exc

        reason = _family_block_reason(family, TaskScheduler.get())
        if reason is not None:
            raise ArchiveConflictError(reason)

        archived, _ = _prune_stale(_normalize(kvp.get_persistent(STORE_KEY, {})))
        now = time.time()
        archived_ids = [item.id for item in family]
        for member_id in archived_ids:
            archived[member_id] = now
        _save_archived(archived)
        unpinned_ids = _unpin_chats(archived_ids)
        return {
            "ok": True,
            "archived_ids": archived_ids,
            "unpinned_ids": unpinned_ids,
            "archived": dict(archived),
        }


def unarchive_chat(context_id: str) -> dict:
    """Restore a chat and its full family from the archive."""
    cid = _require_context_id(context_id)
    with _lock:
        archived, _ = _prune_stale(_normalize(kvp.get_persistent(STORE_KEY, {})))
        context = AgentContext.get(cid)
        if context is None:
            if cid not in archived:
                raise ArchiveNotFoundError("Chat not found")
            target_ids = [cid]
        else:
            try:
                family = chat_family(context)
            except ValueError as exc:
                raise ArchiveValidationError("Invalid chat family") from exc
            target_ids = [item.id for item in family]

        unarchived_ids = [member_id for member_id in target_ids if member_id in archived]
        for member_id in unarchived_ids:
            del archived[member_id]
        if unarchived_ids:
            _save_archived(archived)
        return {
            "ok": True,
            "unarchived_ids": unarchived_ids,
            "archived": dict(archived),
        }


def archive_bulk(context_ids: object, project_name: object = None) -> dict:
    """Archive all eligible families for the given context IDs; skip ineligible/missing ones."""
    if not isinstance(context_ids, list) or len(context_ids) > MAX_BULK_IDS:
        raise ArchiveValidationError("context_ids must be a list of chat IDs")
    if project_name is not None and (not isinstance(project_name, str) or len(project_name) > MAX_ID_LEN):
        raise ArchiveValidationError("project_name must be a string")
    unique_ids = list(dict.fromkeys(_require_context_id(item) for item in context_ids))

    with _lock:
        archived, _ = _prune_stale(_normalize(kvp.get_persistent(STORE_KEY, {})))
        scheduler = TaskScheduler.get()
        by_id, children = _build_family_index(AgentContext.all())
        now = time.time()
        seen_roots: set[str] = set()
        archived_ids: list[str] = []
        archived_root_count = 0
        skipped_ids: list[str] = []

        for cid in unique_ids:
            context = by_id.get(cid)
            if context is None:
                skipped_ids.append(cid)
                continue
            try:
                family = _family_from_index(context, by_id, children)
            except ValueError:
                skipped_ids.append(cid)
                continue
            root = family[0]
            if root.id in seen_roots:
                continue
            seen_roots.add(root.id)
            if project_name is not None and _context_project_name(root) != project_name:
                skipped_ids.append(cid)
                continue
            if _family_block_reason(family, scheduler) is not None:
                skipped_ids.append(cid)
                continue
            archived_root_count += 1
            for member in family:
                archived[member.id] = now
                archived_ids.append(member.id)

        if archived_ids:
            _save_archived(archived)
        unpinned_ids = _unpin_chats(archived_ids)
        return {
            "ok": True,
            "archived_ids": archived_ids,
            "archived_root_count": archived_root_count,
            "skipped_ids": skipped_ids,
            "unpinned_ids": unpinned_ids,
            "archived": dict(archived),
        }


def archive_idle(project_name: object, days: object) -> dict:
    """Archive unarchived USER root families in project_name whose newest activity is older than days."""
    if not isinstance(project_name, str) or len(project_name) > MAX_ID_LEN:
        raise ArchiveValidationError("project_name must be a string")
    if type(days) is not int or days not in ALLOWED_IDLE_DAYS:
        raise ArchiveValidationError("days must be 10 or 30")

    with _lock:
        archived, _ = _prune_stale(_normalize(kvp.get_persistent(STORE_KEY, {})))
        scheduler = TaskScheduler.get()
        all_contexts = AgentContext.all()
        by_id, children = _build_family_index(all_contexts)
        now = time.time()
        cutoff = now - (days * 86400)
        seen_roots: set[str] = set()
        archived_ids: list[str] = []
        archived_root_count = 0
        skipped_ids: list[str] = []

        for ctx in all_contexts:
            try:
                family = _family_from_index(ctx, by_id, children)
            except ValueError:
                continue
            root = family[0]
            if root.id in seen_roots:
                continue
            seen_roots.add(root.id)
            if root.type != AgentContextType.USER:
                continue
            if _context_project_name(root) != project_name:
                continue
            if root.id in archived:
                continue

            newest_ts = max(_member_activity_timestamp(member) for member in family)
            if newest_ts <= 0 or newest_ts >= cutoff:
                continue

            if _family_block_reason(family, scheduler) is not None:
                skipped_ids.append(root.id)
                continue

            archived_root_count += 1
            for member in family:
                archived[member.id] = now
                archived_ids.append(member.id)

        if archived_ids:
            _save_archived(archived)
        unpinned_ids = _unpin_chats(archived_ids)
        return {
            "ok": True,
            "archived_ids": archived_ids,
            "archived_root_count": archived_root_count,
            "skipped_ids": skipped_ids,
            "unpinned_ids": unpinned_ids,
            "archived": dict(archived),
        }
