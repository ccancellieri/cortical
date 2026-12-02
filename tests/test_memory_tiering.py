"""Tests for ADR-020: 3+1 Memory Model with Deterministic Compression."""
from __future__ import annotations

import unittest

from cortical.memory.index import _build_index
from cortical.memory.tiered import _extract_level_data


class TestMemoryTiering(unittest.TestCase):
    def test_extract_level_data_3plus1_tiers(self) -> None:
        entry = {
            "id": "TASK-1",
            "title": "Implement 3+1 memory tiering",
            "summary": "Distilled summary of task memory.",
            "level_tags": ["memory", "compression"],
            "date": "2026-12-02",
            "rationale": "Save tokens when loading context.",
            "status": "accepted",
        }
        low = _extract_level_data(entry, "low")
        self.assertEqual(low["id"], "TASK-1")
        self.assertEqual(low["tags"], ["memory", "compression"])
        self.assertNotIn("summary", low)

        mid = _extract_level_data(entry, "mid")
        self.assertEqual(mid["summary"], "Distilled summary of task memory.")
        self.assertNotIn("rationale", mid)

        high = _extract_level_data(entry, "high")
        self.assertEqual(high["id"], "TASK-1")

        full = _extract_level_data(entry, "full")
        self.assertEqual(full["rationale"], "Save tokens when loading context.")

    def test_build_index_is_deterministic(self) -> None:
        entries = [
            {"id": "B", "summary": "second"},
            {"id": "A", "summary": "first"},
        ]
        idx1 = _build_index(entries)
        idx2 = _build_index(list(reversed(entries)))
        self.assertEqual(idx1["digest"], idx2["digest"])
        self.assertEqual(idx1["entries_count"], 2)

    def test_handoff_load_includes_tiered_memory(self) -> None:
        import tempfile
        from pathlib import Path
        from cortical.mcp_server import CorticalMCPServer
        from cortical.privacy.vault import PrivacyVault

        with tempfile.TemporaryDirectory() as tmp:
            srv = CorticalMCPServer()
            srv.vault = PrivacyVault(Path(tmp) / "vault.db")
            srv._dispatch_tool("cortical_handoff", {
                "action": "save",
                "goal": "Wire ADR-020",
                "summary": "Auto-load tiered memory on handoff",
                "modified_files": ["src/cortical/mcp_server.py"],
                "next_step": "Run tests",
                "source_harness": "test",
            })
            loaded = srv._dispatch_tool("cortical_handoff", {"action": "load", "memory_level": "low"})
            self.assertTrue(loaded["found"])
            self.assertEqual(loaded["memory_level"], "low")
            self.assertIn("tiered_memory", loaded)

    def test_handoff_isolates_tasks_with_global_index(self) -> None:
        import tempfile
        from pathlib import Path
        from cortical.mcp_server import CorticalMCPServer
        from cortical.privacy.vault import PrivacyVault

        with tempfile.TemporaryDirectory() as tmp:
            srv = CorticalMCPServer()
            srv.vault = PrivacyVault(Path(tmp) / "vault.db")
            srv._dispatch_tool("cortical_handoff", {
                "action": "save",
                "task_id": "task-alpha",
                "goal": "Alpha goal",
                "summary": "Alpha summary",
            })
            srv._dispatch_tool("cortical_handoff", {
                "action": "save",
                "task_id": "task-beta",
                "goal": "Beta goal",
                "summary": "Beta summary",
            })
            loaded_alpha = srv._dispatch_tool("cortical_handoff", {"action": "load", "task_id": "task-alpha"})
            self.assertTrue(loaded_alpha["found"])
            self.assertEqual(loaded_alpha["task_id"], "task-alpha")
            self.assertEqual(loaded_alpha["handoff"]["goal"], "Alpha goal")
            self.assertIn("task-alpha", loaded_alpha["task_index"])
            self.assertIn("task-beta", loaded_alpha["task_index"])

            arch = srv._dispatch_tool("cortical_handoff", {"action": "archive", "task_id": "task-alpha"})
            self.assertTrue(arch["ok"])
            self.assertFalse((Path(tmp) / "brain" / "tasks" / "task-alpha.json").exists())
            self.assertTrue((Path(tmp) / "brain" / "tasks" / "archive" / "task-alpha.json").exists())

            deleted = srv._dispatch_tool("cortical_handoff", {"action": "delete", "task_id": "task-beta"})
            self.assertTrue(deleted["ok"])
            self.assertFalse((Path(tmp) / "brain" / "tasks" / "task-beta.json").exists())
            loaded_after = srv._dispatch_tool("cortical_handoff", {"action": "load", "task_id": "task-alpha"})
            self.assertNotIn("task-beta", loaded_after["task_index"])


if __name__ == "__main__":
    unittest.main()
