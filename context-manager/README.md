# Hive context manager

The layer from [docs/CONTEXT-MANAGER.md](../docs/CONTEXT-MANAGER.md) that connects a harness to
Hive at the moments that matter: session start, each turn, when the agent touches a file, at
compaction, and at session end. It is a **separate consumer of hive**, not part of it: Hive is the
shared, harness-independent memory; this folder holds what is specific to one harness, and the
experiments that measure the whole.

The design changed on 2026-11-25: the harness owns its context window, and Hive takes part at its
lifecycle hooks, instead of managing the window itself. Read the design doc first; this file only
says what is here.

## What is here

- **`pi/context-manager.ts`** — the Pi extension. Built: capture on tool use (the record protocol's
  CAPTURE step), background consolidation into `hive flush` / `hive interpret`, the compaction
  safety net, the session brief. Not built yet: the transcript archive at compaction, the `recall`
  tool, recall on touch, staleness and trust in recall (the order is in the design doc).
  `integration-test.mjs` drives the compiled extension against a real hive.
- **`policy.py`** (with `tests/test_policy.py`) — the eviction policy of the first design: watermarks,
  working-set eviction, the forgetting and thrash metrics. Kept as the record of that design;
  nothing new builds on it.
- **`tests/test_record.py`** — the record kernel (`verify`, `flush`).
- **`fold/`** — the folded-context prototype ([docs/CONTEXT-EVIDENCE.md](../docs/CONTEXT-EVIDENCE.md)): an
  agent loop outside any harness (`agent.py`), its task (`shop_task.py`: planted bugs caught by tests),
  the report (`report.py`), and the runs (`results/`).
- **`spikes/`** — experiments, each a self-contained script:
  - `kvcache_spike.py` — a byte-stable prefix is re-served from the provider's cache (~88%, ~8× faster).
  - `e2e.mjs` — the with-Hive vs without-Hive harness on the Pi SDK. Earlier runs measured nothing
    (the extension was not loading); fixed, and waiting on the hooks above.
  - `staleness.py` — does memory hurt when the code changes, do pins fix it, and does quoting an
    unreviewed record defuse an injected instruction? Results in the design doc; raw rows in
    `spikes/results/`.

## Running the experiments

Both run against any OpenAI-compatible endpoint; through an `lm` profile, the endpoint and the key
come from `lm`'s environment and never appear on the command line:

```bash
# staleness and trust (docs/CONTEXT-MANAGER.md, Evaluation)
lm python3 home/ornith-9b -- context-manager/spikes/staleness.py --key-env OPENAI_API_KEY \
  --models ornith-9b --no-thinking ornith-9b --temperature 0 \
  --finding context-manager/spikes/results/finding.json --out results/staleness-ornith.jsonl
python3 context-manager/spikes/staleness_report.py context-manager/spikes/results/staleness-*.jsonl

# the context policies (docs/CONTEXT-EVIDENCE.md): one agent, four ways of building its context
cd context-manager/fold
lm python3 home/swift-27b-fast -- agent.py --mode sawtooth --model swift-27b-fast \
  --temperature 0.3 --runs 3 --large --out results/large-swift-27b-fast-sawtooth.jsonl
python3 report.py results/*.jsonl
```

`--finding` reuses the session-1 finding, so every model answers from the same note; `--no-thinking`
switches a model's thinking off through its chat template; `--trace FILE` (agent.py) records what the
model saw and replied each turn.
