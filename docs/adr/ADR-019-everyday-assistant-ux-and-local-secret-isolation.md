# ADR-019: Everyday Private Assistant UX, Zero-Config Workspace & Local-Only Secret Isolation

- **Status:** Accepted
- **Date:** 2026-11-26
- **Scope:** Core UX, Privacy Vault, Zero-Server Dashboard (`docs/settings.html`)
- **GitHub Issue:** Tracked under `[ADR-019]` epic & atomic sub-issues

---

## 1. Context & Problem Statement

Cortical's previous dashboard iterations (`zero_server_ui.py` / `docs/settings.html`) evolved as an engineering console:
- Hardcoded hardware demo presets (`Preset A / Preset B / Preset C`), fake sample seeds, and hardcoded model tags clutter the landing view.
- Infrastructure jargon (`num_ctx`, `Tier 1B`, `TOON`, `Merkle`, `RBAC`, `fail_closed`) confronts non-technical everyday users before they can drop a single file.
- Users must manually configure workspace paths before dropping personal folders, saving concepts, or curating reusable skills.
- Passwords, credentials, and secrets (`.env`, private keys, password exports/notes) need a hard, non-bypassable local-only class that **never** generates cloud-shareable summaries and **never** leaves the machine.

## 2. Decision

### 2.1 Three-Pillar Everyday Information Architecture
Replace the technical overview landing view with a calm, 3-pillar Everyday Assistant workspace driven dynamically by real detected state:

1. **Drop & Protect (Files, Folders & Local-Only Passwords)**
   - Automatically backed by `~/Documents/Cortical` (`inbox/`, `vault/`, `brain/`, `skills/`) when no workspace is configured.
   - Auto-classifies passwords/credentials/secrets (`.env`, `.pem`, `.key`, `*password*`, `*secret*`, `*credential*`, API tokens, private key blocks) as `secret` / `max_security` (**100% Local Only**).
   - For standard documents, exposes a 1-slider PII anonymizer (`light`, `medium`, `high`) plus custom terms to mask before sharing `@private:<alias>` summaries with external LLMs.
2. **Ask & Act (Everyday Assistant)**
   - 1-click post-ingestion actions on any vault item, concept, or skill: **Ask Local AI**, **Summarize & Anonymize for Cloud (`@private:alias`)** (disabled for secrets), **Turn into Reusable Skill**, and **Propose Next Steps**.
   - Local-first (`$0` cloud cost via `@role:*`); escalates sanitized alias summaries to external LLMs only on explicit request and never for secrets.
3. **Memory, Concepts & Auto-Skills**
   - Live view of real Second Brain concepts, reformulations, suggested next steps, and 1-click `SKILL.md` / tool auto-setup.

All engineering controls (8-harness matrix, TOON benchmarks, raw JSON, ADR tables, role/quantization tuning) move behind a discrete **Developer Console** toggle.

### 2.2 Non-Negotiable Local-Only Secret & Password Guardrail
- In `src/cortical/privacy/vault.py`:
  - `is_secret_or_password_payload(source_name, raw_text)` deterministically detects credential/password files and secret payloads.
  - Any detected secret/password is forced to `profile="max_security"`, `policy="fail_closed"`, `local_only=True`, and `secret_class="secret"`.
  - **Zero cloud-shareable summaries** are generated or stored for secret/password items (`summaries={}`), and `read_resource()` hard-blocks all cloud/remote reads across every tier (`light`, `medium`, `high`, `max`).
  - Only local `@role:*` models via `cortical_local_offload(vault_alias=...)` may process secret items offline.

### 2.3 Zero-Config Default Workspace (`~/Documents/Cortical`)
- In `src/cortical/workspace.py`:
  - `ensure_default_everyday_workspace(base_dir=None)` automatically initializes `~/Documents/Cortical/{inbox,vault,brain,skills}` when unconfigured, so everyday users can drop files and build memory immediately without a setup wizard.

## 3. Consequences
- **Positive:** Everyday users reach first value in seconds; passwords/secrets have an auditable, stdlib-enforced local-only wall; zero hardcoded demo presets remain on the landing screen.
- **Trade-off:** Power users click **Developer Console** once to access harness matrices and low-level tuning.
