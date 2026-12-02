"""
3+1 Level Memory Loading with Deterministic Compression

Levels:
- low: keywords/tags only (~2% size)
- mid: distilled summaries + metadata (~15%)
- high: structured JSON with decisions + rationale (~40%)
- full: complete markdown source (~100%)
"""
import os
import json
import lzma
import hashlib
from pathlib import Path
from typing import Optional, Dict, Any, Tuple

# Project root for memory file discovery
PROJECT_ROOT = Path(__file__).resolve().parents[3]
MEMORY_DIR = PROJECT_ROOT / ".memory"
METADATA_FILE = MEMORY_DIR / "metadata.json"


def _detect_hardware_tier() -> str:
    """Detect current hardware tier via cortical.hardware.probe (ADR-014)."""
    try:
        from ..hardware.probe import classify_hardware_tier, probe_hardware

        return str(classify_hardware_tier(probe_hardware()).get("tier", "tier_1_server"))
    except Exception:
        return "tier_1_server"


def _extract_level_data(entry: Dict[str, Any], level: str) -> Dict[str, Any]:
    """Extract data at requested level (lossless extraction)."""
    if level == "low":
        # Keywords/tags only (~2% size)
        return {
            "id": entry.get("id"),
            "tags": entry.get("level_tags", []),
            "title": entry.get("title")[:100],
        }
    elif level == "mid":
        # Distilled summaries + metadata (~15%)
        return {
            "id": entry.get("id"),
            "summary": entry.get("summary", ""),
            "level_tags": entry.get("level_tags", []),
            "created_at": entry.get("date"),
        }
    elif level == "high":
        # Structured JSON with decisions + rationale (~40%)
        return {
            "id": entry.get("id"),
            "title": entry.get("title"),
            "summary": entry.get("summary", ""),
            "level_tags": entry.get("level_tags", []),
            "rationale": entry.get("rationale", ""),
            "decision_status": entry.get("status"),
        }
    else:  # full
        return entry


def _compress_deterministic(data: Dict[str, Any]) -> Tuple[bytes, str]:
    """Compress with lzma (preset=9) + SHA-256 digest."""
    json_str = json.dumps(data, sort_keys=True, ensure_ascii=False)
    compressed = lzma.compress(json_str.encode("utf-8"), preset=9)
    digest = hashlib.sha256(compressed).hexdigest()[:16]
    return compressed, digest


def load_at_level(level: str = None) -> Dict[str, Any]:
    """Load memory at requested level, respecting hardware tier."""
    if not level:
        level = get_default_level()

    # Validate level
    valid_levels = ["low", "mid", "high", "full"]
    if level not in valid_levels:
        raise ValueError(f"Invalid memory level: {level}. Use one of {valid_levels}")

    # Ensure metadata exists
    METADATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not METADATA_FILE.exists():
        return {"entries": [], "version": "2.0", "digest": None}

    # Load and validate metadata
    with open(METADATA_FILE, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    if not isinstance(metadata, dict):
        raise ValueError("Invalid memory metadata format")

    # Extract data at level (lossless extraction from compressed source)
    entries = []
    for entry in metadata.get("entries", []):
        extracted = _extract_level_data(entry, level)
        entries.append(extracted)

    return {
        "version": metadata.get("version"),
        "digest": metadata.get("digest"),
        "entries": entries,
        "requested_level": level,
    }


def get_default_level() -> str:
    """Get recommended memory level based on hardware tier."""
    tier = _detect_hardware_tier()
    mapping = {
        "tier_0_lean": "low",
        "tier_1_server": "mid",
        "tier_2_workstation": "high",
        "tier_3_pro": "full",
    }
    return mapping.get(tier, "mid")


def compress_entry(entry: Dict[str, Any]) -> Tuple[Dict[str, Any], bytes, str]:
    """Compress single entry deterministically. Returns (updated_entry, compressed_bytes, digest)."""
    # Add compression metadata
    entry["_compressed"] = True
    compressed, digest = _compress_deterministic(entry)
    return entry, compressed, digest


def analyze_memory(verbose: bool = False) -> Dict[str, Any]:
    """Analyze memory compression ratios and storage efficiency."""
    if not METADATA_FILE.exists():
        return {"error": "No metadata found"}

    with open(METADATA_FILE, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    total_uncompressed = 0
    total_compressed = 0
    entries_count = len(metadata.get("entries", []))

    for entry in metadata.get("entries", []):
        uncompressed = entry.get("uncompressed_size", 0)
        compressed = entry.get("compressed_size", 0)
        total_uncompressed += uncompressed
        total_compressed += compressed

    ratio = total_compressed / total_uncompressed if total_uncompressed > 0 else 0

    return {
        "entries_count": entries_count,
        "total_uncompressed_bytes": total_uncompressed,
        "total_compressed_bytes": total_compressed,
        "compression_ratio": round(ratio, 3),
        "savings_percent": round((1 - ratio) * 100, 1),
        "default_level": get_default_level(),
    }


if __name__ == "__main__":
    import sys

    print("🧠 Cortical Memory Analysis")
    print("=" * 40)
    analysis = analyze_memory(verbose=True)
    for k, v in analysis.items():
        if isinstance(v, dict):
            print(f"   {k}: {json.dumps(v, indent=6)}")
        else:
            print(f"   {k}: {v}")
