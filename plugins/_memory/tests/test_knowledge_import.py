from plugins._memory.helpers import knowledge_import


def test_dox_contracts_are_not_imported_and_leave_existing_indexes(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# Knowledge DOX")
    (tmp_path / "note.md").write_text("A fact worth recalling.")
    dox, note = str(tmp_path / "AGENTS.md"), str(tmp_path / "note.md")
    index = {dox: {"file": dox, "checksum": "old", "ids": ["1"]}}

    index = knowledge_import.load_knowledge(None, str(tmp_path), index, filename_pattern="*", recursive=False)

    assert index[note]["state"] == "changed"
    assert index[dox]["state"] == "removed"
