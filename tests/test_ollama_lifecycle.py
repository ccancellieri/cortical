"""On-demand Ollama startup and external-runner reuse tests."""

from __future__ import annotations

import copy
import unittest
from unittest import mock

from cortical.config import DEFAULT_CONFIG, invoke_configured_runner
from cortical.hardware.runner_service import ensure_ollama_available


def _config(*, enabled: bool = True, base_url: str = "http://127.0.0.1:11434") -> dict:
    return {
        "active_runner": "ollama",
        "runners": {
            "ollama": {
                "type": "ollama",
                "base_url": base_url,
                "enabled": enabled,
            }
        },
    }


class TestOllamaLifecycle(unittest.TestCase):
    @mock.patch("cortical.hardware.runner_service._ollama_healthy", return_value=True)
    @mock.patch("cortical.hardware.runner_service.subprocess.Popen")
    def test_reuses_healthy_external_instance(self, popen: mock.Mock, _healthy: mock.Mock) -> None:
        result = ensure_ollama_available(_config())
        self.assertTrue(result["ok"])
        self.assertFalse(result["started"])
        self.assertTrue(result["managed_externally"])
        popen.assert_not_called()

    @mock.patch("cortical.hardware.runner_service.subprocess.Popen")
    def test_disabled_runner_is_never_started(self, popen: mock.Mock) -> None:
        with mock.patch("cortical.hardware.runner_service._ollama_healthy", return_value=False):
            result = ensure_ollama_available(_config(enabled=False))
        self.assertFalse(result["ok"])
        self.assertIn("disabled", result["error"].lower())
        popen.assert_not_called()

    @mock.patch("cortical.hardware.runner_service._resolve_ollama_binary", return_value=None)
    def test_missing_binary_returns_actionable_error(self, _binary: mock.Mock) -> None:
        with mock.patch("cortical.hardware.runner_service._ollama_healthy", return_value=False):
            result = ensure_ollama_available(_config())
        self.assertFalse(result["ok"])
        self.assertIn("not installed", result["error"].lower())

    @mock.patch("cortical.hardware.runner_service.time.sleep")
    @mock.patch("cortical.hardware.runner_service.subprocess.Popen")
    @mock.patch("cortical.hardware.runner_service.shutil.which", return_value="/usr/bin/ollama")
    @mock.patch("cortical.hardware.runner_service._ollama_healthy", side_effect=[False, True])
    def test_starts_installed_ollama_and_waits_for_health(
        self,
        _healthy: mock.Mock,
        _which: mock.Mock,
        popen: mock.Mock,
        _sleep: mock.Mock,
    ) -> None:
        popen.return_value.poll.return_value = None
        result = ensure_ollama_available(_config(), wait_timeout=1.0)
        self.assertTrue(result["ok"])
        self.assertTrue(result["started"])
        self.assertEqual(result["managed_by"], "cortical")
        popen.assert_called_once()

    @mock.patch("cortical.hardware.runner_service.time.sleep")
    @mock.patch("cortical.hardware.runner_service.subprocess.Popen")
    @mock.patch("cortical.hardware.runner_service.shutil.which", return_value="/usr/bin/ollama")
    @mock.patch("cortical.hardware.runner_service._ollama_healthy", return_value=False)
    def test_startup_timeout_reports_failure(
        self,
        _healthy: mock.Mock,
        _which: mock.Mock,
        popen: mock.Mock,
        _sleep: mock.Mock,
    ) -> None:
        popen.return_value.poll.return_value = None
        result = ensure_ollama_available(_config(), wait_timeout=0.2, poll_interval=0.1)
        self.assertFalse(result["ok"])
        self.assertIn("did not become ready", result["error"].lower())

    @mock.patch("cortical.hardware.runner_service.subprocess.Popen")
    def test_remote_endpoint_is_not_started_by_cortical(self, popen: mock.Mock) -> None:
        with mock.patch("cortical.hardware.runner_service._ollama_healthy", return_value=False):
            result = ensure_ollama_available(_config(base_url="https://ollama.example/v1"))
        self.assertFalse(result["ok"])
        self.assertIn("external endpoint", result["error"].lower())
        popen.assert_not_called()

    @mock.patch(
        "cortical.hardware.runner_service.ensure_ollama_available",
        return_value={"ok": False, "error": "Ollama is not installed."},
    )
    @mock.patch("cortical.config.urllib.request.urlopen")
    def test_inference_fails_with_recovery_diagnostic_before_posting(
        self, urlopen: mock.Mock, ensure: mock.Mock
    ) -> None:
        config = copy.deepcopy(DEFAULT_CONFIG)
        with self.assertRaisesRegex(RuntimeError, "Ollama is not installed"):
            invoke_configured_runner("local summary", config=config, record_telemetry=False)
        ensure.assert_called_once()
        urlopen.assert_not_called()

    @mock.patch(
        "cortical.composers.router._ensure_local_router_upstream",
        return_value={"ok": True, "started": True},
    )
    @mock.patch(
        "cortical.composers.router.router_status",
        return_value={"healthy": True, "enabled": True, "url": "http://127.0.0.1:4000/v1"},
    )
    def test_healthy_litellm_router_also_recovers_ollama_upstream(
        self, _status: mock.Mock, ensure_upstream: mock.Mock
    ) -> None:
        from cortical.composers.router import ensure_router_available

        result = ensure_router_available({"router": {"enabled": True}})
        self.assertTrue(result["ok"])
        ensure_upstream.assert_called_once()


if __name__ == "__main__":
    unittest.main()
