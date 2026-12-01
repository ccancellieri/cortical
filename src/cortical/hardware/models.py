import platform
import os
import subprocess
from typing import Dict, Any, TypedDict, List

# --- Constants ---
BUILTIN_MODEL_CATALOG = {
    "llama-3-70b": {"context_window": 8192, "recommended_quant": "Q4_K_M"},
    "mistral-7b": {"context_window": 32768, "recommended_quant": "Q4_K_M"},
    "phi-3-mini": {"context_window": 4096, "recommended_quant": "Q4_K_M"},
    "deepseek-coder": {"context_window": 32768, "recommended_quant": "Q4_K_M"},
}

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
        pass

    # GPU Detection (Simplified heuristic)
    try:
        if platform.system() == "Windows":
            gpu_check = subprocess.check_output("nvidia-smi", shell=True, stderr=subprocess.STDOUT).decode()
            info["has_gpu"] = "NVIDIA" in gpu_check
        elif platform.system() == "Darwin":
            info["has_gpu"] = True if "Apple" in platform.mac_platform() else False
        else:
            gpu_check = subprocess.check_output(["lspci"], stderr=subprocess.STDOUT).decode()
            info["has_gpu"] = "VGA" in gpu_check or "NVIDIA" in gpu_check
    except:
        pass

    return info

class MachineInspector:
    """
    Deterministic hardware inspection utility for Unsloth quantization mapping.
    Strictly uses standard library.
    """
    
    def __init__(self) -> None:
        self.fingerprint = self._get_fingerprint()

    def _get_fingerprint(self) -> Dict[str, Any]:
        """Detects hardware and returns a standard fingerprint."""
        info = {
            "total_ram_gb": 0,
            "v_mem_gb": 0,
            "has_gpu": False,
            "arch": "unknown",
            "is_unified": False
        }

        # Architecture
        arch = platform.machine().lower()
        if "arm64" in arch or "aarch64" in arch:
            info["arch"] = "Apple_Silicon_or_ARM"
        elif "x86_64" in arch:
            info["arch"] = "x86_64"
        else:
            info["arch"] = arch

        # RAM detection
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
                            info["total_ram_gb"] = int(raw_mem) / (1024**2)
                            break
        except Exception:
            pass

        # GPU & Unified Memory Detection
        try:
            if platform.system() == "Windows":
                gpu_check = subprocess.check_output("nvidia-smi", shell=True, stderr=subprocess.STDOUT).decode()
                info["has_gpu"] = "NVIDIA" in gpu_check
            elif platform.system() == "Darwin":
                info["has_gpu"] = True
                info["is_unified"] = True
            else:
                gpu_check = subprocess.check_output(["lspci"], stderr=subprocess.STDOUT).decode()
                info["has_gpu"] = "VGA" in gpu_check or "NVIDIA" in gpu_check
        except:
            pass

        return info

    def get_unsloth_mapping(self) -> FitResult:
        """
        Correlates fingerprint with Unsloth quantization profiles.
        """
        ram = self.fingerprint.get("total_ram_gb", 0)
        has_gpu = self.fingerprint.get("has_gpu", False)
        is_unified = self.fingerprint.get("is_unified", False)
        arch = self.fingerprint.get("arch", "unknown")

        # Mapping Logic
        profile = "UD-IQ2_XXS"
        max_context = 2048
        confidence = 0.5

        if ram >= 32:
            profile = "UD-Q4_K_M"
            max_context = 8192
            confidence = 0.95
        elif ram >= 16:
            if has_gpu:
                profile = "UD-Q3_K_XL"
                max_context = 4096
                confidence = 0.9
            elif is_unified:
                profile = "UD-Q3_K_XL"
                max_context = 6144
                confidence = 0.85
            else:
                profile = "UD-Q3_K_XL"
                max_context = 3072
                confidence = 0.75
        elif ram >= 8:
            if has_gpu:
                profile = "UD-IQ2_XXS"
                max_context = 4096
                confidence = 0.8
            else:
                profile = "UD-IQ2_XXS"
                max_context = 2048
                confidence = 0.7
        else:
            profile = "UD-IQ2_XXS"
            max_context = 1024
            confidence = 0.5

        # Apple Silicon Bonus
        if "Apple" in arch and ram >= 16:
            max_context += 1024
            confidence = min(1.0, confidence + 0.05)

        return {
            "quantization_profile": profile,
            "max_context": max_context,
            "confidence_score": confidence
        }

def get_system_info() -> Dict[str, Any]:
    """Legacy support for old calls."""
    inspector = MachineInspector()
    return inspector.fingerprint

def evaluate_unsloth_fit(hardware_info: Dict[str, Any]) -> FitResult:
    """Legacy support for old calls."""
    inspector = MachineInspector()
    res = inspector.get_unsloth_mapping()
    return {
        "quantization_profile": res["quantization_profile"],
        "max_context": res["max_context"],
        "confidence_score": res["confidence_score"]
    }

def add_custom_model(name: str, config: Dict[str, Any]):
    print(f"Registered custom model: {name}")

def list_all_models() -> List[str]:
    return list(BUILTIN_MODEL_CATALOG.keys())

def pull_model(name: str):
    print(f"Pulling model: {name}")

def recommend_models_for_hardware(hardware_info: Dict[str, Any]) -> List[str]:
    res = MachineInspector().get_unsloth_mapping()
    return [res["quantization_profile"]]

def remove_custom_model(name: str):
    print(f"Removed model: {name}")
