"""On-demand lifecycle recovery for the local Ollama runner."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

from ..config import DEFAULT_CONFIG, resolve_active_runner_endpoint


def _ollama_healthy(base_url: str, timeout: float = 0.7) -> bool:
    request = urllib.request.Request(f"{base_url.rstrip('/')}/api/tags", method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return isinstance(payload, dict) and isinstance(payload.get("models", []), list)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def _local_ollama_bind(base_url: str) -> Optional[str]:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return None
    host = f"[{parsed.hostname}]" if parsed.hostname == "::1" else parsed.hostname
    return f"{host}:{parsed.port or 11434}"


def _popen_options(log_file: Any, ollama_host: str) -> dict[str, Any]:
    env = os.environ.copy()
    env["OLLAMA_HOST"] = ollama_host
    options: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": log_file,
        "stderr": subprocess.STDOUT,
        "env": env,
    }
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        options["start_new_session"] = True
    return options


def _resolve_ollama_binary() -> Optional[str]:
    found = shutil.which("ollama")
    if found:
        return found
    candidates = ["/opt/homebrew/bin/ollama", "/usr/local/bin/ollama", "/usr/bin/ollama"]
    if sys.platform == "darwin":
        candidates.append("/Applications/Ollama.app/Contents/Resources/ollama")
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        candidates.append(str(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama.exe"))
    for candidate in candidates:
        path = Path(candidate)
        if path.is_file() and (os.name == "nt" or os.access(path, os.X_OK)):
            return str(path)
    return None


def ensure_ollama_available(
    config: Optional[dict[str, Any]] = None,
    *,
    runner_name: str = "ollama",
    wait_timeout: float = 10.0,
    poll_interval: float = 0.25,
) -> dict[str, Any]:
    """Reuses a healthy Ollama endpoint or starts installed Ollama when enabled and local."""
    cfg = config or DEFAULT_CONFIG
    runners = cfg.get("runners") or {}
    runner = dict(runners.get(runner_name) or DEFAULT_CONFIG["runners"].get(runner_name) or {})
    _, _, base_url = resolve_active_runner_endpoint(cfg, runner_name=runner_name, v1=False)
    if _ollama_healthy(base_url):
        return {"ok": True, "started": False, "managed_externally": True, "managed_by": "external_or_manual"}
    if not runner.get("enabled", False):
        return {"ok": False, "started": False, "error": "Ollama is disabled in Cortical runner settings."}
    ollama_host = _local_ollama_bind(base_url)
    if not ollama_host:
        return {"ok": False, "started": False, "error": "Ollama external endpoint; Cortical will not start it."}
    binary = _resolve_ollama_binary()
    if not binary:
        return {"ok": False, "started": False, "error": "Ollama is not installed; install it or start its external service."}

    try:
        process = subprocess.Popen([binary, "serve"], **_popen_options(subprocess.DEVNULL, ollama_host))
    except OSError as exc:
        return {"ok": False, "started": False, "error": f"Could not start Ollama: {exc}"}

    attempts = max(1, int(wait_timeout / max(0.05, poll_interval)) + 1)
    for _ in range(attempts):
        if _ollama_healthy(base_url):
            return {"ok": True, "started": True, "managed_by": "cortical", "pid": process.pid}
        if process.poll() is not None:
            break
        time.sleep(max(0.05, poll_interval))
    return {
        "ok": False,
        "started": False,
        "managed_by": "cortical",
        "error": f"Ollama did not become ready at {base_url} within {wait_timeout:g}s.",
    }


def _colibri_healthy(base_url: str, timeout: float = 0.5) -> bool:
    try:
        req = urllib.request.Request(f"{base_url.rstrip('/')}/v1/models", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:  # noqa: BLE001
        return False


def ensure_colibri_available(
    config: Optional[dict[str, Any]] = None,
    *,
    wait_timeout: float = 15.0,
    poll_interval: float = 0.3,
) -> dict[str, Any]:
    """Reuses a healthy Colibri endpoint or starts local Colibri when installed."""
    cfg = config or DEFAULT_CONFIG
    _, _, base_url = resolve_active_runner_endpoint(cfg, runner_name="openai_compatible", v1=False)
    if _colibri_healthy(base_url):
        return {"ok": True, "started": False, "managed_by": "external_or_manual"}
    coli_bin = shutil.which("coli") or str(Path.home() / "work" / "code" / "colibri" / "c" / "coli")
    if not Path(coli_bin).is_file():
        return {"ok": False, "started": False, "error": "Colibri binary (coli) not found."}
    model_dir = str(Path.home() / "colibri-models" / "qwen4-35b-iq3")
    if not Path(model_dir).is_dir():
        return {"ok": False, "started": False, "error": f"Colibri model dir not found: {model_dir}"}
    ctx = str(int((cfg.get("orchestrator") or {}).get("fixed_num_ctx") or 16384))
    cmd = [
        coli_bin, "web", "--model", model_dir, "--ram", "10", "--cap", "2",
        "--ctx", ctx, "--policy", "experimental-fast", "--no-think",
        "--host", "127.0.0.1", "--port", "8001", "--no-browser",
    ]
    try:
        proc = subprocess.Popen(cmd, cwd=str(Path(coli_bin).parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        return {"ok": False, "started": False, "error": f"Could not start Colibri: {exc}"}
    for _ in range(max(1, int(wait_timeout / max(0.1, poll_interval)) + 1)):
        if _colibri_healthy(base_url):
            return {"ok": True, "started": True, "managed_by": "cortical", "pid": proc.pid}
        if proc.poll() is not None:
            break
        time.sleep(max(0.1, poll_interval))
    return {"ok": False, "started": False, "managed_by": "cortical", "error": f"Colibri did not become ready at {base_url} within {wait_timeout:g}s."}
