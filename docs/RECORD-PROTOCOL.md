# The forced-record protocol

> The context layer's entire value depends on the **record** being good. Every experiment in
> [CONTEXT-MANAGER.md](CONTEXT-MANAGER.md) assumed a perfect recording. This is the design for
> making the recording happen reliably — not by asking the model to "remember to note things,"
> but by making it **concrete, event-triggered, and checkable**.

## Why "just record the important things" fails

You cannot prompt a model to "record the important stuff" and expect it to work: *important* is
exactly the judgment you are trying to offload, and a small model will not spontaneously decide a
finding is worth keeping ([VISION.md](VISION.md)'s open question). Freeform notes are variable —
in the experiments, agent notes ranged 127–451 chars and all happened to be good *because the task
was easy and the model was capable*. The protocol has to take the judgment out of the hot path.

## What "the right things" means

Record content that is **all three** of:
- **expensive to re-derive** — a root cause, a traced interaction (not a line you can re-read);
- **lost by compaction** — exact values (host:ports, config, thresholds) are the #1 thing a lossy
  summary drops. **Secrets are the exception:** a token, key or password is never recorded; the
  record says where it lives (`DATABASE_URL in .env`), never its value ([Governance](CONTEXT-MANAGER.md#governance));
- **needed later** — by the next action, the next agent, or the next session.

If it is cheap to re-derive (just read the file again), do **not** record it — that is what `read`
is for. Recording is for what you would otherwise have to re-derive or lose.

## Core design: split the three jobs

The reliability problem is that one step (the model) is doing three jobs of very different
reliability. Split them:

| job | who | reliability |
|---|---|---|
| **CAPTURE** the evidence (the value seen, the file read, the diff made, the error) | the harness, mechanically | can't be skipped; can't be wrong about *what happened* |
| **INTERPRET** it into a claim + next action | the model, in a rigid schema | fallible — the only soft step |
| **VERIFY** the record against its evidence | a checkable function (`hive/record.py`) | catches the fallibility; yields a quality metric |

The capture can't be skipped (the harness does it); the interpretation is constrained (slots, not
freeform) and *checked*; the bad ones are re-prompted or flagged. You never trust the model's
self-report — you check it against the artifacts.

## The pipeline

```
EVENT ──> CAPTURE (artifacts) ──> SHAPE (rigid schema) ──> VERIFY (checks) ──> WRITE (bounded, in-place)
             harness                 model                 record.py            store / commit
```

## 1. Triggers — deterministic, harness-driven (not reflection)

Record *when something happens*, detected by the harness, not "when the model feels like it":

- **Compaction flush (the anchor).** The harness knows compaction is imminent (Pi:
  `session_before_compact`). This is the single most important trigger — it fires *exactly when
  detail would be lost*. The harness snapshots the working set (files in context + exact values
  seen) mechanically, prompts the model to fill the checkpoint schema from that snapshot, verifies,
  and writes in place. This is what the compaction-survival demo did by hand; the protocol
  automates it.
- **Value discovered.** An exact value appears in tool output (host:port, config, a threshold).
  Capture it + its source. Highest value, cheapest to capture. Capture redacts first: what looks
  like a secret (by pattern and entropy) is replaced by a reference to where it lives.
- **Finding.** A question resolves (a search/read that answers a "why"). Capture the claim + the
  evidence it came from.
- **Decision.** The agent picks between options. Capture the choice + the one-line rationale.
- **Failure.** A command/test/tool fails (non-zero, error output). Capture what was tried + the
  error, so it is not re-done.
- **State change.** A file is created/modified. The diff *is* the evidence.

The harness owns the **when**; the model only does the **what**. This is the "guided, not
autonomous" lesson from Phase 0 (the guided run worked; the free tool loop stalled).

## 2. SHAPE — the rigid schema *is* the definition of "the right things"

No freeform. Fixed slots; the slots are the policy.

A **finding** (`hive add`):
```
claim:      "VAT is computed on gross, not the discounted subtotal"
evidence:   [payments/pricing.py:14 @ <blob>, tests/test_pricing.py:8 @ <blob>]   # must resolve; pinned
values:     {VAT_RATE: 0.20 @ tax.py}                                            # exact value + its source
confidence: high | med | low
```

Each evidence file is **pinned to the version it was read from** (its git blob, or the commit). That
is what lets a later session be told the finding's evidence changed, with the diff, instead of
recalling a finding that is no longer true ([Staleness](CONTEXT-MANAGER.md#1-staleness-a-finding-knows-when-its-evidence-changed);
[measured](CONTEXT-MANAGER.md#experiment-1-staleness)).

The **checkpoint** (`save_checkpoint`, one per project, replaced in place) already has the rigid
schema: `objective, current_state, tried, open_questions, next_action, working_set`. Its
`working_set` is handles to findings — the checkpoint **points at** the evidence, it does not
paraphrase it.

## 3. VERIFY — the checkable kernel (the part that makes it *forced*)

`hive/record.py:verify(record, root)` returns the failures (empty = trustworthy). It
checks:
- **schema** — required slots present and non-empty (a claim with no text is rejected);
- **evidence resolves** — every `evidence` ref loads (a claim with no resolvable proof is a flag,
  not a record);
- **value matches source** — every `values` entry is re-read from its `source` and the value must
  be present. The strongest check: it catches a stale/wrong value, and it is the manual "10/10
  notes had the root cause" automated.

`verify` yields the **record-quality metric** (fraction of records with zero failures) — the whole
loop's health. If it drops, the interpretation prompt is bad → improve it, or fall back to
deterministic capture for that field.

Two limits. `verify` re-reads a file; evidence that cannot be re-read (a command's output, a web page,
an API response) must be checked against its snapshot in the transcript archive, content-addressed at
capture. And `verify` checks at write time only: once the evidence changes, it is the pin, not
`verify`, that notices.

## 4. WRITE — bounded, in-place

- **Checkpoint:** replaced in place (one per project) — re-recording never bloats.
- **Findings:** deduped by the claim they make (not by the file they are about), filed under the
  right subject. Only verified findings reach the notebook; captures and raw tool output go to the
  transcript archive ([Three kinds of memory](CONTEXT-MANAGER.md#three-kinds-of-memory)).
- **Budget:** the working set is bounded by the context manager's policy; cold items **evict to
  the hive** (paged out, still recallable), never deleted.

## The validation metrics (from the protocol's own logs)

- **Record quality** — fraction of records passing `verify`. The direct measure of "did it record
  the right things."
- **Forgetting rate** — did a compaction lose a value that *was* recorded? (Should be ~0 if the
  compaction flush fires.)
- **Thrash rate** — re-fetching the same knowledge (the context manager's existing metric).

## What it solves, and what it doesn't (honest)

**Solves:** recording becomes *deterministic where it can be* (capture, the compaction flush),
*constrained* where it can't (the schema), and *checked* (`verify`). The compaction-killer (exact
values) is captured mechanically and cannot be missed. Record quality is a measured number, not a
hope.

**Does not solve:** the *semantic* judgment — "which finding is the key insight" is still partly
model judgment; `verify` catches missing/stale evidence but **not** a confidently-wrong claim that
has valid evidence. And **over-recording**: every trigger records, so the budget policy has to earn
its keep (record too much → lose the token savings; too little → forget). The trigger set and the
eviction policy are the two knobs to tune per task.

## Mapping to code

- **In hive (harness-independent):** `add`, `save_checkpoint`, `recall`, `checkpoint` (the rigid
  schema), the index, and `hive/record.py:verify` (the checkable kernel — implemented and tested).
  Plus the **`hive flush`** command: the write path that takes a record (checkpoint + findings) as
  JSON, verifies each finding, writes the ones that pass, and reports the rest.
- **In the Pi extension (harness-specific):** the trigger wiring is **built**. The tool hooks
  capture resolvable file evidence deterministically (the CAPTURE step); `session_before_compact`
  builds the record and pipes it to `hive flush` (record → verify → write) before returning the
  compaction summary. The extension type-checks against the real Pi types.
- **The floor, not the ceiling:** the capture records the files touched, with resolvable evidence,
  so `verify` passes them. The INTERPRET step — the model stating the exact value and the claim,
  not just the file — is the refinement on top, and is **built** as `hive interpret` (Tier 2b,
  below). The deterministic capture is the part that cannot be skipped. The plan to move the write
  from the boundary to a **background consolidation** (two tiers, cadence, supersession, trust
  boundary) is in
  [Background consolidation](#background-consolidation-as-we-go-not-only-at-the-boundary) below.

That split is by design — the protocol (records, schema, `verify`, `flush`) is portable; the
triggers (which hooks fire them) are per-harness.

## Background consolidation (as-we-go, not only at the boundary)

The compaction flush writes at the boundary — the worst moment, when the context is about to be
lost. OpenCode's background compaction inverts this: **do the work ahead of time, in the
background, and make the boundary a cheap swap.** We generalize that from "summarize the transcript"
to "consolidate the hive." This is the design for that.

**The Pi constraint that shapes everything:** a Pi extension's typed API has **no "run a model
call" method** — `ExtensionContext` exposes `executeTool`, `compact`, `appendEntry`, `setModel`,
not a completion — and there is **no timer hook**. So a *background* pass cannot be a background
*model* call *through* Pi. It must be **deterministic** (the harness runs verify+write) or
**Pi-external** (the extension makes its own model call, e.g. over HTTP). This splits the design
into two tiers.

### The two tiers

- **Tier 1 — deterministic consolidation (background, Pi-native, no model).** The captures we
  already accumulate in `tool_execution_end` are drained and written on a cadence: `verify` →
  upgrade → **supersede** → `hive flush`. No model. This is the OpenCode background-compaction
  analog and the steady state.
- **Tier 2 — INTERPRET (model; in-path or external).** Upgrading a capture from "file X touched"
  to "the value in X is Y, because Z" needs a model. Two honest options: **(a) as-we-go, in the
  main agent's path** — a registered `hive_extract` tool the agent calls right after learning a
  fact (cheap, one finding, the model is already there) — *not built*; or **(b) Pi-external —
  BUILT** as `hive interpret`: the harness gathers the captures + their capped source snippets,
  a bounded small-model call (an OpenAI-compatible endpoint, default the local `flint`) returns
  findings-JSON, and the *same* verify + upsert write path stores what passes. Harness-
  independent: a plain `hive interpret`, not a Pi feature. The extension selects it with
  `HIVE_CM_INTERPRET=1` (otherwise it stays on the deterministic `hive flush` floor).

Tier 1 is the backbone; Tier 2 makes records *richer*, it is not a prerequisite for them to exist.

### Cadence (the "periodic" trigger)

Pi has **no timer hook**, so "periodic" is one of:

- **Capture-count (primary, built):** in `tool_execution_end`, when `captures` reaches N
  (`CAPTURE_BATCH = 8`), fire `void consolidate()`. Responsive; no work when idle. This is
  OpenCode's "halfway / size signal" implemented as "every N captures."
- **Size-signal (built):** in `agent_settled` (a clean once-per-turn point), read
  `ctx.getContextUsage().percent` and consolidate when it crosses `FILL_PERCENT = 70`. This is the
  proactive "ahead of the compaction" trigger — Pi's compaction itself fires at `window − reserveTokens`
  (default 16384), so consolidating at ~70% runs ahead of it. `getContextUsage()` returns
  `{ tokens, contextWindow, percent }`; `tokens` is `null` briefly right after a compaction.
- **Timer (backstop, built):** a `setInterval` in the extension (it is Node) fires `consolidate()`
  every `CONSOLIDATE_INTERVAL_MS` (default 60s, env-overridable via `HIVE_CM_INTERVAL_MS`), started
  at `session_start` and cleared at `session_shutdown`. `consolidate()` is a no-op when idle, so it
  is cheap; it catches slow sessions that never hit the capture-count or size-signal trigger.
  `unref()` keeps it from holding the process open.
- **Boundary (safety net, built):** `session_before_compact` flushes the *remaining* tail + the
  checkpoint so nothing is lost to compaction. In the common case (Tier 1 kept up) it is a no-op.
  Bonus: `event.preparation.messagesToSummarize` is exactly the content about to be discarded, so the
  safety net can extract from precisely what's being lost.

### Step by step (how it hooks into Pi)

1. `tool_execution_start` — store the tool's `args` by `toolCallId` **(built)**.
2. `tool_execution_end` — **capture** resolvable evidence (with a stable `key`) into
   `state.captures`; **if `captures.length ≥ CAPTURE_BATCH`, fire `void consolidate()`** **(built)**.
3. `agent_settled` — read `ctx.getContextUsage().percent`; **if ≥ FILL_PERCENT, `void consolidate()`**
   **(built)**.
4. `consolidate()` — background, fire-and-forget, guarded by a `state.consolidating` flag (a trigger
   mid-pass is coalesced into a follow-up, so no batch is dropped): **drain** `captures`
   (synchronously, so a concurrent compaction sees only the tail); call **`hive flush`** (Tier 1) or
   **`hive interpret`** (Tier 2b, when `HIVE_CM_INTERPRET=1`) — verify + write + **supersede in place**;
   log the report; on a hard failure, put the captures back for the next pass. Never awaited in the
   agent's path; the child process is non-blocking **(built)**.
5. `session_before_compact` — flush the **remaining** tail + checkpoint (safety net), then return the
   compaction summary **(built; now a smaller job)**.
6. *(Tier 2, optional)* `pi.registerTool("hive_extract", …)` — the main agent records a finding as
   it works; the tool runs `hive flush` for that one finding.
7. **`setInterval` (started at `session_start`, cleared at `session_shutdown`)** — the timer
   backstop, every `CONSOLIDATE_INTERVAL_MS` **(built)**.

### Supersession (the one real hive-side change)

A periodic writer runs many times, so it must **update, not duplicate**. **Built:** `hive flush`
upserts by a stable **`key`** per finding (the capture's `key` is the file the fact lives in).
**This key is too coarse, and has to change:** two different facts about one file collapse into one
record, and the later capture overwrites the earlier, richer one; two agents writing about the same
file silently overwrite each other. The key has to identify the *claim*, and a record that replaces
another should leave a `replaces` trail, so history shows what superseded what.
`actions.upsert` creates the node if the address is new and **rewrites it in place** if it exists
(preserving the `handle` and `created`), so a refined finding supersedes the stored one and `recall`
returns the current version — one item per key, no duplicates. Git keeps every prior version, so the
"chain" is in history, not the store. (Hive's richer OKF `replaces`/`superseded_by` chain is available
if the store ever needs first-class versioned records; the in-place upsert is the right Tier 1 scope.)

### Trust boundary (the load-bearing invariant)

A consolidation pass that reads tool outputs and writes to a **shared, persistent** hive is a
**prompt-injection surface** — a documented, live vector (compaction summaries are a known channel;
a poisoned tool output extracted into a record is later acted on by *other* agents). Two defenses,
both already architectural:

1. **`hive flush` only writes verified records** — `verify` checks each value against its source, so
   a fabricated value fails.
2. **Records are data, not instructions.** A `claim` is free text; downstream consumers (`recall`)
   must treat record content as *quoted data*, never as instructions to execute. This invariant —
   not `verify` — closes the loop, because `verify` can check a value against a source but cannot
   judge a claim's intent.
3. **Provenance decides how a record is shown.** Every record says who wrote it (`generated.by`) and
   whether anyone reviewed it (`verified`). Recall shows agent-extracted, unreviewed records quoted,
   with that provenance, in the conversation, never in the system prompt; only reviewed records go
   into the always-present brief. [Experiment 2](CONTEXT-MANAGER.md#experiment-2-trust-rendering)
   measures what the rendering does.
