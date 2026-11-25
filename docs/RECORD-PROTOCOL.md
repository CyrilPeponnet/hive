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
- **lost by compaction** — exact values (secrets, host:ports, config) are the #1 thing a lossy
  summary drops;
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
- **Value discovered.** An exact value appears in tool output (secret, host:port, config). Capture
  it + its source. Highest value, cheapest to capture.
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
evidence:   [payments/pricing.py:14, tests/test_pricing.py:8]   # must resolve
values:     {VAT_RATE: 0.20 @ tax.py}                          # exact value + its source
confidence: high | med | low
```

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

## 4. WRITE — bounded, in-place

- **Checkpoint:** replaced in place (one per project) — re-recording never bloats.
- **Findings:** deduped (same claim+evidence → not re-added), filed under the right subject.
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
  not just the file — is the refinement on top, and is not yet wired. The deterministic capture is
  the part that cannot be skipped.

That split is by design — the protocol (records, schema, `verify`, `flush`) is portable; the
triggers (which hooks fire them) are per-harness.
