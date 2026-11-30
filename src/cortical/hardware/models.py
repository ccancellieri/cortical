import platform
import os
import subprocess
from typing import Dict, Any, TypedDict

class FitResult(TypedDict):
    quantization_profile: str
    max_context: int
    confidence_score: float

def get_system_info() -> Dict[str, Any]:
    """
    Detects hardware resources using only the standard library.
    Returns a dictionary containing:
    - total_ram_gb: Total physical RAM
    - has_gpu: Boolean for discrete GPU presence (heuristic)
    - arch: Architecture (e.g., 'Apple Silicon', 'x86_64')
    """
    info = {
        "total_ram_gb": 0,
        "has_gpu": False,
        "arch": "unknown"
    }

    # Architecture detection
    arch = platform.machine().lower()
    if "arm64" in arch or "aarch64" in arch:
        info["arch"] = "Apple_Silicon_or_ARM"
    elif "x86_64" in arch:
        info["arch"] = "x86_64"
    else:
        info["arch"] = arch

    # RAM detection (OS dependent)
    try:
        if platform.system() == "Windows":
            cmd = "wmic computersystem get TotalPhysicalMemory"
            output = subprocess.check_output(cmd, shell=True).decode()
            lines = output.splitlines()
            for line in lines:
                if "TotalPhysicalMemory" in line:
                    raw_mem = line.split()[1].strip()
                    info["total_ram_gb"] = int(raw_mem) / (1024**3)
                    break
        elif platform.system() == "Darwin":
            cmd = ["sysctl", "-n", "hw.memsize"]
            output = subprocess.check_output(cmd).decode().strip()
            info["total_ram_gb"] = int(output) / (1024**3)
        else:
            with open("/proc/meminfo", "r") as f:
                lines = f.readlines()
                for line in lines:
                    if "MemTotal" in line:
                        raw_mem = line.split()[1].strip()
                        info["total_ram_gb"] = int(raw_mem) / (1024**2) # KB to GB
                        break
    except Exception:
        info["total_ram_gb"] = 0

    # GPU Detection (Simplified heuristic)
    try:
        if platform.system() == "Windows":
            gpu_check = subprocess.check_output("nvidia-smi", shell=True, stderr=subprocess.STDOUT)
            info["has_gpu"] = "NVIDIA" in gpu_check.decode()
        elif platform.system() == "Darwin":
            info["has_gpu"] = True if "Apple" in platform.mac_platform() else False
        else:
            gpu_check = subprocess.check_output(["lspci"], stderr=subprocess.STDOUT).decode()
            info["has_gpu"] = "VGA" in gpu_check or "NVIDIA" in gpu_check
    except:
        info["has_gpu"] = False

    return info

def evaluate_unsloth_fit(hardware_info: Dict[str, Any]) -> FitResult:
    """
    Heuristic Mapping: Correlates memory with Unsloth quantization profiles.
    """
    ram = hardware_info.get("total_ram_gb", 0)
    has_gpu = hardware_info.get("has_gpu", False)
    arch = hardware_info.get("arch", "unknown")

    profile = "UD-IQ2_XXS"
    max_context = 2048
    confidence = 0.5

    if ram >= 32:
        profile = "UD-Q4_K_M"
        max_context = 8192
        confidence = 0.9
    elif ram >= 16:
        if has_gpu:
            profile = "UD-Q3_K_XL"
            max_context = 4096
            confidence = 0.85
        else:
            profile = "UD-Q3_K_XL"
            max_context = 2048
            confidence = 0.7
    elif ram >= 8:
        profile = "UD-IQ2_XXS"
        max_context = 4096
        confidence = 0.75
    else:
        profile = "UD-IQ2_XXS"
        max_context = 1024
        confidence = 0.4

    if "Apple" in arch:
        if ram >= 16:
            max_context += 1024
            confidence += 0.05

    return {
        "quantization_profile": profile,
        "max_context": max_context,
        "confidence_score": min(confidence, 1.0)
    }
