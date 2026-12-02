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


if __name__ == "__main__":
    unittest.main()
