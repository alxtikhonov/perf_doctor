# Architecture (design notes, WIP)

Rough pipeline sketch, will refine as modules land:

```
Load Test Results -> Prometheus Metrics -> Time Normalization
   -> Deterministic Performance Analysis -> Evidence Builder
   -> Rule-Based Diagnosis -> Optional AI Analysis
   -> Engineering Hypothesis -> Recommended Validation Experiment
```

Guiding principle: the deterministic path (everything up to and including
Rule-Based Diagnosis) must produce a useful, complete answer with zero AI
involvement. AI is an optional interpretive layer bolted on top of already
computed evidence, never a replacement for it, and never a source of new
facts about the system under test.

More detail to follow once the core data model settles down.
