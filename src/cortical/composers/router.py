"""Managed Local HTTP Router (LiteLLM Proxy) installer, config generator & lifecycle control."""

from __future__ import annotations

import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from ..config import default_data_dir, load_cortical_config, resolve_active_runner_endpoint, resolve_orchestrator_spec, save_cortical_config
from ..hardware.context_window import DEFAULT_MODEL_CONTEXT_WINDOWS, compute_adaptive_timeout, compute_dynamic_num_ctx


def _router_port(config: dict[str, Any]) -> int:
    base = str(((config.get("router") or {}).get("base_url")) or "http://127.0.0.1:4000/v1")
    parsed = urlparse(base)
    return int(parsed.port or 4000)


def _router_host(config: dict[str, Any]) -> str:
    base = str(((config.get("router") or {}).get("base_url")) or "http://127.0.0.1:4000/v1")
    parsed = urlparse(base)
    return str(parsed.hostname or "127.0.0.1")


def _litellm_works(bin_path: str) -> bool:
    """Checks that `litellm` binary exists and has `[proxy]` dependencies installed."""
    py = Path(bin_path).parent / "python"
    if not py.is_file():
        py = Path(bin_path).parent / "python3"
    if py.is_file():
        chk = subprocess.run(
            [str(py), "-c", "import litellm, fastapi_sso, uvicorn"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return chk.returncode == 0
    res = subprocess.run([bin_path, "--help"], capture_output=True, text=True, timeout=15)
    return res.returncode == 0


def resolve_router_bin(data_dir: Optional[Path] = None) -> Optional[str]:
    dd = Path(data_dir or default_data_dir())
    venv_bin = dd / ".router_venv" / ("Scripts" if os.name == "nt" else "bin") / ("litellm.exe" if os.name == "nt" else "litellm")
    if venv_bin.is_file() and _litellm_works(str(venv_bin)):
        return str(venv_bin)
    sys_bin = shutil.which("litellm")
    if sys_bin and _litellm_works(sys_bin):
        return sys_bin
    return None


def ensure_litellm_installed(data_dir: Optional[Path] = None) -> dict[str, Any]:
    """Installs `litellm[proxy]` into `<data_dir>/.router_venv` using `uv` or `pip` if missing."""
    dd = Path(data_dir or default_data_dir())
    dd.mkdir(parents=True, exist_ok=True)
    existing = resolve_router_bin(dd)
    if existing:
        return {"ok": True, "bin": existing, "installed_now": False}

    venv_dir = dd / ".router_venv"
    uv_bin = shutil.which("uv")
    if uv_bin:
        if not venv_dir.exists():
            subprocess.run([uv_bin, "venv", str(venv_dir)], check=True, capture_output=True, text=True)
        res = subprocess.run(
            [uv_bin, "pip", "install", "--python", str(venv_dir / "bin" / "python"), "litellm[proxy]"],
            capture_output=True,
            text=True,
        )
    else:
        if not venv_dir.exists():
            subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True, capture_output=True, text=True)
        py = venv_dir / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
        res = subprocess.run(
            [str(py), "-m", "pip", "install", "--quiet", "litellm[proxy]"],
            capture_output=True,
            text=True,
        )
    if res.returncode != 0:
        return {"ok": False, "error": (res.stderr or res.stdout or "Failed to install litellm[proxy]").strip()}
    bin_path = resolve_router_bin(dd)
    return {"ok": bool(bin_path), "bin": bin_path, "installed_now": True}


def _ollama_model_yaml(model_name: str, ollama_model: str, ollama_base: str, num_ctx: int, timeout_sec: int) -> list[str]:
    """Formats one LiteLLM `ollama_chat/` entry with thinking off, keep_alive, dynamic num_ctx & adaptive timeout."""
    return [
        f"  - model_name: {model_name}",
        "    litellm_params:",
        f"      model: ollama_chat/{ollama_model}",
        f"      api_base: {ollama_base}",
        f"      num_ctx: {num_ctx}",
        "      keep_alive: 30m",
        "      reasoning_effort: none",
        f"      timeout: {timeout_sec}",
    ]


def _openai_runner_model_yaml(model_name: str, target_model: str, v1_base: str, timeout_sec: int) -> list[str]:
    """Formats one LiteLLM OpenAI-compatible local runner entry (`unsloth`, `lm_studio`, `llama_cpp`, `mlx_lm`, `vllm`)."""
    return [
        f"  - model_name: {model_name}",
        "    litellm_params:",
        f"      model: openai/{target_model}",
        f"      api_base: {v1_base}",
        "      api_key: local",
        f"      timeout: {timeout_sec}",
    ]


def render_litellm_config_yaml(config: Optional[dict[str, Any]] = None, *, hw: Optional[dict[str, Any]] = None) -> str:
    """Renders deterministic `litellm_config.yaml` mapping Cortical roles, dynamic num_ctx, timeouts & orchestrator."""
    cfg = config or load_cortical_config()
    from ..config import resolve_active_runner_endpoint

    r_name, r_type, _ = resolve_active_runner_endpoint(cfg, v1=False)
    _, _, ollama_base = resolve_active_runner_endpoint(cfg, runner_name=r_name, v1=False)
    _, _, runner_v1_base = resolve_active_runner_endpoint(cfg, runner_name=r_name, v1=True)
    hw_eff = hw or {"total_ram_gb": 16.0, "free_ram_gb": 10.0, "unified_memory": True, "vram_gb": 11.2, "memory_pressure_level": 1}
    orch = resolve_orchestrator_spec(cfg, hw=hw_eff)

    from ..roles import MODEL_ROLES, resolve_role_model

    candidates = [resolve_role_model(r, cfg) for r in ("daily_coder", "deep_reasoner", "router", "fast_coder", "reviewer", "summarizer", "ner", "vision")]
    models = [m for m in dict.fromkeys(candidates) if m]

    def _ctx_and_timeout(mid: str) -> tuple[int, int]:
        base_ctx = DEFAULT_MODEL_CONTEXT_WINDOWS.get(mid, 32768)
        dyn_ctx = compute_dynamic_num_ctx(
            base_ctx,
            mid,
            ram_available_gb=float(hw_eff.get("free_ram_gb") or 10.0),
            vram_gb=float(hw_eff.get("vram_gb") or 11.2),
            unified_memory=bool(hw_eff.get("unified_memory", True)),
            total_ram_gb=float(hw_eff.get("total_ram_gb") or 16.0),
            memory_pressure_level=int(hw_eff.get("memory_pressure_level") or 1),
        )
        return dyn_ctx, compute_adaptive_timeout(mid, num_ctx=dyn_ctx, is_remote=False)

    def _emit_local_entry(alias_name: str, target_m: str) -> list[str]:
        dyn_ctx, t_sec = _ctx_and_timeout(target_m)
        if r_type == "ollama":
            return _ollama_model_yaml(alias_name, target_m, ollama_base, dyn_ctx, t_sec)
        return _openai_runner_model_yaml(alias_name, target_m, runner_v1_base, t_sec)

    lines = ["model_list:"]
    for m in models:
        lines.extend(_emit_local_entry(m, m))

    daily = resolve_role_model("daily_coder", cfg)
    deep = resolve_role_model("deep_reasoner", cfg)
    role_aliases: list[tuple[str, str]] = [("local-default", daily)]
    for rkey, meta in MODEL_ROLES.items():
        if rkey in {"orchestrator", "embedder"}:
            continue
        role_aliases.append((str(meta["alias"]), resolve_role_model(rkey, cfg)))
    for alias, target_m in role_aliases:
        lines.extend(_emit_local_entry(alias, target_m))

    fallbacks: list[str] = []
    if orch["is_remote"] and orch.get("api_key_env"):
        r_model = orch["model"] if "/" in orch["model"] else f"{orch['litellm_prefix']}/{orch['model']}"
        lines.extend([
            "  - model_name: cortical-orchestrator",
            "    litellm_params:",
            f"      model: {r_model}",
            f"      api_key: os.environ/{orch['api_key_env']}",
            f"      timeout: {orch['timeout_sec']}",
        ])
        fallbacks.append('{"cortical-orchestrator": ["cortical-deep", "cortical-fast"]}')
    else:
        o_target = deep if orch["model"] in {"cortical-deep", "cortical-orchestrator", "local-default"} else orch["model"]
        lines.extend(_emit_local_entry("cortical-orchestrator", o_target))

    if os.environ.get("OPENROUTER_API_KEY"):
        or_model = str(((cfg.get("router") or {}).get("openrouter_model")) or "openrouter/google/gemini-2.5-flash")
        lines.extend([
            "  - model_name: cloud-primary",
            "    litellm_params:",
            f"      model: {or_model}",
            "      api_key: os.environ/OPENROUTER_API_KEY",
        ])
        fallbacks.append(f'{{"cloud-primary": ["{daily}"]}}')

    if fallbacks:
        lines.extend([
            "router_settings:",
            f"  fallbacks: [{', '.join(fallbacks)}]",
        ])
    lines.extend([
        "litellm_settings:",
        "  drop_params: true",
        "  num_retries: 2",
        f"  request_timeout: {max(600, int(orch.get('timeout_sec') or 600))}",
        "general_settings:",
        "  dangerously_permit_weak_or_unset_master_key: true",
    ])
    return "\n".join(lines) + "\n"


def write_litellm_config(config: Optional[dict[str, Any]] = None, data_dir: Optional[Path] = None) -> Path:
    """Generates `<data_dir>/litellm_config.yaml` mapping Cortical roles & Ollama models."""
    dd = Path(data_dir or default_data_dir())
    dd.mkdir(parents=True, exist_ok=True)
    out = dd / "litellm_config.yaml"
    out.write_text(render_litellm_config_yaml(config=config), encoding="utf-8")
    return out


def router_status(config: Optional[dict[str, Any]] = None, data_dir: Optional[Path] = None) -> dict[str, Any]:
    cfg = config or load_cortical_config()
    dd = Path(data_dir or default_data_dir())
    host = _router_host(cfg)
    port = _router_port(cfg)
    url = f"http://{host}:{port}/v1/models"
    healthy = False
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            healthy = resp.status == 200
    except Exception:
        healthy = False
    pid_file = dd / "router.pid"
    pid = int(pid_file.read_text().strip()) if pid_file.is_file() and pid_file.read_text().strip().isdigit() else None
    return {
        "enabled": bool((cfg.get("router") or {}).get("enabled", False)),
        "healthy": healthy,
        "url": f"http://{host}:{port}/v1",
        "pid": pid,
        "bin": resolve_router_bin(dd),
        "config_yaml": str(dd / "litellm_config.yaml"),
    }


def ensure_router_available(config: Optional[dict[str, Any]] = None, data_dir: Optional[Path] = None) -> dict[str, Any]:
    """Uses a healthy external router or starts Cortical's installed router when enabled."""
    cfg = config or load_cortical_config()
    status = router_status(cfg, data_dir)
    if status["healthy"]:
        if status["enabled"]:
            upstream = _ensure_local_router_upstream(cfg)
            if not upstream.get("ok"):
                return {"ok": False, "started": False, "error": upstream.get("error"), **status}
        external_owner = not (sys.platform == "darwin" and _launch_agent_path().is_file())
        status.update({
            "ok": True,
            "started": False,
            "managed_externally": external_owner,
            "managed_by": "external_or_manual" if external_owner else "launchd",
        })
        return status
    if not bool((cfg.get("router") or {}).get("enabled", False)):
        return {"ok": False, "started": False, "error": "Router is disabled in Cortical configuration.", **status}
    if not resolve_router_bin(data_dir):
        return {"ok": False, "started": False, "error": "LiteLLM is not installed; run `cortical router setup` first.", **status}
    started = start_router(cfg, data_dir, enable_in_config=False)
    started["started"] = bool(started.get("ok") and not started.get("already_running"))
    started["managed_externally"] = False
    return started


def _ensure_local_router_upstream(config: dict[str, Any]) -> dict[str, Any]:
    runner_name, runner_type, _ = resolve_active_runner_endpoint(config, v1=False)
    if runner_type != "ollama":
        return {"ok": True, "started": False, "skipped": True}
    from ..hardware.runner_service import ensure_ollama_available

    return ensure_ollama_available(config, runner_name=runner_name)


def _start_installed_router_service(config: dict[str, Any], data_dir: Path, host: str, port: int, service_path: Path) -> dict[str, Any]:
    loaded = subprocess.run(["launchctl", "print", _launchd_target()], capture_output=True, text=True)
    if loaded.returncode:
        launch = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(service_path)], capture_output=True, text=True)
    elif "state = running" in loaded.stdout:
        launch = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
    else:
        launch = subprocess.run(["launchctl", "kickstart", "-k", _launchd_target()], capture_output=True, text=True)
    if launch.returncode:
        return {"ok": False, "error": (launch.stderr or launch.stdout).strip(), **router_status(config, data_dir)}
    for _ in range(25):
        time.sleep(0.4)
        status = router_status(config, data_dir)
        if status["healthy"]:
            return {"ok": True, "already_running": False, "managed_by_service": True, **status}
    return {"ok": False, "error": f"Router service failed to become healthy on {host}:{port}", **router_status(config, data_dir)}


def start_router(config: Optional[dict[str, Any]] = None, data_dir: Optional[Path] = None, *, enable_in_config: bool = True) -> dict[str, Any]:
    cfg = config or load_cortical_config()
    dd = Path(data_dir or default_data_dir())
    inst = ensure_litellm_installed(dd)
    if not inst.get("ok"):
        return inst
    cfg_yaml = write_litellm_config(cfg, dd)
    if enable_in_config:
        cfg.setdefault("router", {})
        cfg["router"]["enabled"] = True
        cfg["router"]["provider"] = "litellm"
        save_cortical_config(cfg)

    upstream = _ensure_local_router_upstream(cfg)
    if not upstream.get("ok"):
        return {"ok": False, "error": f"Router upstream unavailable: {upstream.get('error') or 'unknown error'}"}

    st = router_status(cfg, dd)
    if st["healthy"]:
        return {"ok": True, "already_running": True, **st}

    host = _router_host(cfg)
    port = _router_port(cfg)
    service_path = _launch_agent_path()
    if sys.platform == "darwin" and service_path.is_file():
        return _start_installed_router_service(cfg, dd, host, port, service_path)

    log_path = dd / "router.log"
    with log_path.open("a", encoding="utf-8") as logf:
        proc = subprocess.Popen(
            [str(inst["bin"]), "--config", str(cfg_yaml), "--host", host, "--port", str(port)],
            stdout=logf,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (dd / "router.pid").write_text(str(proc.pid), encoding="utf-8")

    for _ in range(25):
        time.sleep(0.4)
        if router_status(cfg, dd)["healthy"]:
            return {"ok": True, "already_running": False, **router_status(cfg, dd)}
        if proc.poll() is not None:
            break
    tail = log_path.read_text(encoding="utf-8", errors="ignore")[-800:] if log_path.is_file() else ""
    return {"ok": False, "error": f"Router failed to become healthy on {host}:{port}", "log_tail": tail}


def stop_router(data_dir: Optional[Path] = None) -> dict[str, Any]:
    if sys.platform == "darwin" and _launch_agent_path().is_file():
        proc = subprocess.run(["launchctl", "bootout", _launchd_target()], capture_output=True, text=True)
        return {"ok": proc.returncode == 0, "stopped": proc.returncode == 0, "managed_by_service": True, "error": (proc.stderr or proc.stdout).strip() if proc.returncode else ""}
    dd = Path(data_dir or default_data_dir())
    pid_file = dd / "router.pid"
    if not pid_file.is_file():
        return {"ok": True, "stopped": False, "reason": "No router.pid"}
    raw = pid_file.read_text().strip()
    if raw.isdigit():
        try:
            os.kill(int(raw), signal.SIGTERM)
        except ProcessLookupError:
            pass
    pid_file.unlink(missing_ok=True)
    return {"ok": True, "stopped": True, "pid": raw}


ROUTER_LAUNCHD_LABEL = "com.cortical.router"


def _launch_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{ROUTER_LAUNCHD_LABEL}.plist"


def _launch_service_data_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / "Cortical" / "router"


def _launchd_target() -> str:
    return f"gui/{os.getuid()}/{ROUTER_LAUNCHD_LABEL}"


def _write_router_launch_agent(bin_path: str, config_path: Path, service_dir: Path, host: str, port: int) -> Path:
    plist_path = _launch_agent_path()
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    service_dir.mkdir(parents=True, exist_ok=True)
    log_path = service_dir / "router.log"
    service = {
        "Label": ROUTER_LAUNCHD_LABEL,
        "ProgramArguments": ["/usr/bin/env", "LITELLM_DANGEROUSLY_PERMIT_WEAK_OR_UNSET_MASTER_KEY=true", bin_path,
                             "--config", str(config_path), "--host", host, "--port", str(port)],
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10,
        "WorkingDirectory": str(service_dir), "StandardOutPath": str(log_path), "StandardErrorPath": str(log_path),
    }
    plist_path.write_bytes(plistlib.dumps(service))
    return plist_path


def router_service_status(data_dir: Optional[Path] = None) -> dict[str, Any]:
    """Reports whether the macOS login service is installed and loaded."""
    if sys.platform != "darwin":
        return {"ok": False, "supported": False, "error": "Cortical router service management currently supports macOS only."}
    plist_path = _launch_agent_path()
    loaded = False
    if plist_path.is_file():
        proc = subprocess.run(["launchctl", "print", _launchd_target()], capture_output=True, text=True)
        loaded = proc.returncode == 0
    status = router_status(data_dir=data_dir)
    manager = "launchd" if loaded else ("external_or_manual" if status["healthy"] else "none")
    return {
        "ok": True,
        "supported": True,
        "installed": plist_path.is_file(),
        "loaded": loaded,
        "healthy": status["healthy"],
        "managed_by": manager,
        "url": status["url"],
        "plist": str(plist_path),
    }


def install_router_service(config: Optional[dict[str, Any]] = None, data_dir: Optional[Path] = None) -> dict[str, Any]:
    """Installs a per-user launchd agent that starts and keeps LiteLLM available."""
    if sys.platform != "darwin":
        return {"ok": False, "supported": False, "error": "Cortical router service management currently supports macOS only."}
    cfg = config or load_cortical_config()
    dd = Path(data_dir or default_data_dir())
    inst = ensure_litellm_installed(dd)
    if not inst.get("ok"):
        return inst
    service_dir = _launch_service_data_dir()
    cfg_yaml = write_litellm_config(cfg, service_dir)
    cfg.setdefault("router", {})
    cfg["router"]["enabled"] = True
    cfg["router"]["provider"] = "litellm"
    save_cortical_config(cfg)

    host = _router_host(cfg)
    port = _router_port(cfg)
    plist_path = _write_router_launch_agent(str(inst["bin"]), cfg_yaml, service_dir, host, port)
    subprocess.run(["launchctl", "bootout", _launchd_target()], capture_output=True, text=True)
    proc = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist_path)], capture_output=True, text=True)
    if proc.returncode:
        return {"ok": False, "installed": True, "error": (proc.stderr or proc.stdout).strip(), "plist": str(plist_path)}
    for _ in range(25):
        time.sleep(0.4)
        status = router_status(cfg, dd)
        if status["healthy"]:
            return {"ok": True, "installed": True, "loaded": True, "healthy": True, "plist": str(plist_path), "url": status["url"]}
    return {
        "ok": False,
        "installed": True,
        "loaded": True,
        "healthy": False,
        "error": f"Router service did not become healthy on {host}:{port}",
        "plist": str(plist_path),
    }


def uninstall_router_service() -> dict[str, Any]:
    """Unloads and removes the per-user macOS router service."""
    if sys.platform != "darwin":
        return {"ok": False, "supported": False, "error": "Cortical router service management currently supports macOS only."}
    plist_path = _launch_agent_path()
    loaded = subprocess.run(["launchctl", "print", _launchd_target()], capture_output=True, text=True)
    proc = subprocess.run(["launchctl", "bootout", _launchd_target()], capture_output=True, text=True) if loaded.returncode == 0 else None
    existed = plist_path.is_file()
    if proc is not None and proc.returncode:
        return {"ok": False, "installed": existed, "error": (proc.stderr or proc.stdout).strip(), "plist": str(plist_path)}
    plist_path.unlink(missing_ok=True)
    return {
        "ok": proc is None or proc.returncode == 0,
        "installed": False,
        "unloaded": proc is not None and proc.returncode == 0,
        "plist": str(plist_path),
        "removed": existed,
    }
