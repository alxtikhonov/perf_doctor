## What does this PR do?

## Checklist

- [ ] `pytest` passes
- [ ] `ruff check src tests` passes
- [ ] `ruff format --check src tests` passes
- [ ] `mypy src/perf_doctor` passes
- [ ] New behavior has tests (unit and/or a synthetic-scenario integration test)
- [ ] If this touches `perf_doctor.analysis`/`evidence`/`diagnosis`: still works with zero AI
- [ ] If this touches `perf_doctor.ai`: new claims are checked in `ai.grounding`, not just prompted for
