from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from route_iq_eval.contracts.enums import CostSource, RequestStatus, SlotName, TaskCategory


class PricingRates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_usd_per_million: float = Field(ge=0)
    output_usd_per_million: float = Field(ge=0)
    cached_usd_per_million: float | None = Field(default=None, ge=0)


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str
    provider: str = "openrouter"
    model_version: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    pricing: PricingRates
    max_output_tokens: int = Field(default=512, ge=1)
    enabled: bool = True
    temperature: float = Field(default=0.0, ge=0, le=2)


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    task_category: TaskCategory
    input: dict[str, Any]
    expected: dict[str, Any]
    complexity: Literal["simple", "medium", "complex"] = "simple"
    evaluation_method: str
    required_capabilities: list[str] = Field(default_factory=list)


class DatasetManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    version: str
    task_category: TaskCategory
    cases: list[EvalCase]

    @field_validator("cases")
    @classmethod
    def cases_match_task(cls, cases: list[EvalCase], info) -> list[EvalCase]:
        category = info.data.get("task_category")
        if category is None:
            return cases
        mismatched = [c.id for c in cases if c.task_category != category]
        if mismatched:
            raise ValueError(f"cases do not match dataset task: {mismatched}")
        return cases


class TaskBakeOffConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: TaskCategory
    dataset_path: str
    candidate_model_ids: list[str] = Field(min_length=3, max_length=3)
    required_capabilities: list[str] = Field(default_factory=list)
    quality_min: float = Field(default=0.5, ge=0, le=1)
    max_output_tokens: int | None = Field(default=None, ge=1)


class EvaluationRunConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_usd: float = Field(default=10.0, gt=0)
    max_concurrency: int = Field(default=1, ge=1, le=8)
    request_timeout_s: float = Field(default=60.0, gt=0)
    max_retries: int = Field(default=2, ge=0, le=5)
    cache_enabled: bool = True
    pessimistic_unknown_cost_usd: float = Field(default=0.02, ge=0)
    tasks: list[TaskBakeOffConfig]


class ProviderUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None


class ProviderError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    status_code: int | None = None
    retryable: bool = False


class ProviderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output: str | None = None
    usage: ProviderUsage = Field(default_factory=ProviderUsage)
    latency_ms: float
    provider_cost_usd: float | None = None
    raw: dict[str, Any] = Field(default_factory=dict)
    error: ProviderError | None = None
    cached: bool = False
    original_latency_ms: float | None = None


class RequestRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_case_id: str
    model_id: str
    task: TaskCategory
    status: RequestStatus
    output: str | None = None
    parsed: dict[str, Any] | None = None
    error: str | None = None
    latency_ms: float | None = None
    latency_is_replayed: bool = False
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    provider_cost_usd: float | None = None
    calculated_cost_usd: float | None = None
    settled_cost_usd: float | None = None
    cost_source: CostSource = CostSource.UNKNOWN
    case_score: float | None = None
    metrics: dict[str, float] = Field(default_factory=dict)


class ModelTaskResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str
    provider: str
    task: TaskCategory
    eligible: bool
    disqualify_reason: str | None = None
    quality_score: float = 0.0
    quality_metrics: dict[str, float] = Field(default_factory=dict)
    mean_latency_ms: float | None = None
    p50_latency_ms: float | None = None
    mean_cost_usd: float | None = None
    total_cost_usd: float = 0.0
    n_ok: int = 0
    n_error: int = 0
    n_cached: int = 0
    n_cases: int = 0


class RoutingSlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot: SlotName
    model_id: str | None = None
    provider: str | None = None
    quality_score: float | None = None
    quality_metrics: dict[str, float] = Field(default_factory=dict)
    mean_cost_usd: float | None = None
    mean_latency_ms: float | None = None
    eligible: bool = False
    reason: str | None = None


class TaskRoutingEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: TaskCategory
    slots: dict[SlotName, RoutingSlot]
    excluded: list[dict[str, str]] = Field(default_factory=list)


class RoutingTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    eval_run_id: str
    budget_usd: float
    actual_cost_usd: float
    cost_completeness: str
    dataset_versions: dict[str, str]
    pricing_snapshot_id: str
    tasks: dict[TaskCategory, TaskRoutingEntry]
