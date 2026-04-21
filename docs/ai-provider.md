# The AI layer

AI in perf-doctor is optional, provider-agnostic, and bounded. This
document is the contract: what AI is allowed to see, what it must return,
and how its output is checked before being trusted.

## No-AI is not a fallback mode -- it's the default

`ai.enabled: false` is the default in every config, and `perf-doctor
analyze --no-ai` forces it regardless of what a config says. When AI is
off, `perf_doctor.ai` is never imported by the analysis path at all:
`perf_doctor.diagnosis.rules.diagnose` -- the same rule engine AI itself
would be handed -- produces the entire result.

## What AI is allowed to see: `AIAnalysisRequest`

```python
class AIAnalysisRequest(BaseModel):
    evidence: EvidenceBundle
    deterministic_diagnosis: DiagnosisResult
    architecture: ArchitectureContext
    max_output_tokens: int
```

That's the complete list. There is no field for a `NormalizedDataset`, a
`pandas.DataFrame`, or any raw time series -- the type simply doesn't have
one. Every number the model sees is already a computed statistic (a
saturation fraction, a Pearson coefficient, a p-value), produced by the
deterministic engine documented in [`docs/architecture.md`](architecture.md)
and [`docs/evidence-model.md`](evidence-model.md).

`deterministic_diagnosis` includes *every* candidate the rule engine
evaluated, not just the winner -- the AI's job is to pick among or refine
the narrative for the rule engine's own candidates, not to invent new ones.

## What AI must return: `AIHypothesisPayload`

A single JSON object matching the same shape as the deterministic
`Hypothesis` model (minus the fields perf-doctor fills in itself:
`generated_at`, `status`, `produced_by`): `component`, `primary_hypothesis`,
`rationale`, `supporting_evidence_categories`,
`contradictory_or_missing_evidence`, `alternative_hypotheses`,
`confidence`, `confidence_score`, `recommended_experiment` (itself
structured: description, variables to keep constant, metrics to observe,
expected result if correct, expected result if wrong).

The system prompt (`perf_doctor.ai.prompt.SYSTEM_PROMPT`) spells out the
same rules in natural language and gives the model the exact JSON schema
to fill in -- but the prompt is not the enforcement mechanism. That's next.

## Grounding: the actual enforcement

`perf_doctor.ai.grounding.validate_grounding` runs after schema validation
succeeds, and rejects the response if:

- `component` is set but isn't one of the names declared in the
  architecture context, or
- any claimed `supporting_evidence_categories` entry doesn't correspond to
  something that's actually in the evidence bundle (system-level
  categories must exist anywhere in the bundle; component-scoped
  categories must match both the category *and* the claimed component;
  `absence_of_saturation` must correspond to a real entry in
  `evidence.components_without_saturation`).

A violation raises `UngroundedAIOutputError`. This validates *structured
fields*, not free text -- see the module's docstring for that explicit
limitation. It's the one gap prompt instructions alone can't close, and
it's why grounding is a code-level check rather than a request for the
model to "please not make things up."

## Retry and failure

`OpenAICompatibleProvider` allows exactly one self-correction attempt (two total attempts): on
invalid JSON, a schema violation, or an ungrounded claim, it sends the
specific error text back to the model and asks for one corrected response.
A second failure raises `AIProviderError` -- perf-doctor never silently
falls back to a degraded or partially-fabricated result. The CLI's
`analyze` command catches that error and falls back to the deterministic
hypothesis instead, with a visible warning.

## Adding a provider

Implement `perf_doctor.ai.provider.AIProvider`:

```python
class AIProvider(ABC):
    @abstractmethod
    def generate_hypothesis(self, request: AIAnalysisRequest) -> Hypothesis: ...
```

and add one branch to `perf_doctor.ai.factory.build_ai_provider`. Nothing
else needs to change -- the CLI, the experiment store, and the report
renderer all program against `Hypothesis`, never against a specific
provider's response shape.

`OpenAICompatibleProvider` is intentionally the only concrete
network-calling provider perf-doctor ships: it covers OpenAI itself and
most self-hosted inference servers (vLLM, LM Studio, Ollama's
compatibility endpoint, common LLM gateways) without a new class per
vendor.
