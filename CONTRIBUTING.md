# Contributing to perf-doctor

Thanks for considering a contribution. This project prioritizes
correctness, explainability, and clean architecture over feature count --
please keep that in mind for both bug fixes and new features.

## Setup

```bash
git clone https://github.com/alxtikhonov/perf_doctor.git
cd perf-doctor
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Before opening a PR

```bash
pytest
ruff check src tests
ruff format --check src tests
mypy src/perf_doctor
```

All four must pass. CI runs the same checks.

## Design principles (please read before adding a feature)

- **The deterministic path must keep working with zero AI.** If your
  change touches `perf_doctor.analysis`, `perf_doctor.evidence`, or
  `perf_doctor.diagnosis`, it must not import anything from `perf_doctor.ai`
  and must have tests that pass with no AI provider configured.
- **AI must never invent.** If you're touching the AI layer, any new
  claim an AI response can make must be checked against the evidence
  bundle in `perf_doctor.ai.grounding`, not just requested via prompt.
- **A single high-utilization reading is not evidence of a bottleneck.**
  Don't add a code path that lets one signal type promote a hypothesis on
  its own -- see `docs/rules.md`.
- **Hypotheses, not facts.** Report findings as hypotheses with supporting
  *and* contradictory evidence. Don't add wording that states a bottleneck
  as settled without a validating experiment comparison.
- **Small, single-responsibility modules.** Look at how
  `perf_doctor.analysis` is split (one file per detector) before adding a
  large multi-purpose module.

## Adding a new load-test format

Implement `perf_doctor.ingestion.loadtest.base.LoadTestParser`, register it
in `perf_doctor.ingestion.loadtest.get_parser`, add fixtures under
`tests/fixtures/<format>/`, and add parser unit tests following the
existing Locust/k6 test files as a template.

## Adding a new component archetype

See `perf_doctor.diagnosis.archetypes` -- add a `ComponentArchetype` and a
keyword tuple, then add a synthetic scenario under
`perf_doctor.synthetic.generators` plus an integration test in
`tests/integration/test_synthetic_scenarios.py` proving the rule engine
identifies it without AI.

## Commit messages

Conventional, short, imperative: `feat: ...`, `fix: ...`, `test: ...`,
`docs: ...`, `chore: ...`. One logical change per commit where practical.

## Tuning the synthetic scenarios

If you add or adjust a scenario in `perf_doctor.synthetic.generators`,
sanity-check the underlying curve shape against the default detection
thresholds before trusting the integration test -- see the two fixes in
the changelog around v0.3.0 and v1.1.1 for the kind of subtle
miscalibration to watch for (a saturation curve that doesn't stay above
threshold for a large enough fraction of the window, or a keyword
collision in `diagnosis.archetypes`).

## Reporting bugs

Open an issue with: perf-doctor version, Python version, a minimal config
(redact anything sensitive), and, if possible, a minimal reproduction using
`perf-doctor demo` plus what you'd expect to differ.
