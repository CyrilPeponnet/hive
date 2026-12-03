# Hive as shared intellectual state

> Agents become disposable computation. Hive becomes the persistent intellectual state.
> Every agent can benefit from the work of every previous agent; the context window is a
> temporary view into that collective knowledge.

This is the direction the project is aiming at, and the plan for getting there. It supersedes
the narrower framing of "help one agent's context window": the goal is a **shared body of
knowledge that outlives any single agent, session, model, or harness.**

## The reframe

An agent should be able to start with an **empty context** and benefit from an investigation
another agent performed three weeks ago — without replaying that agent's conversation.

Three agents work on inference optimisation, on different models, weeks apart:

- **Agent A** benchmarks speculative decoding and records *why* a particular approach failed.
- **Agent B**, two weeks later, investigates GPU memory and **discovers A's experiments** through
  Hive.
- **Agent C** evaluates alternative architectures using **both** agents' findings, without
  repeating their work.

None of them shares a conversation. None uses the same model. The only thing they share is the
hive.

This is not unique — Letta's newer architecture is moving the same way (shared Git-backed memory
repositories of research, plans and knowledge across agents). What could differentiate Hive is
what it is already built from.

One distinction matters from the start: the hive is **curated** memory, what someone decided is
worth knowing. A transcript of what an agent saw and did is a different kind of memory, kept in a
store of its own and never as notebook items; a finding moves from one to the other only through
the record protocol (the context-manager design (hive-research, `docs/CONTEXT-MANAGER.md`), Three kinds of memory).

## Why Hive fits this better than a vector store

Five properties do the heavy lifting, and all five already exist:

1. **Harness independence is the moat.** The three agents are *heterogeneous*. Letta's managed
   shared memory wins by *being* the platform — it controls the agent loop, so it can enforce the
   recording protocol. Hive cannot control the loop; it has to win by making the protocol simple
   enough that **any** harness follows it — Claude Code, Codex, a custom loop, a small local model
   with no framework at all. That is harder and more open, and it is exactly where the "does it
   work with small models?" question lives.
2. **Git is the substrate, not a storage detail.** "Benefit from an investigation three weeks
   ago" is, in Hive, literally `git log` / `git blame`: content-addressed, append-only, auditable,
   mergeable, with an author and a timestamp on every finding. Provenance is not a feature bolted
   on; it is the medium. A managed cloud memory hands you a blob store; Hive hands you a history
   you own.
3. **A graph, not a bag of chunks.** Vector retrieval gives Agent C "similar things." Hive gives it
   "B's finding **depends-on** A's benchmark, which was **replaced-by** this; here is the
   **evidence**." That is the difference between a transcript archive and a *citation network*, and
   it is what makes findings **composable** across agents.
4. **Dependency tracking is an error-propagation system.** When A's benchmark later turns out to
   have been wrong, everything C built on it is flagged stale — automatically, across agents,
   weeks later. The existing `depends-on` / `status` / needs-review machinery does this today. No
   shared-memory system we know of gives it for free, and it is the reason Hive is a knowledge
   graph rather than a store. The same pins extend to the code a finding was read from: when the
   code changes, the finding says so (the context-manager design (hive-research, `docs/CONTEXT-MANAGER.md`), Staleness).
5. **Provenance and review are trust.** Every item says who wrote it (a person, or an agent by
   name) and who reviewed it. Memory shared between agents is an injection surface; knowing which
   findings an agent extracted from a tool's output, and which someone checked, is how recall can
   rank them, show them as data rather than instructions, and keep unreviewed ones out of the brief.

## The capabilities, and how much is new

Most of this is an extension of primitives that already exist. The honest map:

| Capability | Purpose | Status in Hive |
|---|---|---|
| **Budget-aware retrieval** (`recall`) | Return knowledge within a fixed token allowance | **Built** (lexical, over the index) |
| **Task checkpoints** | Let another agent resume an investigation | **Built** — the most important; see below |
| **The record protocol** | Make recording happen, constrained and checked | **Built** (capture, `verify`, `hive flush`, `hive interpret`); key and trust fixes pending |
| **Transcript archive** | Keep what compaction discards, searchable, out of the notebook | **New**: its own store, redacted, local, expiring |
| **Staleness on code** | A finding says when the code it was read from changed | **New**, on the existing pins; measured (hive-research, `docs/CONTEXT-MANAGER.md`) |
| **Recall on touch** | Bring the findings about a file when the agent opens it | **New**, deterministic |
| **Trust in recall** | Rank and render by who wrote it and who reviewed it | **New**, on the existing `generated.by` / `verified`; measured (hive-research, `docs/CONTEXT-MANAGER.md`) |
| **Task claiming** | Stop agents repeating concurrent work | **New, and the hardest** — see below |

`hive_list` (a topic, a state, or words) and `hive_read` stay the primary retrieval interface. No complicated
memory API.

## The two hard parts

These are where the plan is most likely to be wrong, so they get named up front.

**Task claiming is a distributed-systems problem in a notebook's clothes.** "Stop agents repeating
concurrent work" needs a claim with a **lease** (an agent dies mid-task — who releases it?), a
state machine (in-progress vs done), and a collision rule. Git gives atomic commits and an audit
log but **no locking and no compare-and-swap**. The classic failure is the **stale claim**: an
agent crashes and its claim is never released, so the task is stuck. This needs its own careful
design (a `claimed-by` / `claimed-at` / `lease-expires` on a task item, checked before start, with
a lease the next agent can steal) — not a row in a table.

**The consistency problem is the crux, and it is behavioural, not architectural.** The index makes
*retrieval cheap*. It does nothing to make an agent *remember to record*, to record the *right*
thing, or to *recall before starting*. Every shared-memory system dies here. Worse, without a
quality bar the hive fills with low-value notes and retrieval precision **collapses** — which is
worse than no memory, because the agent now filters noise. Hive already has the anti-entropy tools
(`replaces` to consolidate, `summary` to make one item stand for many); they only work if
something *invokes* them. **This is now designed, not just named: [RECORD-PROTOCOL.md](RECORD-PROTOCOL.md).**
The crux is solved by splitting recording into a deterministic **capture** (the harness), a
constrained **interpretation** (the model, in a rigid schema), and a checkable **verification**
(`record.py:verify`, implemented and tested); the **compaction flush** is the anchor trigger.

## The checkpoint is the cross-agent API

If agents are disposable and the working set lives in Hive, then **the last agent's checkpoint is
the entire quality of the next agent's start** — and the next agent may be *smaller*. So the
checkpoint schema is the single most important design decision in the system, more so than the
index or the ranking. It must be **rigid and complete, not freeform**, because a weaker model has
to resume from it cold with no judgment:

```
objective:        what this task is trying to establish
current_state:    what is true now, as far as is known
tried:            what was attempted, and *why it failed* (the valuable part)
open_questions:   what is still unknown
next_action:      the concrete next step for whoever resumes
working_set:      the handles of the items this task is built on
meta:             agent, model, timestamp, previous checkpoint
```

This is where "disposable agents" and "small models" meet. A freeform "here's where I got to"
note is useless to a smaller model; a rigid record is a resumable program.

## The plan

The risk is not the plumbing — `recall`, artifact capture, and refresh are low-risk extensions of
existing primitives. The risk is the **behavioural loop**: do agents reliably record the right
things and recall before starting, across model sizes? Building the tools first and hoping agents
use them well is the classic failure mode. So the plan spends its first phase on evidence, not
features.

**Phase 0 — the experiment (before more tooling).** Give two (or three) agents a real sequential
task — A investigates, B must build on A *without replaying* — run it with a minimal
recall-then-record protocol, and measure: (a) did B find A's work? (b) what got recorded?
(c) was it *useful*? (d) small model vs. big model. The output decides what the protocol must
**force**, which then shapes `remember` / `checkpoint` / refresh — instead of guessing.

*Ran it, properly* (10 runs/cell, agent-generated recordings, lifecycle tokens — numbers in
the context-manager design (hive-research, `docs/CONTEXT-MANAGER.md`)). Two honest findings: **(1)** the loop holds and the
recorded note is reliable (root cause 10/10), and a cold agent resumes from it; **(2)** on this
*easy* task every cell — small or big, compact note or full source — scored 100%, so compression
brought **no correctness gain** and the "small model on a note matches a 27B on the source" line was
an over-claim. The **real, measured payoff is economic**: the note cuts context ~70%/query, hive is
*net-negative for a single query* (you pay to make the record), and it breaks even at ~2–3 queries
and saves 20–34% of tokens by ten. I then tried to find compression's *correctness* value — a task
where the small model fails on the source but succeeds on the note (a binding discount cap). It
didn't discriminate: the small int4 model derived the cap interaction 10/10 from the raw rules. So
**compression's value is economic and durability (surviving compaction), not capability-enabling** —
the small model is more competent than the narrative assumed. The open Phase-0 work is the
forced-record protocol (what makes agents record the right things), which every one of these tests
still assumes away.

**Done since:** the checkpoint (one rigid record per project, replaced in place), `recall`
(budget-aware, over the index), and the record protocol's kernel (`verify`, `hive flush`, `hive
interpret`), with capture and background consolidation in the Pi adapter. A first design for the
context layer, a virtual-memory manager that owned the window, was built, measured and dropped: it
broke the prompt cache, lost what it evicted, and reached into the harness
(the context-manager design (hive-research, `docs/CONTEXT-MANAGER.md`), What changed).

**Next, in order** (the detail is in the context-manager design (hive-research, `docs/CONTEXT-MANAGER.md`)):

1. **The transcript archive**, with redaction, scopes and retention: what compaction discards, kept
   searchable and out of the notebook.
2. **Archive at compaction + a `recall` tool**: the harness keeps its window; Hive keeps what leaves it.
3. **Staleness on code**: findings pinned to the version of the code they were read from, flagged with
   the diff when it changes.
4. **Recall on touch, and trust in recall**: findings offered when the agent opens their evidence;
   ranked and shown by who wrote them and who reviewed them.
5. **The cross-session evaluation** on knowledge that changes, with a capable model, then the smallest
   model that still works.

**Later — task claiming.** The distributed piece, designed on its own: a leased claim on a task item,
checked before start, stealable when the lease expires.

## What this does not change

- The files and git remain the **source of truth**; the index remains a disposable cache.
- The CLI stays one dependency; the MCP server stays an optional extra. Harness independence is
  the point, so nothing here may require a particular harness, cloud, or account.
- `list` / `read` stay the interface. The memory model grows underneath them; it does
  not replace them.
- The notebook stays curated. Transcript and raw tool output live in their own store; they never
  become items.
- The harness owns its context window. Hive takes part at its lifecycle hooks; it does not rewrite
  the window.

## Open questions

- **What forces a record?** A small model will not spontaneously decide a finding is worth keeping.
  Answered structurally in [RECORD-PROTOCOL.md](RECORD-PROTOCOL.md): recording becomes a step, not a
  choice — event triggers (harness-driven, the compaction flush as the anchor), a rigid schema, and
  `verify` as the quality bar. The Pi trigger wiring is now **built** (the compaction hook captures
  resolvable evidence and pipes it to `hive flush` → verify → write); what's left is the INTERPRET
  refinement (the model stating the value, not just the file) and the semantic limit `verify` can't
  reach (a confidently-wrong claim with valid evidence).
- **What is the quality bar?** A review: agents write findings, and a person or a reviewing agent
  confirms them (`verified`). Recall ranks reviewed findings first and keeps unreviewed ones out of
  the brief. What stays open is how often to review, and who reviews when nobody is watching.
- **How small a model can run the loop?** The checkpoint schema is the limit: it has to be rigid
  enough that a small model resumes it without judgment.
- **Coordination at scale.** Leased claims work for a handful of concurrent agents. Beyond that,
  Hive needs a real coordination story, and git alone will not provide it.
