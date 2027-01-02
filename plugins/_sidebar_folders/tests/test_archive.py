import asyncio
import builtins
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from plugins._pin_to_top.helpers import pins as pin_helpers
from plugins._sidebar_folders.api import archive as archive_api
from plugins._sidebar_folders.api import move_chat
from plugins._sidebar_folders.helpers import archive as archive_helpers


def make_context(
    id,
    *,
    parent=None,
    background=False,
    project=None,
    running=False,
    kind=move_chat.AgentContextType.USER,
    created_at=None,
    last_message=None,
):
    now = datetime.now(timezone.utc)
    item = SimpleNamespace(
        id=id,
        data={"project": project} if project is not None else {},
        output_data={"project": {"name": project}} if project else {},
        running=running,
        type=kind,
        created_at=created_at if created_at is not None else now,
        last_message=last_message if last_message is not None else (created_at if created_at is not None else now),
    )
    if parent:
        (item.data if background else item.output_data)[
            "_parallel_parent_context_id" if background else "parent_context_id"
        ] = parent
    item.get_data = item.data.get
    item.get_output_data = lambda key: item.output_data.get(key)
    item.is_running = lambda: item.running
    return item


@pytest.fixture
def env(monkeypatch):
    store = {}
    contexts = {}
    task_ids = set()
    disk_ids = set()

    def get_persistent(key, default=None):
        return store.get(key, default)

    def set_persistent(key, value):
        store[key] = value

    monkeypatch.setattr(archive_helpers.kvp, "get_persistent", get_persistent)
    monkeypatch.setattr(archive_helpers.kvp, "set_persistent", set_persistent)
    monkeypatch.setattr(pin_helpers.kvp, "get_persistent", get_persistent)
    monkeypatch.setattr(pin_helpers.kvp, "set_persistent", set_persistent)
    monkeypatch.setattr(move_chat.AgentContext, "all", lambda: list(contexts.values()))
    monkeypatch.setattr(archive_helpers.AgentContext, "all", lambda: list(contexts.values()))
    monkeypatch.setattr(archive_helpers.AgentContext, "get", contexts.get)
    monkeypatch.setattr(archive_helpers.persist_chat, "chat_file_exists", lambda cid: cid in disk_ids)
    monkeypatch.setattr(
        archive_helpers.TaskScheduler,
        "get",
        lambda: SimpleNamespace(get_task_by_uuid=lambda cid: cid in task_ids),
    )

    handler = archive_api.Archive(None, threading.RLock())

    def call(**data):
        return asyncio.run(handler.process(data, None))

    def add(*items):
        for item in items:
            contexts[item.id] = item
        return items

    return SimpleNamespace(
        store=store,
        contexts=contexts,
        task_ids=task_ids,
        disk_ids=disk_ids,
        handler=handler,
        call=call,
        add=add,
    )


def test_archive_api_requires_auth_and_csrf(env):
    assert env.handler.requires_auth()
    assert env.handler.requires_csrf()


def test_get_default_action_returns_archived_map_and_prunes_stale_ids(env):
    env.add(make_context("live"))
    env.store[archive_helpers.STORE_KEY] = {
        "archived": {"live": 1700000000.0, "stale": 1700000001.0}
    }

    result = env.call()
    assert result["ok"] is True
    assert result["archived"] == {"live": 1700000000.0}
    assert env.store[archive_helpers.STORE_KEY] == {"archived": {"live": 1700000000.0}}


def test_get_does_not_wipe_archive_when_no_contexts_are_loaded(env):
    env.store[archive_helpers.STORE_KEY] = {"archived": {"c1": 1700000000.0}}

    result = env.call(action="get")
    assert result == {"ok": True, "archived": {"c1": 1700000000.0}}
    assert env.store[archive_helpers.STORE_KEY] == {"archived": {"c1": 1700000000.0}}


def test_archive_and_unarchive_whole_family_from_parent_or_child(env):
    root = make_context("root", project="alpha")
    child = make_context("child", parent="root", project="alpha")
    worker = make_context("worker", parent="child", background=True, project="alpha")
    other = make_context("other", project="alpha")
    env.add(root, child, worker, other)

    archived = env.call(action="archive", context_id="child")
    assert archived["ok"] is True
    assert archived["archived_ids"] == ["root", "child", "worker"]
    assert archived["unpinned_ids"] == []
    assert set(archived["archived"].keys()) == {"root", "child", "worker"}
    assert "other" not in archived["archived"]

    restored = env.call(action="unarchive", context_id="worker")
    assert restored["ok"] is True
    assert restored["unarchived_ids"] == ["root", "child", "worker"]
    assert restored["archived"] == {}


def test_archive_auto_unpins_pinned_family_members_in_pin_to_top(env):
    root = make_context("root")
    child = make_context("child", parent="root")
    keep = make_context("keep")
    env.add(root, child, keep)
    env.store[pin_helpers.STORE_KEY] = {
        "chat": {"root": 100.0, "child": 101.0, "keep": 102.0},
        "task": {"t1": 200.0},
        "project": {"": 1.0},
        "no_project_pin_initialized": True,
    }

    result = env.call(action="archive", context_id="root")
    assert result["ok"] is True
    assert result["unpinned_ids"] == ["root", "child"]
    assert env.store[pin_helpers.STORE_KEY]["chat"] == {"keep": 102.0}
    assert env.store[pin_helpers.STORE_KEY]["task"] == {"t1": 200.0}


def test_archive_degrades_gracefully_when_pin_to_top_is_absent(env, monkeypatch):
    env.add(make_context("c1"))
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("plugins._pin_to_top"):
            raise ImportError("pin_to_top disabled")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    result = env.call(action="archive", context_id="c1")
    assert result["ok"] is True
    assert result["archived_ids"] == ["c1"]
    assert result["unpinned_ids"] == []
    assert "c1" in result["archived"]


def test_archive_rejects_running_scheduler_non_user_missing_and_invalid_inputs(env):
    running_root = make_context("run_root")
    running_child = make_context("run_child", parent="run_root", running=True)
    sched_chat = make_context("sched")
    task_ctx = make_context("task_ctx", kind=move_chat.AgentContextType.TASK)
    env.add(running_root, running_child, sched_chat, task_ctx)
    env.task_ids.add("sched")

    assert env.call(action="archive", context_id="run_root").status_code == 409
    assert env.call(action="archive", context_id="sched").status_code == 409
    assert env.call(action="archive", context_id="task_ctx").status_code == 409
    assert env.call(action="archive", context_id="missing").status_code == 404
    assert env.call(action="unarchive", context_id="missing").status_code == 404

    for bad_id in (None, 123, "", "   ", "x" * 513):
        assert env.call(action="archive", context_id=bad_id).status_code == 400
        assert env.call(action="unarchive", context_id=bad_id).status_code == 400

    assert env.call(action="unknown").status_code == 400
    assert asyncio.run(env.handler.process(["not", "a", "dict"], None)).status_code == 400


def test_archive_bulk_archives_eligible_families_skips_ineligible_and_unpins(env):
    ok1 = make_context("ok1")
    ok1_child = make_context("ok1_child", parent="ok1")
    ok2 = make_context("ok2")
    running = make_context("running", running=True)
    sched = make_context("sched")
    env.add(ok1, ok1_child, ok2, running, sched)
    env.task_ids.add("sched")
    env.store[pin_helpers.STORE_KEY] = {
        "chat": {"ok1": 100.0, "running": 101.0},
        "task": {},
        "project": {"": 1.0},
        "no_project_pin_initialized": True,
    }

    result = env.call(
        action="archive_bulk",
        context_ids=["ok1", "ok1_child", "running", "sched", "missing", "ok2"],
    )
    assert result["ok"] is True
    assert result["archived_ids"] == ["ok1", "ok1_child", "ok2"]
    assert result["skipped_ids"] == ["running", "sched", "missing"]
    assert result["unpinned_ids"] == ["ok1"]
    assert set(result["archived"].keys()) == {"ok1", "ok1_child", "ok2"}
    assert env.store[pin_helpers.STORE_KEY]["chat"] == {"running": 101.0}

    for bad_ids in (None, "ok1", [123], [""], ["x" * 513]):
        assert env.call(action="archive_bulk", context_ids=bad_ids).status_code == 400


def test_archive_idle_checks_newest_family_activity_project_and_no_project(env):
    now = datetime.now(timezone.utc)
    days_40 = now - timedelta(days=40)
    days_15 = now - timedelta(days=15)
    days_2 = now - timedelta(days=2)

    # Old parent + recent child => must NOT be archived
    old_parent_active_child = make_context("active_fam", project="alpha", created_at=days_40, last_message=days_40)
    recent_child = make_context("recent_child", parent="active_fam", project="alpha", created_at=days_2, last_message=days_2)

    # Truly idle (> 10d, < 30d) in alpha
    idle_15 = make_context("idle_15", project="alpha", created_at=days_15, last_message=days_15)
    idle_15_child = make_context("idle_15_child", parent="idle_15", project="alpha", created_at=days_15, last_message=days_15)

    # Truly idle (> 30d) in alpha, running => skipped
    idle_running = make_context("idle_running", project="alpha", created_at=days_40, last_message=days_40, running=True)

    # Truly idle (> 30d) in alpha, scheduler => skipped
    idle_sched = make_context("idle_sched", project="alpha", created_at=days_40, last_message=days_40)

    # Truly idle (> 30d) in No project ("")
    idle_no_proj = make_context("idle_no_proj", project=None, created_at=days_40, last_message=days_40)

    # Truly idle (> 30d) in beta => untouched when archiving alpha
    idle_beta = make_context("idle_beta", project="beta", created_at=days_40, last_message=days_40)

    env.add(
        old_parent_active_child,
        recent_child,
        idle_15,
        idle_15_child,
        idle_running,
        idle_sched,
        idle_no_proj,
        idle_beta,
    )
    env.task_ids.add("idle_sched")
    env.store[pin_helpers.STORE_KEY] = {
        "chat": {"idle_15": 10.0, "idle_no_proj": 20.0},
        "task": {},
        "project": {"": 1.0},
        "no_project_pin_initialized": True,
    }

    # 30-day threshold in alpha: skips idle_running & idle_sched, does NOT archive idle_15 or active_fam
    res_30 = env.call(action="archive_idle", project_name="alpha", days=30)
    assert res_30["ok"] is True
    assert res_30["archived_ids"] == []
    assert set(res_30["skipped_ids"]) == {"idle_running", "idle_sched"}
    assert res_30["unpinned_ids"] == []

    # 10-day threshold in alpha: archives idle_15 + idle_15_child, still skips running/sched and keeps active_fam
    res_10 = env.call(action="archive_idle", project_name="alpha", days=10)
    assert res_10["ok"] is True
    assert res_10["archived_ids"] == ["idle_15", "idle_15_child"]
    assert set(res_10["skipped_ids"]) == {"idle_running", "idle_sched"}
    assert res_10["unpinned_ids"] == ["idle_15"]
    assert "active_fam" not in res_10["archived"]
    assert "idle_beta" not in res_10["archived"]

    # No project ("") with 30-day threshold
    res_none = env.call(action="archive_idle", project_name="", days=30)
    assert res_none["ok"] is True
    assert res_none["archived_ids"] == ["idle_no_proj"]
    assert res_none["skipped_ids"] == []
    assert res_none["unpinned_ids"] == ["idle_no_proj"]
    assert set(res_none["archived"].keys()) == {"idle_15", "idle_15_child", "idle_no_proj"}


def test_archive_idle_validates_project_name_and_days(env):
    for bad_days in (None, 0, 7, 15, 60, "10", True, False):
        assert env.call(action="archive_idle", project_name="alpha", days=bad_days).status_code == 400
    for bad_proj in (None, 123, ["alpha"]):
        assert env.call(action="archive_idle", project_name=bad_proj, days=10).status_code == 400


def test_get_preserves_unloaded_archived_chat_when_chat_file_exists_on_disk(env):
    env.add(make_context("live"))
    env.disk_ids.add("unloaded_on_disk")
    env.store[archive_helpers.STORE_KEY] = {
        "archived": {
            "live": 1700000000.0,
            "unloaded_on_disk": 1700000001.0,
            "deleted_everywhere": 1700000002.0,
        }
    }

    result = env.call(action="get")
    assert result["ok"] is True
    assert result["archived"] == {
        "live": 1700000000.0,
        "unloaded_on_disk": 1700000001.0,
    }


def test_archive_bulk_deduplicates_enforces_project_name_and_counts_roots(env):
    root_a = make_context("a", project="alpha")
    worker_a = make_context("a_worker", parent="a", background=True, project="alpha")
    moved_b = make_context("b", project="beta")
    env.add(root_a, worker_a, moved_b)

    result = env.call(
        action="archive_bulk",
        context_ids=["a", "a", "a", "b"],
        project_name="alpha",
    )
    assert result["ok"] is True
    assert result["archived_ids"] == ["a", "a_worker"]
    assert result["archived_root_count"] == 1
    assert result["skipped_ids"] == ["b"]
    assert "b" not in result["archived"]


def test_archive_idle_skips_missing_timestamps_and_reports_root_count(env):
    now = datetime.now(timezone.utc)
    days_40 = now - timedelta(days=40)
    old_root = make_context("old_root", project="alpha", created_at=days_40, last_message=days_40)
    old_worker = make_context("old_worker", parent="old_root", background=True, project="alpha", created_at=days_40, last_message=days_40)
    unknown_ts = make_context("unknown_ts", project="alpha")
    unknown_ts.created_at = None
    unknown_ts.last_message = None
    env.add(old_root, old_worker, unknown_ts)

    result = env.call(action="archive_idle", project_name="alpha", days=30)
    assert result["ok"] is True
    assert result["archived_ids"] == ["old_root", "old_worker"]
    assert result["archived_root_count"] == 1
    assert "unknown_ts" not in result["archived"]


def test_normalize_rejects_non_finite_timestamps(env):
    env.add(make_context("c1"))
    env.store[archive_helpers.STORE_KEY] = {
        "archived": {"c1": float("inf"), "c2": float("nan")}
    }
    result = env.call(action="get")
    assert result["archived"] == {}
