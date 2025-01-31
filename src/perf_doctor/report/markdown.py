"""Markdown report renderer.

Responsibility
--------------
Render a human-readable Markdown report from a completed analysis run --
the artifact an engineer actually reads, pastes into a PR description, or
attaches to an incident retro. This is deliberately the *last* step in the
pipeline: everything it prints was already computed by the deterministic
engine (and, optionally, the AI layer); this module does no analysis of
its own.

Input model
-----------
An :class:`~perf_doctor.experiment.model.Experiment` (or the equivalent
in-memory pieces, for callers that haven't persisted yet -- see
:func:`render_report`'s parameters).

Output model
------------
A Markdown string, structured as: title/metadata, the final hypothesis
(AI-refined if AI ran, otherwise the rule engine's own), supporting
evidence, contradictory/missing evidence, alternative hypotheses, the
recommended next experiment, and -- only if AI was actually used -- a
clearly labeled side-by-side of the deterministic and AI hypotheses, so a
reader never has to guess which parts of the report came from AI.

Limitations
-----------
Plain Markdown, no embedded charts/images -- this is a text report meant to
render cleanly in a terminal, a GitHub PR, or a plain text editor, not a
rich HTML document. Table columns are not escaped for pipe characters in
free-text fields beyond a basic replace, which is sufficient for the
short, controlled strings this tool itself generates.
"""

from __future__ import annotations

from perf_doctor.diagnosis.hypothesis import Hypothesis
from perf_doctor.evidence.model import EvidenceBundle
from perf_doctor.experiment.model import Experiment


def render_report(
    project_name: str,
    experiment_id: str,
    evidence: EvidenceBundle,
    rule_engine_hypothesis: Hypothesis | None,
    ai_hypothesis: Hypothesis | None,
) -> str:
    final = ai_hypothesis or rule_engine_hypothesis
    lines: list[str] = []

    lines.append(f"# perf-doctor report: {project_name}")
    lines.append("")
    lines.append(f"- **Experiment:** `{experiment_id}`")
    lines.append(
        f"- **Analysis window:** {evidence.window_start.isoformat()} → "
        f"{evidence.window_end.isoformat()}"
    )
    lines.append(f"- **Load level proxy:** `{evidence.load_level_source}`")
    ai_status = "enabled" if ai_hypothesis is not None else "not used (deterministic only)"
    lines.append(f"- **AI analysis:** {ai_status}")
    lines.append("")

    lines.append("## Primary hypothesis")
    lines.append("")
    if final is None or final.component is None:
        lines.append(
            "**No component shows sufficient independent evidence of being a scaling "
            "bottleneck within the tested load range.**"
        )
    else:
        lines.append(f"**{final.primary_hypothesis}**")
    lines.append("")
    if final is not None:
        lines.append(f"- **Status:** `{final.status}`")
        lines.append(f"- **Confidence:** {final.confidence} ({final.confidence_score:.2f})")
        lines.append(f"- **Produced by:** {final.produced_by}")
        lines.append("")
        lines.append(final.rationale)
        lines.append("")

    lines.append("## Supporting evidence")
    lines.append("")
    if final and final.supporting_evidence_categories:
        lines.append("| Category | Component | Description | Confidence |")
        lines.append("|---|---|---|---|")
        for item in evidence.items:
            if item.category in final.supporting_evidence_categories:
                lines.append(
                    f"| {item.category} | {item.component or '—'} | "
                    f"{_escape_cell(item.description)} | {item.confidence:.2f} |"
                )
        lines.append("")
    else:
        lines.append("_No supporting evidence categories were recorded._")
        lines.append("")

    lines.append("## Contradictory or missing evidence")
    lines.append("")
    if final and final.contradictory_or_missing_evidence:
        for note in final.contradictory_or_missing_evidence:
            lines.append(f"- {note}")
    else:
        lines.append("_None recorded._")
    lines.append("")

    lines.append("## Alternative hypotheses")
    lines.append("")
    if final and final.alternative_hypotheses:
        for alt in final.alternative_hypotheses:
            lines.append(f"- **{alt.label}** (confidence: {alt.confidence}) — {alt.rationale}")
    else:
        lines.append("_None recorded._")
    lines.append("")

    lines.append("## Recommended next experiment")
    lines.append("")
    if final is not None:
        exp = final.recommended_experiment
        lines.append(exp.description)
        lines.append("")
        lines.append("**Keep constant:**")
        for v in exp.variables_to_keep_constant:
            lines.append(f"- {v}")
        lines.append("")
        lines.append("**Metrics to observe:**")
        for m in exp.metrics_to_observe:
            lines.append(f"- {m}")
        lines.append("")
        lines.append(f"**If the hypothesis is correct:** {exp.expected_result_if_correct}")
        lines.append("")
        lines.append(f"**If the hypothesis is wrong:** {exp.expected_result_if_wrong}")
        lines.append("")

    if ai_hypothesis is not None and rule_engine_hypothesis is not None:
        lines.append("## Deterministic vs. AI-refined hypothesis")
        lines.append("")
        lines.append(
            "AI analysis was used for this report. Both hypotheses are shown for "
            "transparency; the AI hypothesis above was validated against the same "
            "evidence bundle before being accepted (see `perf_doctor.ai.grounding`)."
        )
        lines.append("")
        lines.append("| | Rule engine (deterministic) | AI-refined |")
        lines.append("|---|---|---|")
        lines.append(
            f"| Component | {rule_engine_hypothesis.component or '—'} | "
            f"{ai_hypothesis.component or '—'} |"
        )
        lines.append(
            f"| Confidence | {rule_engine_hypothesis.confidence} | {ai_hypothesis.confidence} |"
        )
        lines.append(
            f"| Hypothesis | {_escape_cell(rule_engine_hypothesis.primary_hypothesis)} | "
            f"{_escape_cell(ai_hypothesis.primary_hypothesis)} |"
        )
        lines.append("")

    lines.append("---")
    lines.append(
        "_This report describes a hypothesis, not a confirmed root cause. Run the "
        "recommended experiment and compare against this baseline "
        "(`perf-doctor compare`) before treating it as validated._"
    )

    return "\n".join(lines)


def render_report_for_experiment(experiment: Experiment) -> str:
    rule_engine_hypothesis = experiment.diagnosis.primary
    return render_report(
        project_name=experiment.metadata.project_name,
        experiment_id=experiment.metadata.id,
        evidence=experiment.evidence,
        rule_engine_hypothesis=rule_engine_hypothesis,
        ai_hypothesis=experiment.ai_hypothesis,
    )


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")
