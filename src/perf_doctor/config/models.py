"""Configuration models.

Responsibility
--------------
Define the schema of a perf-doctor project configuration file (YAML), which
tells the tool: where the load-test results live, how to reach Prometheus
and which queries map to which logical metric names, what the system's
architecture looks like (components, dependencies, capacities), what
sensitivity thresholds the deterministic analysis should use, and how (or
whether) to call out to an AI provider.

Input model
-----------
A YAML file on disk (see ``perf_doctor.config.loader``).

Output model
------------
:class:`AppConfig`, a fully validated, typed configuration object used by
every other module. Nothing downstream reads YAML directly.

Algorithm
---------
Pure data validation via Pydantic; no business logic lives here.

Limitations
-----------
Thresholds are global defaults with optional per-metric overrides; they are
deliberately simple (ratios and fixed durations) rather than adaptive/
statistically fitted, because predictable, explainable thresholds are more
valuable for a diagnostics tool than opaque auto-tuning.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class LoadTestSourceConfig(BaseModel):
    """Where to find load-test results and how to parse them."""

    format: Literal["locust_csv", "k6_json"]
    path: Path
    #: Bucket width for raw-point formats (k6 JSON). Pre-aggregated Locust CSV
    #: ignores it. Defaults to 1 second.
    bucket_seconds: int = Field(default=1, gt=0)


class PrometheusSourceConfig(BaseModel):
    """How to reach Prometheus and which queries map to which metric names.

    ``queries`` maps a *logical* metric name (used everywhere else in the
    system) to a raw PromQL expression. Keeping this mapping explicit and
    user-owned is what lets the architecture context and rule engine talk
    about "the DB pool" instead of a specific PromQL string.
    """

    base_url: str
    step_seconds: int = Field(default=15, gt=0)
    timeout_seconds: float = Field(default=30.0, gt=0)
    queries: dict[str, str] = Field(default_factory=dict)


class ArchitectureComponent(BaseModel):
    """A logical component of the system under test.

    This is user-declared ground truth. The analysis engine and the AI layer
    are only ever allowed to reason about components that appear here -- see
    ``perf_doctor.ai.grounding`` for how that is enforced for AI output.

    ``metric_capacities`` maps a *specific* metric name (which must also
    appear in ``metrics``) to its capacity, e.g.
    ``{"db_pool_active_connections": 50}``. Capacity is deliberately scoped
    per-metric rather than per-component: a component can report several
    metrics of very different units (a connection count, a wait time in
    milliseconds), and only some of them have a meaningful "capacity" to
    divide by at all.
    """

    name: str
    kind: str  # free text, e.g. "application", "connection_pool", "queue_consumer", "database"
    depends_on: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    metric_capacities: dict[str, float] = Field(default_factory=dict)
    notes: str | None = None


class ArchitectureContext(BaseModel):
    """The full, user-declared system topology."""

    components: list[ArchitectureComponent] = Field(default_factory=list)

    def component_names(self) -> set[str]:
        return {c.name for c in self.components}

    def metrics_for(self, component_name: str) -> list[str]:
        for c in self.components:
            if c.name == component_name:
                return c.metrics
        return []

    def component_for_metric(self, metric_name: str) -> str | None:
        for c in self.components:
            if metric_name in c.metrics:
                return c.name
        return None

    def get(self, name: str) -> ArchitectureComponent | None:
        for c in self.components:
            if c.name == name:
                return c
        return None


class PlateauThresholds(BaseModel):
    """Sensitivity knobs for throughput plateau detection."""

    min_growth_rate_ratio: float = 0.15
    min_points_after: int = 3


class InflectionThresholds(BaseModel):
    """Sensitivity knobs for latency inflection detection."""

    min_slope_ratio_increase: float = 2.0
    smoothing_window: int = 3
    min_points_after: int = 2
    min_relative_latency_growth: float = 0.2


class SaturationThresholds(BaseModel):
    """Sensitivity knobs for resource saturation detection.

    Defaults (0.85 threshold, 0.6 sustained fraction) were chosen to match
    the built-in synthetic scenarios in ``perf_doctor.synthetic`` -- tune
    per-project via ``per_metric_threshold`` rather than changing these
    globally unless you have a specific reason to.
    """

    default_threshold_ratio: float = 0.85
    sustained_fraction: float = 0.6
    per_metric_threshold: dict[str, float] = Field(default_factory=dict)


class TrendThresholds(BaseModel):
    """Sensitivity knobs for monotonic trend detection."""

    significance_alpha: float = 0.05
    min_relative_slope: float = 0.05


class CorrelationThresholds(BaseModel):
    """Sensitivity knobs for correlation analysis."""

    significance_alpha: float = 0.05
    strong_coefficient: float = 0.6


class AnalysisThresholds(BaseModel):
    """All sensitivity knobs for the deterministic analysis engine."""

    plateau: PlateauThresholds = Field(default_factory=PlateauThresholds)
    inflection: InflectionThresholds = Field(default_factory=InflectionThresholds)
    saturation: SaturationThresholds = Field(default_factory=SaturationThresholds)
    trend: TrendThresholds = Field(default_factory=TrendThresholds)
    correlation: CorrelationThresholds = Field(default_factory=CorrelationThresholds)
    min_independent_signals_for_primary: int = 2


class AIConfig(BaseModel):
    """Optional AI analysis configuration. Disabled unless explicitly enabled."""

    enabled: bool = False
    provider: Literal["null", "openai_compatible"] = "null"
    base_url: str | None = None
    model: str | None = None
    api_key_env: str | None = None
    max_output_tokens: int = 1500
    request_timeout_seconds: float = 60.0

    @model_validator(mode="after")
    def _validate_provider_requirements(self) -> AIConfig:
        missing_fields = not self.base_url or not self.model
        if self.enabled and self.provider == "openai_compatible" and missing_fields:
            raise ValueError(
                "ai.base_url and ai.model are required when provider=openai_compatible"
            )
        return self


class ResamplingConfig(BaseModel):
    """Time normalization / resampling parameters."""

    frequency_seconds: int = Field(default=15, gt=0)
    interpolation_limit: int = Field(default=2, ge=0)


class AppConfig(BaseModel):
    """Top-level, fully validated perf-doctor project configuration."""

    project_name: str
    load_test: LoadTestSourceConfig
    prometheus: PrometheusSourceConfig | None = None
    architecture: ArchitectureContext = Field(default_factory=ArchitectureContext)
    resampling: ResamplingConfig = Field(default_factory=ResamplingConfig)
    analysis: AnalysisThresholds = Field(default_factory=AnalysisThresholds)
    ai: AIConfig = Field(default_factory=AIConfig)
    experiments_dir: Path = Path("./experiments")

    def unqueried_architecture_metrics(self) -> list[str]:
        """Metric names declared against an architecture component that have
        no corresponding Prometheus query, and so will never produce any
        evidence for that component. Used by the CLI to warn -- not to
        fail validation, since a project may intentionally declare a
        component before wiring up its metrics."""
        if self.prometheus is None:
            declared = {m for c in self.architecture.components for m in c.metrics}
            return sorted(declared)
        queried = set(self.prometheus.queries.keys())
        declared = {m for c in self.architecture.components for m in c.metrics}
        return sorted(declared - queried)
