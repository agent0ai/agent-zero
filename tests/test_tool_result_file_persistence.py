import json
from pathlib import Path
from types import SimpleNamespace

from agent import AgentContextType
from extensions.python.hist_add_tool_result._90_save_tool_call_file import SaveToolCallFile


def test_tool_result_file_persistence_skips_background_context(tmp_path, monkeypatch) -> None:
    target = tmp_path / "messages"
    agent = SimpleNamespace(
        context=SimpleNamespace(id="background-worker", type=AgentContextType.BACKGROUND)
    )
    data = {"tool_result": "x" * 501}

    monkeypatch.setattr(
        "extensions.python.hist_add_tool_result._90_save_tool_call_file.persist_chat.get_chat_msg_files_folder",
        lambda _ctxid: str(target),
    )

    SaveToolCallFile(agent=agent).execute(data=data)

    assert "file" not in data
    assert not target.exists()


def test_tool_result_file_persistence_writes_object_results_as_json(tmp_path, monkeypatch) -> None:
    agent = SimpleNamespace(context=SimpleNamespace(id="chat", type=AgentContextType.USER))
    data = {"tool_result": {"jobs": [{"result": "line\n" * 200}]}}

    monkeypatch.setattr(
        "extensions.python.hist_add_tool_result._90_save_tool_call_file.persist_chat.get_chat_msg_files_folder",
        lambda _ctxid: str(tmp_path / "messages"),
    )

    SaveToolCallFile(agent=agent).execute(data=data)

    assert json.loads(Path(data["file"]).read_text()) == data["tool_result"]
