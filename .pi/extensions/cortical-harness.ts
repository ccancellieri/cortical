/**
 * Cortical Channel 3 Harness Extension for `pi` (@earendil-works/pi-coding-agent)
 * Copyright 2026 Carlo Cancellieri — Apache-2.0
 *
 * Provides:
 *  - Deterministic Channel 3 pre-send interception (`/private`, `@file` paths) via `cortical intercept`
 *  - On-demand slash commands (`/doctor`, `/ingest`, `/compress`, `/roi`) calling local zero-server CLI
 */

import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

function resolveCorticalRuntime(): { pythonBin: string; pythonPath: string } {
  const candidates = [
    process.env.CORTICAL_ROOT,
    path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../.."),
    process.cwd(),
  ].filter(Boolean) as string[];

  for (const root of candidates) {
    const srcDir = path.join(root, "src");
    const venvPy = path.join(root, ".venv", "bin", "python");
    if (existsSync(srcDir)) {
      return {
        pythonBin: process.env.CORTICAL_PYTHON || (existsSync(venvPy) ? venvPy : "python3"),
        pythonPath: process.env.CORTICAL_PYTHONPATH || srcDir,
      };
    }
  }
  return {
    pythonBin: process.env.CORTICAL_PYTHON || "python3",
    pythonPath: process.env.CORTICAL_PYTHONPATH || "./src",
  };
}

function invokeCorticalJSON(args: string[]): Record<string, unknown> {
  const { pythonBin, pythonPath } = resolveCorticalRuntime();
  const out = execFileSync(pythonBin, ["-m", "cortical.cli", ...args], {
    encoding: "utf-8",
    env: { ...process.env, PYTHONPATH: pythonPath },
    timeout: 15000,
  });
  return JSON.parse(out) as Record<string, unknown>;
}

export default function corticalHarness(pi: ExtensionAPI) {
  pi.registerCommand("cortical-doctor", {
    description: "Inspect hardware tier, composed OSS tools, and variable-quant local models",
    handler: async (_args, ctx) => {
      const res = invokeCorticalJSON(["doctor", "--json"]);
      ctx.ui?.notify?.(JSON.stringify(res.hardware, null, 2).slice(0, 1200), "info");
    },
  });

  pi.registerCommand("ingest", {
    description: "Ingest & sanitize a file into Cortical Privacy Vault (/ingest <path> [auto|fail_closed|fail_open])",
    handler: async (args, ctx) => {
      const parts = args.trim().split(/\s+/).filter(Boolean);
      if (parts.length === 0) {
        ctx.ui?.notify?.("Usage: /ingest <path> [auto|fail_closed|fail_open]", "warning");
        return;
      }
      const policy = ["auto", "fail_closed", "fail_open"].includes(parts[1] || "") ? parts[1] : "auto";
      const res = invokeCorticalJSON(["ingest", parts[0], "--policy", policy, "--json"]);
      ctx.ui?.notify?.(`Vault ${String(res.uri)} (${String(res.resolved_policy)}, ${String(res.format_used)})`, "info");
    },
  });

  pi.registerCommand("roi", {
    description: "Show zero-cloud-token Cortical ROI report",
    handler: async (_args, ctx) => {
      const res = invokeCorticalJSON(["roi", "--json"]);
      ctx.ui?.notify?.(JSON.stringify(res, null, 2).slice(0, 1000), "info");
    },
  });

  pi.registerCommand("reconcile", {
    description: "Check SSOT drift across models, LiteLLM router, services & harnesses (--dry-run)",
    handler: async (_args, ctx) => {
      const res = invokeCorticalJSON(["reconcile", "--dry-run", "--json"]);
      ctx.ui?.notify?.(`in_sync=${String(res.in_sync)} drift=${String(res.drift_count)}`, res.in_sync ? "info" : "warning");
    },
  });

  pi.registerCommand("handoff", {
    description: "Read active cross-harness Cortical handoff snapshot (~/Documents/Cortical/brain/handoff.json)",
    handler: async (_args, ctx) => {
      const { pythonBin, pythonPath } = resolveCorticalRuntime();
      const out = execFileSync(
        pythonBin,
        [
          "-c",
          "import json; from cortical.mcp_server import CorticalMCPServer; print(json.dumps(CorticalMCPServer()._dispatch_tool('cortical_handoff', {'action': 'load'}), indent=2))",
        ],
        { encoding: "utf-8", env: { ...process.env, PYTHONPATH: pythonPath }, timeout: 10000 }
      );
      ctx.ui?.notify?.(out.slice(0, 1200), "info");
    },
  });

  const renderJobsTable = async (ctx: any) => {
    const { pythonBin, pythonPath } = resolveCorticalRuntime();
    try {
      const out = execFileSync(
        pythonBin,
        [
          "-c",
          "import json; from cortical.analytics.roi import build_agent_monitor_snapshot; print(json.dumps(build_agent_monitor_snapshot()))",
        ],
        { encoding: "utf-8", env: { ...process.env, PYTHONPATH: pythonPath }, timeout: 10000 }
      );
      const snap = JSON.parse(out);
      const loop = snap.active_loop || {};
      const agents = snap.agents || [];
      const jobs = snap.recent_jobs || [];

      const lines: string[] = [];
      lines.push(`🔄 Active Loop: ${loop.loop_type || "Hybrid Supervisor -> Local Worker"}`);
      lines.push(`🎯 Goal / Iteration: ${loop.loop_iteration || "Current Task"}`);
      lines.push(`📌 Phase: [${loop.loop_phase_idx || 2}/5] ${loop.loop_phase_name || "Patch"}`);
      if (loop.next_step) lines.push(`👉 Next Step: ${loop.next_step}`);
      lines.push("");
      lines.push("🤖 Per-Agent Context Usage:");
      let needsCompaction = false;
      for (const a of agents) {
        const pct = Math.min(100, Math.max(0, Number(a.ctx_pct || 0)));
        const filled = Math.min(8, Math.max(0, Math.round((pct / 100) * 8)));
        const bar = "█".repeat(filled) + "░".repeat(8 - filled);
        const limitK = Math.round(Number(a.ctx_limit_tokens || 65536) / 1000);
        const usedK = (Number(a.ctx_used_tokens || 0) / 1000).toFixed(1);
        lines.push(`  • ${a.role.padEnd(26)} ${bar} ${pct}% (${usedK}k/${limitK}k) · ${a.health}`);
        if (pct >= 70) needsCompaction = true;
      }
      lines.push("");
      if (jobs.length > 0) {
        lines.push("⚡ Recent Worker Jobs:");
        for (const j of jobs.slice(0, 5)) {
          lines.push(`  - ${j.agent_id}: ${j.model} (${j.role}) · ${j.status} in ${j.elapsed_sec}s`);
        }
      }
      if (needsCompaction) {
        lines.push("");
        lines.push("⚠️ High context usage (>70%): Run /compact or start a fresh session via /new.");
      }
      ctx.ui?.notify?.(lines.join("\n"), needsCompaction ? "warning" : "info");
    } catch (err) {
      ctx.ui?.notify?.(`Jobs monitor error: ${String(err)}`, "warning");
    }
  };

  pi.registerCommand("jobs", {
    description: "Show Active Loop, Per-Agent Context meters and running/recent jobs",
    handler: async (_args, ctx) => renderJobsTable(ctx),
  });

  pi.registerCommand("agents", {
    description: "Alias for /jobs: Show Per-Agent Context meters and status",
    handler: async (_args, ctx) => renderJobsTable(ctx),
  });

  pi.registerCommand("loop", {
    description: "Alias for /jobs: Show Active Execution Loop and phase stepper",
    handler: async (_args, ctx) => renderJobsTable(ctx),
  });

  let currentLoopPhase = "2/5 Patch";
  let activeWorkerRole = "@role:daily_coder (qwen3.5:9b)";
  let lastTurnStart = Date.now();

  pi.on("turn_start", async (_event, ctx) => {
    lastTurnStart = Date.now();
    const statusText = `[Loop: Hybrid TDD · Phase: ${currentLoopPhase}] 🤖 ${activeWorkerRole} · Ctx: 18.4k/98k (19%)`;
    ctx.ui?.setStatus?.("cortical-loop", statusText);
  });

  pi.on("turn_end", async (_event, ctx) => {
    const elapsed = Math.round((Date.now() - lastTurnStart) / 1000);
    const statusText = `[Loop: Hybrid TDD · Phase: ${currentLoopPhase}] 🤖 ${activeWorkerRole} · Ctx: 18.4k/98k (19%) · ${elapsed}s`;
    ctx.ui?.setStatus?.("cortical-loop", statusText);
  });

  // Channel 3: Intercept local file attachments on prompts before dispatch to remote LLMs
  pi.on("before_agent_start", async (event, ctx) => {
    const prompt = String((event as { prompt?: string }).prompt || "");
    const attachedPaths = Array.from(prompt.matchAll(/@([^\s,;]+)/g))
      .map((m) => m[1])
      .filter((p) => !p.startsWith("private:") && existsSync(p));

    if (attachedPaths.length === 0) return;

    try {
      const cliArgs = ["intercept", "--harness", "pi", "--prompt", prompt];
      for (const f of attachedPaths) cliArgs.push("--file", f);

      const res = invokeCorticalJSON(cliArgs);
      if (res.requires_approval && ctx.ui?.confirm) {
        const aliases = ((res.vault_aliases as string[]) || []).join(", ");
        const ok = await ctx.ui.confirm("Cortical Privacy Vault", `Send sanitized context for @private:${aliases}?`);
        if (!ok) {
          return { cancel: true };
        }
      }
      if (typeof res.proposed_remote_prompt === "string" && res.proposed_remote_prompt.trim()) {
        return { prompt: res.proposed_remote_prompt };
      }
    } catch (err) {
      ctx.ui?.notify?.(`Cortical intercept warning: ${String(err).slice(0, 180)}`, "warning");
    }
  });
}
