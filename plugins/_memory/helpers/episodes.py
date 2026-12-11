"""Episodic memory: dated records of what happened, written as the agent works and folded as they age."""
import asyncio
from datetime import datetime, timedelta

from langchain_core.documents import Document

from agent import Agent, AgentContext, LoopData
from helpers import errors, history, persist_chat, plugins
from helpers.defer import DeferredTask, THREAD_BACKGROUND
from helpers.localization import Localization

from .memory import Memory

AREA = Memory.Area.EPISODES.value
DATA_NAME_SEQ = "episode_seq"  # last recorded message sequence, saved with the chat
DATA_NAME_START = "episode_start"  # when the unrecorded stretch began, saved with the chat
DATA_NAME_TASK = "_episode_task"
MAX_MSGS_CHARS = 80000  # same input cap as fragment memorization
VERBATIM_CHARS = 600  # about 100 words: a stretch this short is stored as is
FOLD_SIZE = 5  # records replaced by one summary; each level also lasts this many times longer
FOLD_WINDOW = 25  # oldest foldable records the seed picks its companions from

_folding: set[str] = set()  # memory scopes with a fold in progress


def _stamp(moment: datetime) -> str:
    # The user's wall clock without offset, so string order is time order.
    return moment.replace(tzinfo=None).isoformat(timespec="seconds")


def now() -> str:
    return _stamp(Localization.get().now())


def dated(doc: Document) -> str:
    return f"{doc.metadata['start']} to {doc.metadata['end']}\n{doc.page_content}"


def _settings(agent: Agent) -> dict | None:
    settings = plugins.get_plugin_config("_memory", agent)
    # Subordinates are not recorded: their work reaches the superior as a tool result.
    if agent.number or not settings or not settings.get("memory_episodes_enabled", True):
        return None
    return settings


def start_turn(agent: Agent, loop_data: LoopData):
    if not _settings(agent):
        # Off means off: what happens meanwhile is not recorded later either.
        if agent.get_data(DATA_NAME_SEQ) is not None:
            agent.set_data(DATA_NAME_SEQ, None)
        return
    if agent.get_data(DATA_NAME_SEQ) is None:
        user = loop_data.user_message
        agent.set_data(DATA_NAME_SEQ, user.sequence - 1 if user else agent.history.counter)
    # A turn opens a new stretch unless older messages still wait to be recorded.
    if agent.history.counter - agent.get_data(DATA_NAME_SEQ) <= 1 or not agent.get_data(DATA_NAME_START):
        agent.set_data(DATA_NAME_START, now())


def memorize(agent: Agent, final: bool):
    settings = _settings(agent)
    marker = agent.get_data(DATA_NAME_SEQ)
    if not settings or marker is None:
        return
    running: DeferredTask | None = agent.get_data(DATA_NAME_TASK)
    if not final:
        if running and not running.is_ready():
            return
        if agent.history.counter - marker < int(settings.get("memory_episodes_interval", 12)):
            return
    task = DeferredTask(thread_name=THREAD_BACKGROUND)
    task.start_task(_memorize, agent, running)
    agent.set_data(DATA_NAME_TASK, task)


async def _memorize(agent: Agent, running: DeferredTask | None):
    try:
        if running:
            await running.result()
        if await record(agent):
            await fold(agent)
    except Exception as e:
        agent.context.log.log(
            type="warning", heading="Memorize episode extension error", content=errors.format_error(e)
        )


async def record(agent: Agent):
    marker = agent.get_data(DATA_NAME_SEQ)
    messages = [] if marker is None else agent.history.messages_since(marker)
    if not messages:
        return False
    end = now()
    text = history.output_text([out for message in messages for out in message.output()], "assistant", "user")
    if len(text) > VERBATIM_CHARS:
        text = await agent.call_utility_model(
            system=agent.read_prompt("memory.episode.sys.md"),
            message=agent.read_prompt("fw.topic_summary.msg.md", content=text[-MAX_MSGS_CHARS:]),
            background=True,
        )
    text = str(text or "").strip()
    if not text:
        return False

    db = await Memory.get(agent)
    await db.insert_text(text, {
        "area": AREA,
        "level": 0,
        "start": agent.get_data(DATA_NAME_START) or end,
        "end": end,
        "chat": agent.context.id,
        "seq": [messages[0].sequence, messages[-1].sequence],
    })
    # Only a stored episode moves the marker; a failed run is part of the next one.
    agent.set_data(DATA_NAME_SEQ, messages[-1].sequence)
    agent.set_data(DATA_NAME_START, end)
    agent.context.log.log(type="util", heading="Episode memorized", content=text)
    if AgentContext.get(agent.context.id) is agent.context:
        persist_chat.save_tmp_chat(agent.context)
    return True


async def fold(agent: Agent):
    """Replace five old records of the lowest level that has them with one summary."""
    db = await Memory.get(agent)
    if db.memory_subdir in _folding:
        return
    _folding.add(db.memory_subdir)
    try:
        days = float((_settings(agent) or {}).get("memory_episodes_detail_days", 10))
        today = Localization.get().now()
        levels: dict[int, list[Document]] = {}
        for doc in reversed(db.list_documents(f"area=='{AREA}' and level>=0 and start<=end")):  # oldest first
            levels.setdefault(doc.metadata["level"], []).append(doc)
        for level in sorted(levels):
            cutoff = _stamp(today - timedelta(days=days * FOLD_SIZE**level))
            old = [doc for doc in levels[level] if doc.metadata["end"] < cutoff][:FOLD_WINDOW]
            if len(old) >= FOLD_SIZE:
                break
        else:
            return

        # Embeddings decide: the oldest record folds with its nearest neighbours, so a fold has one subject.
        seed, window = old[0], {doc.metadata["id"] for doc in old[1:]}
        near = await asyncio.to_thread(
            db.db.search, db.db.get_vector(seed.metadata["id"]), FOLD_SIZE - 1, lambda metadata: metadata["id"] in window
        )
        group = sorted([seed] + [doc for doc, _ in near], key=lambda doc: doc.metadata["start"])

        # The LLM writes: one summary takes the place of the five.
        content = "\n\n".join(dated(doc) for doc in group)
        summary = await agent.call_utility_model(
            system=agent.read_prompt("memory.episode_fold.sys.md"),
            message=agent.read_prompt("fw.topic_summary.msg.md", content=content),
            background=True,
        )
        summary = str(summary or "").strip()
        if not summary:
            return
        fold_doc = Document(summary, metadata={
            "area": AREA,
            "level": level + 1,
            "start": group[0].metadata["start"],
            "end": max(doc.metadata["end"] for doc in group),
        })
        await db.insert_documents([fold_doc], delete_ids=[doc.metadata["id"] for doc in group])
        agent.context.log.log(type="util", heading=f"{FOLD_SIZE} old episodes folded into one", content=summary)
    finally:
        _folding.discard(db.memory_subdir)
