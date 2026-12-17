from datetime import datetime
import pickle
import sqlite3
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from langchain_core.documents import Document

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import LoopData
from plugins._memory.extensions.python.message_loop_prompts_after import _50_recall_memories as recall_module
from plugins._memory.helpers import memory as memory_module
from plugins._memory.helpers.memory import Memory
from plugins._memory.helpers.native_store import NativeStore

VECTORS = {"# Problem\n port busy\n# Solution\n free it": [1., 0.], "User prefers tea": [0., 1.]}
MODEL = SimpleNamespace(provider="fixture", name="test", build_kwargs=lambda: {})

# A config saved before the upgrade: it still has the removed keys.
SAVED_CONFIG = {
    "memory_recall_enabled": True, "memory_recall_delayed": False, "memory_recall_interval": 3,
    "memory_recall_history_len": 10000, "memory_recall_memories_max_search": 12,
    "memory_recall_solutions_max_search": 8, "memory_recall_memories_max_result": 5,
    "memory_recall_solutions_max_result": 3, "memory_recall_similarity_threshold": 0.7,
    "memory_recall_query_prep": False, "memory_recall_post_filter": False,
}


def docs():
    solution, fact = VECTORS
    return [
        Document(page_content=solution, metadata={"id": "sol", "area": "solutions", "timestamp": "2026-11-01 10:00:00"}),
        Document(page_content=fact, metadata={"id": "fact", "area": "main"}),
    ]


def open_store(folder, monkeypatch):
    model = SimpleNamespace(embed_documents=lambda texts: [VECTORS[text] for text in texts])
    monkeypatch.setattr(memory_module, "abs_db_dir", lambda _subdir: str(folder))
    monkeypatch.setattr(memory_module.models, "get_embedding_model", lambda *_args, **_kwargs: model)
    return Memory.initialize(None, MODEL, "test", in_memory=True)[0]


def rows(folder, columns="id,text,vector"):
    with sqlite3.connect(folder / NativeStore.filename) as conn:
        return conn.execute(f"SELECT {columns} FROM docs ORDER BY id").fetchall(), conn.execute("SELECT revision FROM settings").fetchone()


def test_opening_a_store_turns_solutions_into_main_once(tmp_path, monkeypatch):
    open_store(tmp_path, monkeypatch).put(docs())
    before = rows(tmp_path)

    db = open_store(tmp_path, monkeypatch)

    assert rows(tmp_path) == before
    assert {key: doc.metadata["area"] for key, doc in db.get_all_docs().items()} == {"sol": "main", "fact": "main"}
    assert db.get_by_ids("sol")[0].metadata["timestamp"] == "2026-11-01 10:00:00"
    converted = rows(tmp_path, "id,text,metadata,vector")
    open_store(tmp_path, monkeypatch)
    assert rows(tmp_path, "id,text,metadata,vector") == converted


def test_legacy_pickle_store_with_solutions_ends_up_converted(tmp_path, monkeypatch):
    class InMemoryDocstore:
        pass

    legacy = ModuleType("langchain_community.docstore.in_memory")
    legacy.InMemoryDocstore = InMemoryDocstore
    InMemoryDocstore.__module__, InMemoryDocstore.__qualname__ = legacy.__name__, "InMemoryDocstore"
    for name in ("langchain_community", "langchain_community.docstore", legacy.__name__):
        monkeypatch.setitem(sys.modules, name, legacy)
    docstore = InMemoryDocstore()
    docstore._dict = {doc.metadata["id"]: doc for doc in docs()}
    (tmp_path / "index.pkl").write_bytes(pickle.dumps((docstore, dict(enumerate(docstore._dict)))))

    db = open_store(tmp_path, monkeypatch)

    assert {key: (doc.page_content, doc.metadata["area"]) for key, doc in db.get_all_docs().items()} == {
        "sol": (docs()[0].page_content, "main"), "fact": (docs()[1].page_content, "main")}
    assert (tmp_path / "index.pkl").exists()


@pytest.mark.asyncio
async def test_recall_with_a_saved_config_returns_a_former_solution_as_a_memory(tmp_path, monkeypatch):
    open_store(tmp_path, monkeypatch).put(docs())
    db = open_store(tmp_path, monkeypatch)

    async def embed(_query):
        return [1., 0.]

    db.embedding_function.aembed_query = embed

    async def get(_agent):
        return Memory(db, "test")

    monkeypatch.setattr(Memory, "get", staticmethod(get))
    monkeypatch.setattr(recall_module.plugins, "get_plugin_config", lambda *_args: SAVED_CONFIG)
    agent = SimpleNamespace(
        read_prompt=lambda _name, **_kwargs: "prompt",
        parse_prompt=lambda _name, **kwargs: kwargs,
        history=SimpleNamespace(output_text=lambda: "the port is busy again", all_messages=lambda: []),
        context=SimpleNamespace(id="chat-1", created_at=datetime.now().astimezone(), get_output_data=lambda _key: None),
    )

    result = await recall_module.RecallMemories(agent=agent).search_memories(
        log_item=SimpleNamespace(update=lambda **_kwargs: None),
        loop_data=LoopData(user_message=SimpleNamespace(content="the port is busy again", output_text=lambda: "")))

    assert result == {"memories": {"memories": docs()[0].page_content}}


def test_no_extension_prompt_tool_or_default_mentions_solutions():
    plugin = PROJECT_ROOT / "plugins" / "_memory"
    files = [plugin / "default_config.yaml", plugin / "webui" / "config.html"]
    for folder in ("extensions", "prompts", "tools"):
        files += [path for path in (plugin / folder).rglob("*") if path.suffix in {".py", ".md", ".js", ".html"}]

    assert [path.relative_to(plugin).as_posix() for path in files if "solution" in path.read_text().lower()] == []
    assert "solutions" not in {area.value for area in Memory.Area}


def test_knowledge_preload_reads_only_main_and_fragments_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_module, "abs_knowledge_dir", lambda *parts: str(tmp_path.joinpath(*parts)))

    Memory(None, "test")._preload_knowledge_folders(None, ["custom"], {})

    assert sorted(path.name for path in (tmp_path / "custom").iterdir()) == ["fragments", "main"]
