from __future__ import annotations

import asyncio
import threading
import time

import pytest

from agent import Agent, AgentConfig, AgentContext, AgentContextType, UserMessage
from helpers import message_queue, parallel_tools
from helpers.defer import DeferredTask


def _wait_until(condition, timeout: float = 5) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


class _Chat:
    """A real chat whose turns are recorded instead of calling a model."""

    def __init__(self, monkeypatch, type=AgentContextType.USER) -> None:
        self.context = AgentContext(AgentConfig(mcp_servers=""), type=type)
        self.agent = self.context.agent0
        self.turns: list[str] = []
        self.on_turn = lambda number: None

        async def monologue(agent):
            self.turns.append(agent.last_user_message.output_text())
            result = self.on_turn(len(self.turns))
            if asyncio.iscoroutine(result):
                await result
            return "answered"

        monkeypatch.setattr(Agent, "monologue", monologue)
        monkeypatch.setattr(parallel_tools, "POLL_INTERVAL_SECONDS", 0.01)

    def start_job(self, name: str = "job", *, error: str = "") -> threading.Event:
        release = threading.Event()
        job = parallel_tools.ParallelJob(
            id=name,
            parent_context_id=self.context.id,
            index=0,
            tool_name="code_execution_tool",
            tool_args={},
            kind="tool",
            parent_agent=self.agent,
            state="running",
        )

        async def work():
            while not release.is_set():
                await asyncio.sleep(0.01)
            if error:
                parallel_tools._finish_job(job, "error", error=error)
            else:
                parallel_tools._finish_job(job, "success", result="done")

        parallel_tools._jobs_for_context(self.context)[name] = job
        job.deferred_task = DeferredTask().start_task(work)
        return release

    def say(self, text: str = "go") -> None:
        self.context.communicate(UserMessage(text)).result_sync(timeout=5)

    def log_items(self, heading: str) -> list:
        return [item for item in self.context.log.logs if item.heading == heading]


@pytest.fixture
def chat(monkeypatch):
    item = _Chat(monkeypatch)
    yield item
    AgentContext.remove(item.context.id)


@pytest.mark.parametrize("error", ["", "exit code 1"])
def test_job_that_outlives_its_turn_starts_one_new_turn(chat, error) -> None:
    release = chat.start_job("job-1", error=error)
    chat.say()
    time.sleep(0.1)
    assert len(chat.turns) == 1

    release.set()

    assert _wait_until(lambda: len(chat.turns) == 2)
    assert f"job-1 (code_execution_tool, {'error' if error else 'success'})" in chat.turns[1]
    time.sleep(0.2)
    assert len(chat.turns) == 2  # an ignored result does not start more turns


def test_job_that_finishes_during_the_turn_uncollected_starts_a_turn(chat) -> None:
    release = chat.start_job()

    async def finish_job(number):
        if number == 1:
            release.set()
            await asyncio.sleep(0.1)

    chat.on_turn = finish_job
    chat.say()

    assert _wait_until(lambda: len(chat.turns) == 2)


def test_jobs_finishing_one_by_one_each_get_a_turn(chat) -> None:
    first, second = chat.start_job("job-1"), chat.start_job("job-2")
    chat.say()
    first.set()
    assert _wait_until(lambda: len(chat.turns) == 2)
    second.set()
    assert _wait_until(lambda: len(chat.turns) == 3)
    assert "job-1" not in chat.turns[2] and "job-2" in chat.turns[2]


def test_collected_or_cancelled_job_starts_no_turn(chat) -> None:
    release = chat.start_job("collected")
    chat.start_job("cancelled")
    chat.say()
    parallel_tools._jobs_for_context(chat.context).pop("collected")
    parallel_tools._cancel_job(parallel_tools._jobs_for_context(chat.context)["cancelled"])
    release.set()
    time.sleep(0.2)
    assert len(chat.turns) == 1


def test_stopped_turn_is_not_continued(chat) -> None:
    release = chat.start_job()
    chat.say()  # the wait of this turn must not survive the stopped one

    async def hang(number):
        await asyncio.sleep(30)

    chat.on_turn = hang
    chat.context.communicate(UserMessage("again"))
    assert _wait_until(lambda: len(chat.turns) == 2)
    chat.context.kill_process()
    release.set()
    time.sleep(0.2)
    assert len(chat.turns) == 2


def test_running_turn_is_not_interrupted(chat) -> None:
    release = chat.start_job()
    chat.say()
    finish = threading.Event()

    async def busy(number):
        while number == 2 and not finish.is_set():
            await asyncio.sleep(0.01)

    chat.on_turn = busy
    chat.context.communicate(UserMessage("another question"))
    assert _wait_until(lambda: len(chat.turns) == 2)
    release.set()
    time.sleep(0.2)
    assert chat.agent.intervention is None
    assert len(chat.turns) == 2

    finish.set()
    assert _wait_until(lambda: len(chat.turns) == 3)
    assert "finished" in chat.turns[2]


def test_queued_user_message_goes_first(chat) -> None:
    release = chat.start_job()
    release.set()
    message_queue.add(chat.context, "queued by the user")
    chat.say()

    assert _wait_until(lambda: len(chat.turns) == 3)
    assert "queued by the user" in chat.turns[1]
    assert "finished" in chat.turns[2]


def test_removed_chat_is_not_woken(chat) -> None:
    release = chat.start_job()
    chat.say()
    AgentContext.remove(chat.context.id)
    release.set()
    time.sleep(0.2)
    assert len(chat.turns) == 1


@pytest.mark.parametrize("type", [AgentContextType.TASK, AgentContextType.BACKGROUND])
def test_only_user_chats_are_woken(monkeypatch, type) -> None:
    chat = _Chat(monkeypatch, type)
    try:
        release = chat.start_job()
        chat.say()
        release.set()
        time.sleep(0.2)
        assert len(chat.turns) == 1
    finally:
        AgentContext.remove(chat.context.id)


def test_automatic_turns_in_a_row_are_limited_until_the_user_writes(chat, monkeypatch) -> None:
    monkeypatch.setattr(parallel_tools, "MAX_CONSECUTIVE_WAKES", 2)
    chat.on_turn = lambda number: chat.start_job(f"job-{number}").set()
    chat.say()

    paused = "Background jobs finished"
    assert _wait_until(lambda: any(i.type == "warning" for i in chat.log_items(paused)))
    assert len(chat.turns) == 3  # the user's turn and two automatic ones

    chat.say("continue")
    assert _wait_until(lambda: len(chat.turns) == 6)
