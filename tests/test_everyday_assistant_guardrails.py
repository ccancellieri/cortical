"""Tests for ADR-019 Slice #1: Everyday Assistant UX, Default Workspace & Hard Secret Isolation."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cortical.privacy.sanitizer import FailClosedError
from cortical.privacy.vault import PrivacyVault, is_secret_or_password_payload
from cortical.workspace import ensure_default_everyday_workspace


class TestEverydayAssistantGuardrails(unittest.TestCase):
    def test_default_everyday_workspace_bootstraps_subdirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "Cortical"
            res = ensure_default_everyday_workspace(target)
            self.assertTrue(res["ok"])
            self.assertEqual(set(res["created"]), {"inbox", "vault", "brain", "skills"})
            for name in ("inbox", "vault", "brain", "skills"):
                self.assertTrue((target / name).is_dir())
            # Second call is idempotent
            res2 = ensure_default_everyday_workspace(target)
            self.assertEqual(res2["created"], [])

    def test_secret_and_password_payloads_are_strictly_local_only_with_zero_cloud_summaries(self) -> None:
        self.assertTrue(is_secret_or_password_payload(".env", "FOO=bar"))
        self.assertTrue(is_secret_or_password_payload("my_passwords.txt", "bank: 123456"))
        self.assertTrue(is_secret_or_password_payload("note.txt", "api_key = sk-1234567890abcdefghijklmno"))
        self.assertFalse(is_secret_or_password_payload("invoice_2026.md", "Total due: 450 EUR"))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            env_file = tmp_path / ".env"
            env_file.write_text("DB_PASSWORD=SuperSecretPass123!\n", encoding="utf-8")
            vault = PrivacyVault(tmp_path / "vault.db")
            ing = vault.ingest(env_file, alias="prod_env", policy="fail_open", profile="max_context")
            self.assertEqual(ing["profile"], "max_security")
            self.assertEqual(ing["resolved_policy"], "fail_closed")
            self.assertTrue(ing["local_only"])
            # Cloud reads must be hard-blocked across every tier
            for tier in ("light", "medium", "high", "max"):
                with self.assertRaises(FailClosedError):
                    vault.read_resource("prod_env", tier=tier)

    def test_settings_html_shows_3_pillar_everyday_home_without_demo_presets(self) -> None:
        html = Path("docs/settings.html").read_text(encoding="utf-8")
        self.assertIn("Your Private AI Assistant", html)
        self.assertIn("1. 📥 Drop &amp; Protect", html)
        self.assertIn("2. 🤝 Ask &amp; Act", html)
        self.assertIn("3. 🧠 Memory &amp; Skills", html)
        self.assertIn("Developer Console", html)
        self.assertIn("~/Documents/Cortical", html)
        self.assertNotIn("Preset A · Tier 1A Hybrid", html)
        self.assertNotIn("Preset B · Tier 1B Unified", html)
        self.assertNotIn("Preset C · Hybrid Remote Guard", html)

    def test_one_click_post_ingestion_actions_and_secret_guard(self) -> None:
        html = Path("docs/settings.html").read_text(encoding="utf-8")
        # Secret-locked items: local-only badge + guard in useVaultItemAction
        self.assertIn("isSecretVaultItem(a)", html)
        self.assertIn("Password / Secret (100% Local Only)", html)
        self.assertIn("if (secret && action !== 'ask_local')", html)
        # Non-secret 4 one-click actions
        self.assertIn("🔒 Ask Local AI ($0)", html)
        self.assertIn("🛡️ Use Anonymized in Cloud", html)
        self.assertIn("🧠 Extract Concepts &amp; Next Steps", html)
        self.assertIn("🧩 Auto-Create Skill (SKILL.md)", html)
        # Second Brain concepts + 1-click assistant reuse
        self.assertIn("Memorized Concepts &amp; Next Steps", html)
        self.assertIn("▶ Use with Assistant", html)
        self.assertIn("function useAssistantItem(", html)

    def test_everyday_pii_selector_custom_terms_and_unified_inbox(self) -> None:
        html = Path("docs/settings.html").read_text(encoding="utf-8")
        self.assertIn("1 · Headlines Only (light)", html)
        self.assertIn("2 · Balanced Summary (medium)", html)
        self.assertIn("3 · Detailed Pseudonyms (high)", html)
        self.assertIn("detected automatically and locked 100% offline", html)
        self.assertIn("Always hide these names, clients, or project words", html)
        self.assertIn("addCustomMaskedTerm()", html)
        self.assertIn("~/Documents/Cortical/inbox", html)
        self.assertIn("Locked Passwords/Secrets:", html)
        self.assertIn("Anonymized Docs:", html)

    def test_per_agent_context_health_and_stale_turn_reset(self) -> None:
        from cortical.analytics.roi import (
            compute_context_health,
            format_roi_markdown,
            record_agent_job,
        )

        self.assertEqual(compute_context_health(50.0), "OK")
        self.assertEqual(compute_context_health(70.0), "Compact Recommended >70%")
        self.assertEqual(compute_context_health(75.5), "Compact Recommended >70%")
        self.assertEqual(compute_context_health(85.0), "Near Ceiling >85%")
        self.assertEqual(compute_context_health(92.0), "Near Ceiling >85%")

        # Test stale remote turn guard: 100% offline turn prints 100% Offline Local Turn
        offline_roi = {
            "current_turn": {
                "remote": {"input_tokens": 0, "output_tokens": 0, "active_tokens": 0, "cache_read_tokens": 0, "planner_steps": 0, "tool_calls": 0, "estimated_cost_usd": 0.0},
                "local": {"input_tokens": 4000, "output_tokens": 200, "total_tokens": 4200, "run_count": 1, "elapsed_sec": 12.0, "models": ["qwen3.5:9b-q3_k_xl"], "usd_saved_est": 0.01},
                "offload_share_pct": 100.0,
            },
            "local": {"global": {"input_tokens": 10000, "output_tokens": 500, "total_tokens": 10500, "run_count": 2, "models": ["qwen3.5:9b-q3_k_xl"]}},
        }
        md = format_roi_markdown(offline_roi)
        self.assertIn("100% Offline Local Turn", md)
        self.assertIn("$0.00", md)

    def test_agent_jobs_and_loop_stepper_hydration(self) -> None:
        from cortical.analytics.roi import (
            build_agent_monitor_snapshot,
            load_agent_jobs,
            record_agent_job,
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            jobs_file = tmp_p / "agent_jobs.json"
            handoff_file = tmp_p / "handoff.json"

            handoff_file.write_text(
                '{"goal": "Issue #76 Active Loop", "summary": "Working on agent context", "next_step": "Unittest verify and reconcile"}\n',
                encoding="utf-8",
            )

            rec = record_agent_job(
                agent_id="role:daily_coder",
                role="daily_coder",
                provider="local",
                model="qwen3.5:9b-q3_k_xl",
                ctx_used_tokens=72000,
                ctx_limit_tokens=98304,
                cache_tokens=1024,
                status="completed",
                elapsed_sec=14.2,
                path=jobs_file,
            )
            self.assertEqual(rec["health"], "Compact Recommended >70%")
            self.assertAlmostEqual(rec["ctx_pct"], 73.2, places=1)

            loaded = load_agent_jobs(path=jobs_file)
            self.assertEqual(len(loaded["jobs"]), 1)

            snap = build_agent_monitor_snapshot(jobs_path=jobs_file, handoff_path=handoff_file)
            self.assertEqual(snap["active_loop"]["loop_phase_name"], "Unittest Verify")
            self.assertEqual(snap["active_loop"]["loop_phase_idx"], 4)
            self.assertTrue(any(a["agent_id"] == "role:daily_coder" for a in snap["agents"]))
            self.assertIn("optimal_preset", snap)

    def test_dashboard_ui_renders_loop_stepper_and_agent_context_bars(self) -> None:
        from cortical.analytics.snapshot import build_dashboard_snapshot
        from cortical.analytics.zero_server_ui import render_zero_server_settings_html

        snap = build_dashboard_snapshot()
        html = render_zero_server_settings_html(snap)
        self.assertIn("🤖 Active Loop &amp; Agent Context", html)
        self.assertIn("Per-Agent Context Windows &amp; Headroom", html)
        self.assertIn("⚡ 1-Click Optimal Hybrid Preset", html)
        self.assertIn("Visual Loop Stepper", html)
        self.assertIn("Recent Agent Runs &amp; Telemetry", html)

    def test_everyday_mode_health_bar_rendered(self) -> None:
        """Issue #75: Assistant Health bar in Everyday Mode."""
        from cortical.analytics.snapshot import build_dashboard_snapshot
        from cortical.analytics.zero_server_ui import render_zero_server_settings_html

        snap = build_dashboard_snapshot()
        html = render_zero_server_settings_html(snap)
        
        # Health bar should be present when uiMode === 'simple'
        self.assertIn("🤖 Assistant Health", html)
        self.assertIn("checkHealthStatus", html)
        self.assertIn("linkFolder", html)
        self.assertIn("HEALTH_STATUS", html)
        # Health indicator cards should exist in the template
        self.assertIn("Local AI Brain", html)
        self.assertIn("Private Workspace", html)
        self.assertIn("Connected Apps", html)


if __name__ == "__main__":
    unittest.main()
