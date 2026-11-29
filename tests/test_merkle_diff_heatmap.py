"""Tests for Issue #18: Visual Merkle-Tree Diff Graph & Cross-Tenant Coverage Heatmap."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cortical.dashboard_api import DashboardController
from cortical.dashboard_ui import render_control_plane_html
from cortical.wiki.store import KnowledgeStore


class TestMerkleDiffAndTenantHeatmap(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "wiki.db"
        self.settings_path = self.root / "settings.json"
        self.store = KnowledgeStore(self.db_path)
        self.api = DashboardController(db_path=self.db_path, settings_path=self.settings_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_merkle_diff_graph_tracks_added_modified_removed_unchanged(self) -> None:
        kb = self.root / "kb_owner"
        (kb / "sub").mkdir(parents=True)
        (kb / "keep.md").write_text("# Keep\nUnchanged content.\n", encoding="utf-8")
        (kb / "sub" / "edit.md").write_text("# Edit\nVersion 1.\n", encoding="utf-8")
        (kb / "sub" / "drop.md").write_text("# Drop\nWill be removed.\n", encoding="utf-8")

        root = self.store.add_root(str(kb), principal_id="local_owner")
        self.store.crawl_delta(root_id=root["root_id"], principal_id="local_owner")

        # Mutate directory before second delta crawl
        (kb / "sub" / "edit.md").write_text("# Edit\nVersion 2 with new facts.\n", encoding="utf-8")
        (kb / "sub" / "drop.md").unlink()
        (kb / "sub" / "new.md").write_text("# New\nBrand new file.\n", encoding="utf-8")
        self.store.crawl_delta(root_id=root["root_id"], principal_id="local_owner")

        status, payload = self.api.handle_request(
            "GET",
            f"/api/files/merkle-diff?principal_id=local_owner&root_id={root['root_id']}",
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["roots"]), 1)
        r = payload["roots"][0]
        self.assertTrue(r["root_changed"])
        self.assertNotEqual(r["prev_merkle_root_hash"], r["curr_merkle_root_hash"])
        self.assertEqual(r["counts"]["added"], 1)
        self.assertEqual(r["counts"]["modified"], 1)
        self.assertEqual(r["counts"]["removed"], 1)
        self.assertEqual(r["counts"]["unchanged"], 1)
        tree = r["tree"]
        self.assertEqual(tree["status"], "changed")
        self.assertEqual(tree["changed_count"], 3)
        sub_nodes = {c["name"]: c for c in tree["children"]}
        self.assertEqual(sub_nodes["keep.md"]["status"], "unchanged")
        self.assertEqual(sub_nodes["sub"]["status"], "changed")
        self.assertEqual(sub_nodes["sub"]["changed_count"], 3)

    def test_cross_tenant_heatmap_is_local_owner_only_and_computes_metrics(self) -> None:
        self.store.ensure_principal("alice", display_name="Alice", role="member")
        kb_alice = self.root / "kb_alice"
        kb_alice.mkdir()
        (kb_alice / "spec.md").write_text("# Alice Spec\nDetails.\n", encoding="utf-8")
        root_alice = self.store.add_root(str(kb_alice), principal_id="alice")
        self.store.crawl_delta(root_id=root_alice["root_id"], principal_id="alice")

        # One verified ref + one broken ref -> 50% citation verification rate
        self.store.record_episode(
            title="Review",
            summary="Checked spec",
            principal_id="alice",
            source_refs=["spec.md", "missing.md"],
        )

        # Non-owner must be blocked (403 / PermissionError)
        with self.assertRaises(PermissionError):
            self.store.cross_tenant_coverage(principal_id="alice")
        status_denied, payload_denied = self.api.handle_request(
            "GET", "/api/analytics/tenant-heatmap?principal_id=alice"
        )
        self.assertEqual(status_denied, 403)
        self.assertFalse(payload_denied["ok"])

        # local_owner gets full cross-tenant heatmap
        status_ok, payload_ok = self.api.handle_request(
            "GET", "/api/analytics/tenant-heatmap?principal_id=local_owner"
        )
        self.assertEqual(status_ok, 200)
        self.assertTrue(payload_ok["ok"])
        by_pid = {t["principal_id"]: t for t in payload_ok["tenants"]}
        self.assertIn("local_owner", by_pid)
        self.assertIn("alice", by_pid)
        alice = by_pid["alice"]
        self.assertEqual(alice["doc_count"], 1)
        self.assertEqual(alice["root_count"], 1)
        self.assertEqual(alice["stale_roots"], 0)
        self.assertEqual(alice["citation_refs_total"], 2)
        self.assertEqual(alice["citation_refs_verified"], 1)
        self.assertAlmostEqual(alice["citation_verified_rate"], 0.5)
        self.assertEqual(alice["heat_score"], 75)
        self.assertEqual(alice["heat_level"], "medium")

    def test_dashboard_html_contains_merkle_diff_and_heatmap_controls(self) -> None:
        html = render_control_plane_html()
        self.assertIn("/api/files/merkle-diff", html)
        self.assertIn("/api/analytics/tenant-heatmap", html)
        self.assertIn("Merkle Diff Graph", html)
        self.assertIn("Tenant Heatmap", html)


if __name__ == "__main__":
    unittest.main()
