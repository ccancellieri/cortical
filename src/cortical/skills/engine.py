"""3-Tier Progressive Disclosure Skill Engine (stdlib-only, zero external deps)."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_INJECTION_PATTERNS = (
    re.compile(r"(?i)ignore\s+(all\s+)?previous\s+instructions"),
    re.compile(r"(?i)system\s*:\s*you\s+are\s+now"),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
)


@dataclass(frozen=True)
class SkillManifest:
    """Tier 1 lightweight metadata (< 20 tokens)."""

    skill_id: str
    category: str
    triggers: tuple[str, ...]
    summary: str
    path: Path
    sha256: str


@dataclass
class SkillRuntimeState:
    """Tracks active Tier 2/3 skills to support deterministic unloading."""

    active_skills: dict[str, str] = field(default_factory=dict)
    active_tools: dict[str, dict[str, Any]] = field(default_factory=dict)

    def unload(self, skill_id: str) -> None:
        self.active_skills.pop(skill_id, None)
        self.active_tools.pop(skill_id, None)


def _sanitize_skill_text(raw: str) -> str:
    """SkillJect defense: strip known prompt-injection delimiters/directives."""
    cleaned = raw
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_DIRECTIVE]", cleaned)
    return cleaned.strip()


def discover_tier1(skills_root: Path) -> list[SkillManifest]:
    """Tier 1: Scan .agents/skills/*/SKILL.md into compact manifests."""
    manifests: list[SkillManifest] = []
    if not skills_root.is_dir():
        return manifests
    for skill_dir in sorted(skills_root.iterdir()):
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            continue
        raw = skill_md.read_text(encoding="utf-8", errors="ignore")
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        first_line = next(
            (ln.strip("# ").strip() for ln in raw.splitlines() if ln.strip() and not ln.startswith("---")),
            skill_dir.name,
        )
        triggers = tuple(w.lower() for w in re.findall(r"[a-z0-9]{3,}", f"{skill_dir.name} {first_line}")[:8])
        manifests.append(
            SkillManifest(
                skill_id=skill_dir.name,
                category="general",
                triggers=triggers,
                summary=first_line[:100],
                path=skill_md,
                sha256=digest,
            )
        )
    return manifests


def route_tier1(query: str, manifests: list[SkillManifest], top_k: int = 3) -> list[SkillManifest]:
    """Retrieve-and-rerank using deterministic token overlap (0 LLM tokens)."""
    q_tokens = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
    if not q_tokens:
        return []
    scored: list[tuple[int, SkillManifest]] = []
    for m in manifests:
        score = len(q_tokens & set(m.triggers))
        if m.skill_id.lower() in query.lower():
            score += 5
        if score > 0:
            scored.append((score, m))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [m for _, m in scored[:top_k]]


def activate_tier2(manifest: SkillManifest, state: SkillRuntimeState) -> str:
    """Tier 2: Load & sanitize SKILL.md on demand; caller calls state.unload() after task."""
    raw = manifest.path.read_text(encoding="utf-8", errors="ignore")
    sanitized = _sanitize_skill_text(raw)
    state.active_skills[manifest.skill_id] = sanitized
    return sanitized
