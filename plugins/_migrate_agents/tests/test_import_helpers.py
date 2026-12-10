from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from helpers import cache
from plugins._migrate_agents.api import migration_import
from plugins._migrate_agents.helpers.kanban import CACHE_AREA, get_kanban_preview, stage_kanban
from plugins._migrate_agents.helpers.migration import KanbanBoard, Project


class ImportHelperTests(unittest.TestCase):
    def test_import_projects_uses_unique_native_names_and_maps_chats(self):
        project = Project("project-1", "Acme App", "/work/acme", ["chat-1", "chat-2"])
        with tempfile.TemporaryDirectory() as root:
            Path(root, "codex_acme_app").mkdir()
            with (
                patch.object(migration_import.a0_projects, "get_projects_parent_folder", return_value=root),
                patch.object(migration_import.a0_projects, "create_project", return_value="codex_acme_app_2") as create,
            ):
                names, mapping = migration_import.import_projects("codex", [project])

        self.assertEqual(names, ["codex_acme_app_2"])
        self.assertEqual(mapping, {"chat-1": "codex_acme_app_2", "chat-2": "codex_acme_app_2"})
        payload = create.call_args.args[1]
        self.assertEqual(payload["title"], "Acme App")
        self.assertIn("/work/acme", payload["description"])
        self.assertNotIn("secret", payload)


    def test_kanban_preview_is_session_bound_and_retries_only_unsaved_boards(self):
        token = stage_kanban("test-kanban-session", [
            KanbanBoard("First board", 2, b"first snapshot"),
            KanbanBoard("Second board", 1, b"second snapshot"),
        ])
        self.addCleanup(cache.remove, CACHE_AREA, "test-kanban-session")
        with self.assertRaisesRegex(ValueError, "expired"):
            get_kanban_preview("different-session", token)
        with self.assertRaisesRegex(ValueError, "expired"):
            get_kanban_preview("test-kanban-session", "different-token")
        staged = get_kanban_preview("test-kanban-session", token)
        self.assertEqual(staged.pending[1][1].read_bytes(), b"second snapshot")

        first = {"project": "first_project", "title": "First board", "cards": 2}
        second = {"project": "second_project", "title": "Second board", "cards": 1}
        with tempfile.TemporaryDirectory() as plugin:
            transfer = Path(plugin, "helpers", "transfer.py")
            transfer.parent.mkdir()
            transfer.touch()
            with (
                patch.object(migration_import.plugins, "find_plugin_dir", return_value=plugin),
                patch.object(migration_import.modules, "import_module", return_value=SimpleNamespace(import_tasks=lambda: None)),
                patch.object(migration_import, "_import_kanban_board", side_effect=[first, ValueError("Try later"), second]) as run,
            ):
                self.assertEqual(migration_import.import_kanban_preview(staged), {
                    "ok": True, "boards": [first], "warnings": ["Second board: Try later"],
                })
                result = {"ok": True, "boards": [first, second], "warnings": []}
                self.assertEqual(migration_import.import_kanban_preview(staged), result)
                self.assertEqual(migration_import.import_kanban_preview(staged), result)
        self.assertEqual([call.args[0] for call in run.call_args_list], ["First board", "Second board", "Second board"])
        self.assertFalse(Path(staged.directory.name).exists())


if __name__ == "__main__":
    unittest.main()
