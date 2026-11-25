"""Tests for shared LiteLLM router and macOS service lifecycle behavior."""

from __future__ import annotations

import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cortical.composers import router


class TestRouterLifecycle(unittest.TestCase):
    def test_reuses_healthy_external_router(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"router": {"enabled": False}}
            with mock.patch.object(router, "_launch_agent_path", return_value=Path(tmp) / "missing.plist"), \
                 mock.patch.object(router, "router_status", return_value={"healthy": True, "enabled": False}), \
                 mock.patch.object(router, "start_router") as start:
                result = router.ensure_router_available(cfg)
        self.assertTrue(result["ok"])
        self.assertTrue(result["managed_externally"])
        self.assertFalse(result["started"])
        start.assert_not_called()

    def test_install_writes_restartable_launch_agent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cfg = {"router": {}}
            completed = mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch("cortical.composers.router.sys.platform", "darwin"), \
                 mock.patch("pathlib.Path.home", return_value=home), \
                 mock.patch.object(router, "ensure_litellm_installed", return_value={"ok": True, "bin": "/opt/litellm"}), \
                 mock.patch.object(router, "write_litellm_config", side_effect=lambda _cfg, path: Path(path) / "config.yaml"), \
                 mock.patch.object(router, "save_cortical_config"), \
                 mock.patch.object(router.subprocess, "run", return_value=completed), \
                 mock.patch.object(router, "router_status", return_value={"healthy": True, "url": "http://127.0.0.1:4000"}), \
                 mock.patch.object(router.time, "sleep"):
                result = router.install_router_service(cfg, Path(tmp) / "data")
            plist_path = home / "Library" / "LaunchAgents" / "com.cortical.router.plist"
            service = plistlib.loads(plist_path.read_bytes())
        self.assertTrue(result["ok"])
        self.assertTrue(service["RunAtLoad"])
        self.assertTrue(service["KeepAlive"])
        self.assertEqual(service["Label"], "com.cortical.router")
        self.assertIn("LITELLM_DANGEROUSLY_PERMIT_WEAK_OR_UNSET_MASTER_KEY=true", service["ProgramArguments"])


if __name__ == "__main__":
    unittest.main()
