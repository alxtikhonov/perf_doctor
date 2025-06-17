# The rule-based diagnosis engine

`perf_doctor.diagnosis.rules.diagnose` turns an `EvidenceBundle` into a
`DiagnosisResult`, with zero AI involvement. This is the engine behind
`perf-doctor analyze --no-ai`, and the same engine AI (when enabled) is
handed as a starting point -- it never sees anything the AI layer doesn't
also see.

## Why "high utilization" is never enough on its own

The project's core rule, stated directly: **a high resource utilization
value alone is not sufficient evidence of a bottleneck.** A component can
run hot simply because it has less headroom than its neighbors, without
being what's actually limiting end-to-end throughput. So the engine never
promotes a hypothesis on saturation alone -- it requires a minimum count of
*independent* evidence categories, configurable via
`analysis.min_independent_signals_for_primary` (default 2, floor enforced
at 2).

## Scoring

For each architecture component, the engine:

1. Collects that component's evidence categories from the bundle.
2. Requires at least one **direct** category tied to that specific
   component: `saturation`, `queue_growth`, `wait_time_growth`, or
   `strong_correlation`. No direct evidence -> the component isn't even
   considered a candidate.
3. Scores the candidate by counting, one point each:
   - a system-level `throughput_plateau`, if one was detected anywhere
   - a system-level `latency_inflection`, if one was detected anywhere
   - each direct category present for this component
   - a system-level `increasing_errors`, if detected
   - `absence_of_saturation` evidence on *any other* component (elimination
     evidence, capped at one point regardless of how many other components
     qualify)

System-level signals and elimination evidence count toward the total but
cannot promote a hypothesis by themselves -- they corroborate an
attribution, they don't create one. That's enforced by requiring a direct
category just to become a candidate at all (step 2), before scoring even
starts.

## Promotion

Candidates are sorted by score, descending. Every candidate at or above the
threshold is promoted to its own `Hypothesis`; non-promoted candidates
appear as low-confidence `alternative_hypotheses` on the winner(s) instead
of disappearing.

If **no** candidate reaches the threshold, the engine returns exactly one
low-confidence hypothesis with `component=None`, explaining what's missing
(no plateau, no inflection, no saturation anywhere) and recommending
exactly one thing: extend the load test until a real signature appears, or
fix missing instrumentation. This is what
`perf_doctor.diagnosis.hypothesis.DiagnosisResult.is_inconclusive` detects
-- see its docstring for why that property can't just check for an empty
list (the engine always returns *something*, never nothing).

## Confidence labels

| Score | Label | 
|---|---|
| ≥ 5 | high |
| 3–4 | medium |
| 2 (the floor) | low |

A hypothesis that just barely crosses the promotion threshold is
deliberately labeled `low` confidence, not hidden -- perf-doctor would
rather show you a shaky lead explicitly than silently round it up.

## Component archetypes

Once a component is promoted, `perf_doctor.diagnosis.archetypes` supplies
the actual wording: the hypothesis sentence, the rationale, the recommended
experiment (with variables to hold constant, metrics to observe, and
expected results if right/wrong). Archetypes are matched by keyword against
the component's declared `kind`:

| `kind` contains | Archetype |
|---|---|
| `connection_pool`, `db_pool`, `pool`, `database_pool` | DB connection pool exhaustion |
| `application`, `cpu`, `service`, `compute` | CPU / compute saturation |
| `queue_consumer`, `consumer`, `kafka`, `worker_pool` | Consumer-side queue saturation |
| `downstream`, `external_service`, `dependency`, `upstream_api`, `third_party` | Slow downstream dependency |
| *(anything else)* | Generic component-bottleneck template |

Adding a fifth first-class archetype means adding one `ComponentArchetype`
value and a keyword tuple -- nothing else in the engine changes.
