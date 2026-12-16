# Architecture

This file is kept short on purpose and points to
[`docs/architecture.md`](docs/architecture.md) for the full module-by-module
breakdown. It exists mainly so the pipeline shape is visible from the repo
root without opening `docs/`.

![perf-doctor architecture](assets/architecture.svg)

```
Load Test Results ──┐
                     ├──▶ Time Normalization ──▶ Deterministic Performance Analysis
Prometheus Metrics ──┘                                        │
                                                                ▼
                                                        Evidence Builder
                                                                │
                                                                ▼
                                                     Rule-Based Diagnosis  ◀── always runs
                                                                │
                                                    (optional)  ▼
                                                        AI Analysis
                                                                │
                                                                ▼
                                                     Engineering Hypothesis
                                                                │
                                                                ▼
                                                Recommended Validation Experiment
```

Guiding principle: the deterministic path (everything up to and including
Rule-Based Diagnosis) produces a complete, useful answer with zero AI
involvement. AI is an optional interpretive layer bolted on top of already
-computed evidence, never a replacement for it, and never a source of new
facts about the system under test.

See `docs/architecture.md`, `docs/evidence-model.md`, `docs/rules.md` and
`docs/ai-provider.md` for details.
