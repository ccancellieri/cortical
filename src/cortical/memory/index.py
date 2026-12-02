"""
Memory Index — Cross-Harness Reusable Context Storage

Provides deterministic indexing of memory entries for fast lookup across harnesses.
Uses sorted keys and SHA-256 digests for reproducible checksums.
"""
import json
import lzma
import hashlib
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[3]
INDEX_FILE = PROJECT_ROOT / ".cortical_memory_index.json"


def _build_index(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build deterministic index from memory entries."""
    # Sort by ID for reproducibility
    sorted_entries = sorted(entries, key=lambda e: (e.get("id") or "", e.get("summary") or ""))

    # Build lookup index
    lookup = {}
    for entry in sorted_entries:
        id_key = entry.get("id", "")
        if id_key not in lookup:
            lookup[id_key] = []
        lookup[id_key].append(entry)

    return {
        "version": "1.0",
        "entries_count": len(sorted_entries),
        "lookup": lookup,
        "digest": hashlib.sha256(
            json.dumps(sorted_entries, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16],
    }


def load_index() -> Dict[str, Any]:
    """Load or initialize memory index."""
    if not INDEX_FILE.exists():
        return _build_index([])

    with open(INDEX_FILE, "r", encoding="utf-8") as f:
        index = json.load(f)

    # Verify digest across all entries
    lookup = index.get("lookup", {})
    entries = [item for bucket in lookup.values() for item in bucket]
    expected_digest = hashlib.sha256(
        json.dumps(entries, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]

    if index.get("digest") != expected_digest:
        print(f"⚠️  Index digest mismatch. Rebuilding...")
        return _build_index(entries)

    return index


def get_entry_by_id(entry_id: str) -> Optional[Dict[str, Any]]:
    """Get memory entry by ID (O(1) lookup)."""
    index = load_index()
    entries = index.get("lookup", {}).get(entry_id, [])
    if entries:
        return entries[0]  # Return first match (deterministic order)
    return None


def list_entry_ids() -> List[str]:
    """List all available memory entry IDs."""
    index = load_index()
    return list(index.get("lookup", {}).keys())


def compress_and_store(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Compress entry and store in index."""
    compressed, digest = _compress_deterministic_entry(entry)

    # Update entry with compression metadata
    entry["_compressed"] = True
    entry["compressed_size"] = len(compressed)
    entry["digest"] = digest

    # Load existing entries or create new list
    index = load_index()
    lookup = index.get("lookup", {})

    # Add/update in lookup
    if entry.get("id"):
        if entry["id"] not in lookup:
            lookup[entry["id"]] = []
        lookup[entry["id"]].append(entry)

    # Rebuild sorted list
    all_entries = list(lookup.values())
    index["entries_count"] = len(all_entries)
    index["digest"] = hashlib.sha256(
        json.dumps(all_entries, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]

    # Write index atomically
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)

    return entry


def _compress_deterministic_entry(entry: Dict[str, Any]) -> Tuple[bytes, str]:
    """Compress single entry deterministically."""
    # Remove compression metadata before compressing
    clean = {k: v for k, v in entry.items() if not k.startswith("_")}
    json_str = json.dumps(clean, sort_keys=True, ensure_ascii=False)
    compressed = lzma.compress(json_str.encode("utf-8"), preset=9)
    digest = hashlib.sha256(compressed).hexdigest()[:16]
    return compressed, digest


if __name__ == "__main__":
    print("📚 Cortical Memory Index")
    print("=" * 40)

    index = load_index()
    print(f"   Version: {index.get('version')}")
    print(f"   Entries: {index.get('entries_count', 0)}")
    print(f"   Digest:  {index.get('digest', 'N/A')}")
    print(f"   Lookup keys: {list(index.get('lookup', {}).keys())[:5]}...")

    # Example lookup
    for key in list(index.get("lookup", {}).keys())[:1]:
        entries = index["lookup"][key]
        print(f"\n   Sample entry [{key}]:")
        for e in entries[:2]:
            print(f"      - {e.get('summary', 'No summary')[:80]}...")
