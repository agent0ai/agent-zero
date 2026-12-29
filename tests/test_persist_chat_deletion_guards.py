from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import AgentContext
from helpers import extension, persist_chat


@pytest.mark.parametrize("ctxid", [None, "", "   "])
def test_chat_deletion_rejects_empty_context_ids(ctxid) -> None:
    with pytest.raises(ValueError, match="context id must not be empty"):
        persist_chat.remove_chat(ctxid)
    with pytest.raises(ValueError, match="context id must not be empty"):
        persist_chat.remove_msg_files(ctxid)


def test_chat_deletion_removes_subordinate_chats(monkeypatch, tmp_path) -> None:
    def chat(ctxid: str, parent: str | None = None) -> SimpleNamespace:
        (tmp_path / ctxid).mkdir()
        output_data = {"parent_context_id": parent}
        return SimpleNamespace(id=ctxid, task=None, get_output_data=output_data.get)

    contexts = {
        context.id: context
        for context in (
            chat("parent"),
            chat("child", "parent"),
            chat("grandchild", "child"),
            chat("other"),
        )
    }
    monkeypatch.setattr(AgentContext, "_contexts", contexts)
    monkeypatch.setattr(persist_chat, "CHATS_FOLDER", str(tmp_path))
    monkeypatch.setattr(extension, "call_extensions_sync", lambda *args, **kwargs: None)

    persist_chat.remove_chat("parent")

    assert [path.name for path in tmp_path.iterdir()] == ["other"]
    assert list(contexts) == ["parent", "other"]
