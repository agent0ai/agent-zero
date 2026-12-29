from plugins._memory.helpers import knowledge_import


def test_dox_contracts_are_not_imported_and_leave_existing_indexes(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# Knowledge DOX")
    (tmp_path / "note.md").write_text("A fact worth recalling.")
    dox, note = str(tmp_path / "AGENTS.md"), str(tmp_path / "note.md")
    index = {dox: {"file": dox, "checksum": "old", "ids": ["1"]}}

    index = knowledge_import.load_knowledge(None, str(tmp_path), index, filename_pattern="*", recursive=False)

    assert index[note]["state"] == "changed"
    assert index[dox]["state"] == "removed"


def test_csv_keeps_values_under_repeated_headers_in_column_order(tmp_path):
    path = tmp_path / "sales.csv"
    path.write_text(
        'Region,Revenue,Revenue\n"East, North",1250,1560\n\nWest,300\n',
        encoding="utf-8-sig",
    )

    entry = knowledge_import.load_knowledge(None, str(tmp_path), {})[str(path)]

    assert [(doc.metadata["row"], doc.page_content) for doc in entry["documents"]] == [
        (0, "Region: East, North\nRevenue: 1250\nRevenue: 1560"),
        (1, "Region: West\nRevenue: 300\nRevenue:"),
    ]
