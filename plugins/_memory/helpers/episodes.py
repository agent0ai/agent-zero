"""Episodic memory: dated records of what happened, written as the agent works and folded as they age."""
import asyncio
from datetime import datetime, timedelta

from langchain_core.documents import Document

from agent import Agent, AgentContext, LoopData
from helpers import errors, history, persist_chat, plugins
from helpers.defer import DeferredTask, THREAD_BACKGROUND
from helpers.localization import Localization
from helpers.log import LogItem

from .memory import Memory

AREA = Memory.Area.EPISODES.value
DATA_NAME_SEQ = "episode_seq"  # last recorded message sequence, saved with the chat
DATA_NAME_START = "episode_start"  # when the unrecorded stretch began, saved with the chat
DATA_NAME_TASK = "_episode_task"
DATA_NAME_LOCK = "_episode_lock"
MAX_MSGS_CHARS = 80000  # same input cap as fragment memorization
FOLD_SIZE = 5  # records replaced by one summary; each level also lasts this many times longer
LOOKED_BACK = "-"  # the writer's answer for a stretch that only looked back at earlier work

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
    if not settings or not settings.get("memory_episodes_enabled", True):
        return None
    return settings


def lineage(context: AgentContext) -> set[str]:
    """IDs of the chats that delegated down to this one and of those it delegated to."""
    def parent(ctx: AgentContext) -> str:
        return str(ctx.get_output_data("parent_context_id") or "")

    line, above = set(), parent(context)
    while above and above not in line:
        line.add(above)
        above = parent(superior) if (superior := AgentContext.get(above)) else ""
    children: dict[str, list[str]] = {}
    for other in AgentContext.all():
        children.setdefault(parent(other), []).append(other.id)
    below = [context.id]
    while below:
        new = [child for child in children.get(below.pop(), []) if child not in line]
        line.update(new)
        below += new
    return line


def recall_filter(agent: Agent):
    """What auto-recall may bring back: episodes the agent's history does not already hold."""
    context = agent.context
    held = next((int(message.sequence or 0) for message in agent.history.all_messages()), 0)
    # The chat's own unfolded episodes are skipped while its history still holds their messages.
    own = Memory._get_comparator(
        f"area == '{AREA}' and start <= end and (level > 0 or chat != '{context.id}' or seq[1] < {held})"
    )
    # So are those its superiors and subordinates wrote since it began: the same work told from the other
    # side, which it holds as the assignment it got or the result it received.
    line, began = lineage(context), _stamp(context.created_at.astimezone(Localization.get().get_tzinfo()))
    return lambda metadata: own(metadata) and not (
        metadata["level"] == 0 and metadata["chat"] in line and metadata["end"] >= began
    )


def start_turn(agent: Agent, loop_data: LoopData):
    if not _settings(agent):
        # Off means off: what happens meanwhile is not recorded later either.
        if agent.get_data(DATA_NAME_SEQ) is not None:
            agent.set_data(DATA_NAME_SEQ, None)
        return
    user, marker = loop_data.user_message, agent.get_data(DATA_NAME_SEQ)
    last = user.sequence - 1 if user else agent.history.counter
    # A marker past the last message is left over from a history that compaction or branching rebuilt.
    if marker is None or marker > last:
        agent.set_data(DATA_NAME_SEQ, last)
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
    lock = agent.get_data(DATA_NAME_LOCK) or asyncio.Lock()
    agent.set_data(DATA_NAME_LOCK, lock)
    # Logged now, so the block sits where recording began and never takes over the progress after the response.
    log_item = agent.context.log.log(type="util", heading="Memorizing episode...")
    task = DeferredTask(thread_name=THREAD_BACKGROUND)
    task.start_task(_memorize, agent, lock, log_item)
    agent.set_data(DATA_NAME_TASK, task)


async def _memorize(agent: Agent, lock: asyncio.Lock, log_item: LogItem):
    try:
        async with lock:  # a chat's recordings run one after another, without parking a thread to wait
            if await record(agent, log_item) and (summary := await fold(agent)):
                log_item.update(heading=f"Episode memorized, {FOLD_SIZE} old episodes folded into one", folded=summary)
    except Exception as e:
        log_item.update(type="warning", heading="Memorize episode extension error", content=errors.format_error(e))


async def record(agent: Agent, log_item: LogItem):
    marker = agent.get_data(DATA_NAME_SEQ)
    messages = [] if marker is None else agent.history.messages_since(marker)
    if not messages:
        log_item.update(heading="No new messages for an episode")
        return False
    end = now()
    # A subordinate is asked by its superior: named so, an entry never puts those requests in the user's mouth.
    asker = "superior agent" if agent.number else "user"
    text = history.output_text([out for message in messages for out in message.output()], "assistant", asker)
    text = await agent.call_utility_model(
        system=agent.read_prompt("memory.episode.sys.md"),
        message=agent.read_prompt("memory.episode.msg.md", content=text[-MAX_MSGS_CHARS:]),
        background=True,
    )
    text = str(text or "").strip()
    if not text:
        log_item.update(heading="No episode written, the stretch joins the next one")
        return False

    # Asking about the past is not an event: the earlier work has its own entry, and a record
    # of the question would be the nearest match the next time someone asks.
    stored = text.strip("`\"'. ") != LOOKED_BACK
    if stored:
        db = await Memory.get(agent)
        await db.insert_text(text, {
            "area": AREA,
            "level": 0,
            "start": min(agent.get_data(DATA_NAME_START) or end, end),  # the wall clock can step back
            "end": end,
            "chat": agent.context.id,
            "seq": [messages[0].sequence, messages[-1].sequence],
        })
    # Only a stretch that was dealt with moves the marker; a failed run is part of the next one.
    agent.set_data(DATA_NAME_SEQ, messages[-1].sequence)
    agent.set_data(DATA_NAME_START, end)
    if stored:
        log_item.update(heading="Episode memorized", content=text)
    else:
        log_item.update(heading="No episode: the turn only looked back at earlier work")
    if AgentContext.get(agent.context.id) is agent.context:
        persist_chat.save_tmp_chat(agent.context)
    return stored


async def fold(agent: Agent) -> str | None:
    """Replace five old records of the lowest level that has them with one summary, and return it."""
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
            # The five oldest: a fold covers one unbroken stretch of time, so folds of a level never overlap.
            old = [doc for doc in levels[level] if doc.metadata["end"] < cutoff][:FOLD_SIZE]
            if len(old) == FOLD_SIZE:
                break
        else:
            return
        group = sorted(old, key=lambda doc: doc.metadata["start"])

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
        ids = [doc.metadata["id"] for doc in group]
        # A record forgotten or edited while the summary was written must not come back through it.
        if [doc.page_content for doc in db.db.get_by_ids(ids)] != [doc.page_content for doc in group]:
            return
        await db.insert_documents([fold_doc], delete_ids=ids)
        return summary
    finally:
        _folding.discard(db.memory_subdir)
