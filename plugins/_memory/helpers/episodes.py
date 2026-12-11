"""Episodic memory: dated records of what happened, written as the agent works."""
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


def now() -> str:
    # The user's wall clock without offset, so string order is time order.
    return Localization.get().now().replace(tzinfo=None).isoformat(timespec="seconds")


def _settings(agent: Agent) -> dict | None:
    settings = plugins.get_plugin_config("_memory", agent)
    # Subordinates are not recorded: their work reaches the superior as a tool result.
    if agent.number or not settings or not settings.get("memory_episodes_enabled", True):
        return None
    return settings


def start_turn(agent: Agent, loop_data: LoopData):
    if not _settings(agent):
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
        await record(agent)
    except Exception as e:
        agent.context.log.log(
            type="warning", heading="Memorize episode extension error", content=errors.format_error(e)
        )


async def record(agent: Agent):
    messages = agent.history.messages_since(agent.get_data(DATA_NAME_SEQ))
    if not messages:
        return
    end = now()
    text = history.output_text([out for message in messages for out in message.output()], "assistant", "user")
    if len(text) > VERBATIM_CHARS:
        text = await agent.call_utility_model(
            system=agent.read_prompt("fw.topic_summary.sys.md"),
            message=agent.read_prompt("fw.topic_summary.msg.md", content=text[-MAX_MSGS_CHARS:]),
            background=True,
        )
    text = str(text or "").strip()
    if not text:
        return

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
