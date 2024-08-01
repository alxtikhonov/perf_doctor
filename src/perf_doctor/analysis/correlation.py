"""Pearson and Spearman correlation analysis.

Responsibility
--------------
Quantify how strongly two aligned metrics move together -- e.g. "does
database pool wait time track overall p95 latency" -- as one input to the
rule-based diagnosis engine. Correlation is evidence, never proof: this
module only ever reports observed statistical association.

Input model
-----------
Two aligned ``pandas.Series`` (same index, typically the normalized
dataset's shared time grid) plus
:class:`~perf_doctor.config.models.CorrelationThresholds`.

Output model
------------
:class:`~perf_doctor.analysis.signals.CorrelationSignal`, carrying both
Pearson (linear) and Spearman (monotonic, rank-based) coefficients plus
their p-values.

Algorithm
---------
1. Align the two series on their shared index and drop any timestamp
   missing a value on either side.
2. Compute Pearson's r and Spearman's rho with ``scipy.stats``.
3. A correlation is "detected" (i.e. worth surfacing as evidence) only if
   *both* conditions hold: at least one coefficient's magnitude is at or
   above ``strong_coefficient``, and at least one p-value is below
   ``significance_alpha``.

Why both Pearson and Spearman
------------------------------
Pearson assumes a roughly linear relationship and is sensitive to outliers;
Spearman only requires a monotonic relationship and is robust to outliers
and nonlinear-but-monotonic effects (e.g. a saturating queueing curve).
Reporting both lets the evidence layer and any human reviewer judge whether
an apparent "strong correlation" is a clean linear effect or a noisier
monotonic one.

Limitations
-----------
- Correlation says nothing about causation or direction; two metrics can be
  correlated because they share a common cause (e.g. both driven by
  offered load) rather than one causing the other. The rule engine treats
  correlation as corroborating evidence, never as sufficient evidence on
  its own.
- Small sample sizes inflate both coefficients and their apparent
  significance; callers should be cautious with fewer than ~10-15 aligned
  points, though this module does not itself refuse to compute below that.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from perf_doctor.analysis.signals import CorrelationSignal
from perf_doctor.config.models import CorrelationThresholds


def compute_correlation(
    x: pd.Series,
    y: pd.Series,
    thresholds: CorrelationThresholds,
    x_metric: str,
    y_metric: str,
) -> CorrelationSignal:
    df = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(df) < 4:
        return CorrelationSignal(
            x_metric=x_metric, y_metric=y_metric, detected=False, note="insufficient_data"
        )

    if df["x"].nunique() < 2 or df["y"].nunique() < 2:
        return CorrelationSignal(
            x_metric=x_metric, y_metric=y_metric, detected=False, note="no_variation"
        )

    pearson_r, pearson_p = stats.pearsonr(df["x"], df["y"])
    spearman_r, spearman_p = stats.spearmanr(df["x"], df["y"])

    strong = (
        abs(pearson_r) >= thresholds.strong_coefficient
        or abs(spearman_r) >= thresholds.strong_coefficient
    )
    significant = (
        pearson_p < thresholds.significance_alpha or spearman_p < thresholds.significance_alpha
    )
    detected = bool(strong and significant)

    confidence = (
        float(np.clip(max(abs(pearson_r), abs(spearman_r)), 0.0, 0.95)) if detected else 0.0
    )

    return CorrelationSignal(
        x_metric=x_metric,
        y_metric=y_metric,
        detected=detected,
        pearson_r=float(pearson_r),
        pearson_p=float(pearson_p),
        spearman_r=float(spearman_r),
        spearman_p=float(spearman_p),
        confidence=confidence,
    )
