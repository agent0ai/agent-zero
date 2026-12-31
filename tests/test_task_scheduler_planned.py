"""A planned task has one pending run per distinct launch time."""
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from agent import AgentContext
from helpers import task_scheduler as scheduler
import test_task_scheduler_recovery

runtime = test_task_scheduler_recovery.runtime


@pytest.mark.parametrize("dt", [
    datetime.min.replace(tzinfo=timezone(timedelta(hours=1))),
    datetime.max.replace(tzinfo=timezone(timedelta(hours=-1))),
])
def test_plan_accepts_instants_outside_the_utc_datetime_range(dt):
    plan = scheduler.TaskPlan.create(todo=[dt])
    assert plan.get_next_launch_time() == dt
    plan.set_in_progress(dt)
    plan.set_done(dt)
    assert plan.done == [dt]


def test_plan_orders_distinct_instants_and_ignores_duplicate_additions():
    # The clock shows 02:30 twice when daylight saving ends in Rome.
    first = datetime(2026, 10, 25, 2, 30, tzinfo=ZoneInfo("Europe/Rome"))
    second = first.replace(fold=1)
    earlier = first.astimezone(timezone.utc)
    later = second.astimezone(timezone.utc)
    plan = scheduler.TaskPlan.create(todo=[second, first, earlier])
    assert [dt.astimezone(timezone.utc) for dt in plan.todo] == [earlier, later]

    plan.add_todo(second)
    plan.set_in_progress(first)
    plan.add_todo(earlier)
    assert [dt.astimezone(timezone.utc) for dt in plan.todo] == [later]
    plan.set_done(first)
    plan.add_todo(first)
    assert plan.get_next_launch_time().astimezone(timezone.utc) == later
    plan.set_in_progress(second)
    plan.set_done(second)
    assert [dt.astimezone(timezone.utc) for dt in plan.done] == [earlier, later]
    assert plan.todo == []


@pytest.mark.parametrize("file_format", ["json", "yaml"])
def test_saved_plan_skips_completed_times_and_runs_each_remaining_time_once(runtime, file_format):
    engine = runtime.engine
    if file_format == "yaml":
        path = Path(scheduler.SCHEDULER_FOLDER, "tasks.json")
        path.rename(path.with_suffix(".yaml"))
    done, first, second = [runtime.now - timedelta(minutes=n) for n in (3, 2, 1)]
    task = scheduler.PlannedTask(
        name="Reminders", system_prompt="", prompt="Send reminder", plan=scheduler.TaskPlan(done=[done]),
    )
    # Reproduce a saved plan left by a run that consumed only one duplicate.
    task.plan.todo = [done, first, first, second]
    asyncio.run(engine.add_task(task))
    agent = AgentContext.get(task.context_id).agent0
    runtime.model(agent, "First", "Second", "Unexpected replay")

    for _ in range(3):
        asyncio.run(engine.tick())
        runtime.deferred[-1].result_sync(timeout=5)
    asyncio.run(engine.reload())
    saved = engine.get_task_by_uuid(task.uuid)
    assert agent.call_chat_model_turn.await_count == 2
    assert saved.last_result == "Second"
    assert saved.plan.done == [done, first, second]
    assert saved.plan.todo == []
    assert saved.plan.in_progress is None


def test_explicit_retry_does_not_consume_a_future_occurrence(runtime):
    past = runtime.now - timedelta(minutes=1)
    future = runtime.now + timedelta(hours=1)
    task = scheduler.PlannedTask(
        name="Retry", system_prompt="", prompt="Run", state=scheduler.TaskState.ERROR,
        plan=scheduler.TaskPlan(todo=[future], done=[past]),
    )
    engine = runtime.engine
    asyncio.run(engine.add_task(task))
    runtime.model(AgentContext.get(task.context_id).agent0, "Recovered")
    asyncio.run(engine.run_task_by_uuid(task.uuid))
    runtime.deferred[-1].result_sync(timeout=5)
    asyncio.run(engine.reload())
    saved = engine.get_task_by_uuid(task.uuid)
    assert saved.last_result == "Recovered"
    assert saved.plan.done == [past]
    assert saved.plan.todo == [future]
