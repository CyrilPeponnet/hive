# Hive context manager

The layer from the context-manager design (hive-research, `docs/CONTEXT-MANAGER.md`) that connects a harness to
Hive at the moments that matter: session start, each turn, when the agent touches a file, at
compaction, and at session end. It is a **separate consumer of hive**, not part of it: Hive is the
shared, harness-independent memory; this folder holds what is specific to one harness.

## What is here

- **`pi/context-manager.ts`**: the Pi extension. Built: capture on tool use (the record protocol's
  CAPTURE step), background consolidation into `hive flush` / `hive interpret`, the compaction
  safety net, the session brief, Hive's text in the conversation rather than the system prompt.
  Not built yet: the compaction step with Hive's tools, the transcript archive, the `recall` tool,
  recall on touch (the order is in the design). `integration-test.mjs` drives the compiled
  extension against a real hive.
- **`tests/test_record.py`**: the record kernel (`verify`, `flush`).

## The research

The design itself, the experiments behind it (the agent harness and its tasks, the audits, screens
and live grids, the cost model, the analyses of real sessions, every run's results), the literature
and the register of every decision moved on 2026-11-27, with their history, to their own repository,
`hive-research`.
Its `notebook/` is a hive holding each finding and decision, pinned to the files it rests on.
