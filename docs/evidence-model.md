# The evidence model

Evidence is the boundary between "numbers computed by detectors" and
"claims a hypothesis can cite." It's also the boundary the optional AI
layer is allowed to see past -- see [`docs/ai-provider.md`](ai-provider.md).

## What an evidence item is

```python
class EvidenceItem(BaseModel):
    category: EvidenceCategory
    component: str | None
    metric: str | None
    description: str      # short, factual, human-readable
    confidence: float      # 0..1
    detail: dict[str, float | str | None]   # small numeric facts only
```

No evidence item ever carries a time series. `detail` holds a handful of
already-computed numbers (a saturation fraction, a correlation
coefficient) -- exactly the kind of thing you'd read off a chart, not the
chart's underlying data.

## Categories

| Category | Meaning | Scope |
|---|---|---|
| `throughput_plateau` | Throughput stopped scaling with load | system-level |
| `latency_inflection` | Latency growth accelerated sharply | system-level |
| `saturation` | A metric stayed near capacity for a sustained fraction of the window | component |
| `queue_growth` | A lag/queue/backlog/depth metric trended upward | component |
| `wait_time_growth` | A `*wait*` metric trended upward | component |
| `strong_correlation` | A metric correlates strongly with primary latency | component |
| `increasing_errors` | The load test's error rate trended upward | system-level |
| `absence_of_saturation` | A metric did *not* show sustained saturation | component |
| `resource_trend` | A monotonic trend that doesn't match the queue/wait naming heuristics | component |

System-level categories describe end-to-end behavior and aren't tied to one
component. Component-scoped categories are resolved via the architecture
context's `metrics:` declarations (`ArchitectureContext.component_for_metric`).

## Why absence-of-saturation is first-class

A hypothesis "component X is the bottleneck" is stronger when components
that *could* plausibly be the bottleneck instead are demonstrably *not*
saturated. Treating "not saturated" as its own evidence item -- rather than
silence -- lets the rule engine count elimination as one of the
independent signals a hypothesis needs (see [`docs/rules.md`](rules.md)).

## From signals to evidence: the classification heuristics

- Saturation signals become `saturation` (if detected) or
  `absence_of_saturation` (if not detected but real data existed --
  metrics with genuinely no data produce neither).
- Trend signals are classified by metric name: `error_rate` ->
  `increasing_errors`; names containing `lag`/`queue`/`depth`/`backlog` ->
  `queue_growth`; names containing `wait` -> `wait_time_growth`; everything
  else -> `resource_trend`.
- Correlation signals become `strong_correlation`, attributed to the
  metric's component if the architecture context declares one.

These are naming heuristics, not structural guarantees -- a project whose
metrics don't follow common naming conventions will see more of its trends
land in the generic `resource_trend` bucket. That's still valid evidence,
just less specifically labeled.

## Confidence is per-item, not the whole story

Each item's `confidence` reflects how strong *that one signal* was (e.g.
how much of the window was saturated, how tight a correlation was). It is
deliberately **not** the same thing as a hypothesis's overall confidence,
which comes from counting *independent* evidence categories -- see
[`docs/rules.md`](rules.md) for why a single very-confident saturation
reading still isn't enough on its own to promote a hypothesis.
