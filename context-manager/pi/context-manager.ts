/**
 * Hive context manager — a Pi extension.
 *
 * The thin adapter over `../policy.py`. It owns four hooks and nothing else:
 *
 *   session_start          warm the hive index (out of band, not on the hot path)
 *   context                what the model sees, every request — a STABLE PREFIX
 *   tool_execution_end     observe every finalized call; archive + log the touch
 *   session_before_compact the eviction policy, at the watermark
 *
 * The load-bearing rule (docs/CONTEXT-MANAGER.md, invariant 1): `context` must
 * return an *append-only* list between evictions. Pi says so explicitly — "an
 * unchanged list … retain their cached prefix" — so the KV cache survives. This
 * file is a skeleton: it is correct in shape but has NOT been run against a live
 * provider. That is the 1-day spike (see README): confirm the prefix stays
 * byte-stable and the provider's cache actually hits.
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// ── configuration ────────────────────────────────────────────────────────────
const HIVE = process.env.HIVE_PATH ?? ".";        // the hive this agent reads/writes
const BUDGET = 16_384;                             // the window, in tokens (illustrative)
const HIGH = Math.round(BUDGET * 0.75);            // evict when the paged part crosses this
const LOW = Math.round(BUDGET * 0.5);              // evict down to this
const WORKING_SET = 12;                            // distinct recent loads the policy keeps hot
const THRASH_WINDOW = 8;                           // steps, for the thrash metric

// ── the per-agent state (RAM: ephemeral, never committed to the hive) ────────
const state = {
  objective: "",          // the checkpoint, resident
  index: "",              // the page table (subject names + counts), resident
  working: [] as { handle: string; text: string }[],  // paged knowledge
  activity: [] as string[],                     // append-only tail
  touches: [] as string[],                      // recent loads, for the working set
  // the paging log: [step, "load"|"evict", handle]
  log: [] as [number, "load" | "evict", string][],
  step: 0,
  lastEmitted: "",        // for the stability assertion below
};

// Call the hive (CLI). The stable surface is hive.api (docs/CONTEXT-MANAGER.md).
async function hive(args: string[]): Promise<string> {
  const { stdout } = await import("node:child_process").then(({ execFile }) =>
    new Promise<{ stdout: string }>((res, rej) =>
      execFile("hive", args, { cwd: HIVE, maxBuffer: 1 << 24 }, (e, stdout) =>
        e ? rej(e) : res({ stdout }))),
    ),
  );
  return stdout;
}

function emit(): string {
  // Fixed section order — this is what makes the prefix stable.
  const parts = [state.objective, state.index].filter(Boolean);
  if (state.working.length) parts.push("## Working knowledge\n" + state.working.map((e) => e.text).join("\n"));
  if (state.activity.length) parts.push("## Recent activity\n" + state.activity.join("\n"));
  return parts.join("\n\n");
}

export default function contextManager(pi: ExtensionAPI) {
  pi.on("session_start", async () => {
    // Warm the index out of band so the first hot-path read is fast.
    await hive(["index", "sync"]);
    state.objective = await hive(["checkpoint", "text", process.env.HIVE_PROJECT ?? ""]);
    state.index = await hive(["about"]); // the resident page table: subjects + counts
  });

  pi.on("context", async (event) => {
    const text = emit();
    // The invariant: between evictions the emitted context only grows by a suffix.
    if (state.lastEmitted && !text.startsWith(state.lastEmitted)) {
      // A change that is not a suffix means the prefix moved — the cache is about to bust.
      // Only eviction may do that, and only at the watermark; surface it if it happens here.
      console.error("[hive-cm] prefix changed outside eviction — cache will bust");
    }
    state.lastEmitted = text;
    // Inject the manager's context as a leading system message; leave the
    // conversation (assistant/tool/user) untouched so Pi keeps its cached prefix.
    return { messages: [{ role: "system", content: text }, ...event.messages] };
  });

  pi.on("tool_execution_end", async (event) => {
    // Observe every finalized call (including blocked/failed) and record the touch.
    const handle = `call:${event.toolName}:${event.toolCallId}`;
    state.touches.push(handle);
    state.log.push([++state.step, "load", handle]);
    // Batch-archive the raw result to the hive so it is addressable, not just summarized away.
    if (!event.isError) {
      void hive(["note", `tool ${event.toolName}`, String(event.result).slice(0, 4000), "--under", handle]);
    }
  });

  pi.on("session_before_compact", async (event) => {
    // The eviction policy. `reason` is "manual", "threshold", or "overflow".
    const keep = new Set(state.touches.slice(-WORKING_SET).filter((h, i, a) => a.indexOf(h) === i));
    const working = state.working;
    const before = working.reduce((n, e) => n + e.text.length, 0);
    if (before > HIGH) {
      let total = before;
      for (const entry of working) {
        if (total <= LOW) break;
        if (entry.text.startsWith("[") || keep.has(entry.handle)) continue; // already evicted / hot
        const old = entry.text.length;
        entry.text = `[${entry.handle}] — paged out; hive_read to bring it back`;
        total += entry.text.length - old; // replaced in place
        state.log.push([++state.step, "evict", entry.handle]);
      }
    }
    // A custom summary so compaction keeps the checkpoint, not a lossy transcript.
    return {
      compaction: {
        summary: state.objective,
        firstKeptEntryId: event.preparation.firstKeptEntryId,
        tokensBefore: event.preparation.tokensBefore,
      },
    };
  });

  // The two metrics, on demand (a `hive cm stats` command would call this).
  pi.registerCommand("cm-stats", async () => {
    const faults = state.log.filter(([, k]) => k === "load");
    const evicted = new Set(state.log.filter(([, k]) => k === "evict").map(([, , h]) => h));
    const reloads = faults.filter(([, , h]) => evicted.has(h)).length;
    const forgetting = faults.length ? reloads / faults.length : 0;
    let churn = 0;
    const at = new Map<string, number>();
    for (const [step, kind, h] of state.log) {
      if (kind === "evict") at.set(h, step);
      else if (kind === "load" && at.has(h) && step - (at.get(h) as number) <= THRASH_WINDOW) churn++;
    }
    const thrash = faults.length ? churn / faults.length : 0;
    return `forgetting ${forgetting.toFixed(2)} · thrash ${thrash.toFixed(2)} · ${state.log.length} events`;
  });
}
