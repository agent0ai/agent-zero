import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import AgentConfig, AgentContext, AgentContextType
from helpers.persist_chat import _serialize_context


def make(**kwargs):
    return AgentContext(AgentConfig(mcp_servers=""), set_current=False, **kwargs)


def test_background_contexts_take_no_chat_number():
    first = make()
    worker = make(type=AgentContextType.BACKGROUND)
    second = make()

    assert worker.no == 0 and "chat_no" not in worker.data
    assert second.no == first.no + 1


def test_restored_chat_keeps_its_number_and_lifts_the_counter():
    restored = make(id="restored-chat", data={"chat_no": AgentContext._counter + 40})
    fresh = make()

    assert restored.no == fresh.no - 1
    assert _serialize_context(fresh)["data"]["chat_no"] == fresh.no


def test_branch_or_import_without_id_gets_a_new_number():
    source = make()
    branch = make(data=dict(source.data))

    assert branch.no == source.no + 1
    assert branch.data["chat_no"] == branch.no
