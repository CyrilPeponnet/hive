# Hive context manager

The context manager from [docs/CONTEXT-MANAGER.md](../docs/CONTEXT-MANAGER.md), built as a
**separate consumer of hive** — not part of it. Hive is the disk (shared persistent memory);
this is the per-agent runtime (RAM + the virtual-memory manager). It keeps its own state in
memory (the working set, the paging log) and never commits that state to the hive; it only
reads and writes *knowledge* through hive's stable API.

Keeping it here, out of `hive/`, is the point: the harness-specific adapter (a Pi extension,
later others) does not bloat the harness-independent notebook.

## What is built, and what is a skeleton

- **`policy.py` — built and tested.** The eviction and retrieval policy, in pure logic with no
  model and no harness: the window's sections, the **stable-prefix** rule, working-set eviction,
  and the **two metrics** (forgetting rate, thrash rate). `tests/test_policy.py` validates it on
  synthetic paging logs. This is the "hardest open problem" and the part that can be checked
  without a model in the loop.
- **`pi/context-manager.ts` — a skeleton.** The Pi extension: the four hooks
  (`session_start`, `context`, `tool_execution_end`, `session_before_compact`), wired to hive's
  CLI and shaped to keep the prefix stable. It is correct in shape but **has not been run
  against a live provider**.

## The one thing to verify before building more: the stable-prefix spike

The whole local-inference benefit rests on the KV cache staying warm, which rests on `context`
returning an **append-only** list between evictions. Pi's docs say an unchanged list retains the
cached prefix — but that has to be *observed*, not assumed. The spike (roughly a day):

1. Load `pi/context-manager.ts` as an extension in a pi session against a provider that reports
   cache stats.
2. Run a short task; on each request, check that the provider's **cache-read tokens rise and
   cache-write tokens stay flat** turn-to-turn (the prefix is stable).
3. Trigger an eviction at the watermark; confirm the cache busts **once**, then goes flat again.

If the prefix is not staying stable, the extension is reordering or rewriting something — find
what, and the policy is not worth building on until it is fixed. If it is stable, build the rest.

## The two metrics

Read from the paging log (`/cm-stats` in the skeleton, `PagingLog` in `policy.py`):

- **Forgetting rate** — the share of loads that re-load a handle evicted earlier. High = the
  policy evicts things the task then needs (it keeps the wrong items resident).
- **Thrash rate** — the share of loads that re-fault a handle evicted within the last *N* steps.
  High = the working set is larger than the resident allowance, so the same hot items churn.

Both are computed from events the *model* produces (what it loaded and evicted); the policy
decides and is measured. That split is what makes the policy testable without a model.

## Building on it

The natural next step, once the spike passes, is to run a **real task** end-to-end (a model in
the loop) and read the two metrics — the synthetic tests prove the logic, the real task proves
the policy is *good*. Then the phase-aware budget (the sections shift between execute and
recall) and the cross-agent freshness of the resident index.

Cross-machine sync and task claiming are deliberately out of scope here: they are properties of
the *hive substrate* (git has no distributed lock, no leases), not of the context manager.
