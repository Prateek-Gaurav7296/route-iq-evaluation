from __future__ import annotations

import json
import statistics
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import structlog

from route_iq_eval.cache.store import ResponseCache
from route_iq_eval.contracts.enums import CostSource, RequestStatus, RunStatus, TaskCategory
from route_iq_eval.contracts.models import (
    EvaluationRunConfig,
    ModelConfig,
    ModelTaskResult,
    ProviderResult,
    RoutingTable,
    TaskBakeOffConfig,
    EvalCase,
)
from route_iq_eval.cost.calculator import settle_cost
from route_iq_eval.cost.ledger import BudgetExceeded, BudgetLedger
from route_iq_eval.datasets.loader import dataset_fingerprint, load_dataset
from route_iq_eval.persistence.store import SqliteStore
from route_iq_eval.ranking.slots import assign_slots
from route_iq_eval.tasks.prompts import build_messages
from route_iq_eval.tasks.scoring import score_case

log = structlog.get_logger(__name__)


class BakeOffEngine:
    def __init__(
        self,
        *,
        config: EvaluationRunConfig,
        models: dict[str, ModelConfig],
        provider,
        store: SqliteStore,
        cache: ResponseCache,
        project_root: Path,
    ) -> None:
        self.config = config
        self.models = models
        self.provider = provider
        self.store = store
        self.cache = cache
        self.project_root = project_root
        self.ledger = BudgetLedger(limit_usd=config.budget_usd)

    def run(self, run_id: str | None = None) -> RoutingTable:
        run_id = run_id or uuid.uuid4().hex
        created_at = datetime.now(UTC).isoformat()
        snapshot_id = f"snap_{created_at[:10]}"
        self.store.create_run(
            run_id,
            created_at,
            self.config.budget_usd,
            self.config.model_dump_json(),
            snapshot_id,
        )
        estimated = self._estimate_cost()
        self.store.update_run(run_id, estimated_cost_usd=estimated)
        if estimated > self.config.budget_usd:
            log.warning("estimate_exceeds_budget", estimated=estimated, budget=self.config.budget_usd)
        dataset_versions: dict[str, str] = {}
        task_results: dict[TaskCategory, list[ModelTaskResult]] = {}
        unknown_costs = 0
        known_costs = 0
        stopped = False
        try:
            for task_cfg in self.config.tasks:
                dataset = load_dataset(self.project_root / task_cfg.dataset_path)
                dataset_versions[task_cfg.task.value] = dataset_fingerprint(dataset)
                model_rows: list[ModelTaskResult] = []
                for model_id in task_cfg.candidate_model_ids:
                    model = self.models[model_id]
                    if stopped:
                        model_rows.append(
                            self._ineligible(
                                model, task_cfg.task, len(dataset.cases), "not_scheduled_budget"
                            )
                        )
                        continue
                    row, stop, u, k = self._evaluate_model(run_id, task_cfg, model, dataset.cases)
                    unknown_costs += u
                    known_costs += k
                    model_rows.append(row)
                    self.store.replace_model_result(run_id, row.model_dump(mode="json"))
                    if stop:
                        stopped = True
                task_results[task_cfg.task] = model_rows
        except Exception:
            self.store.update_run(run_id, status=RunStatus.FAILED.value, actual_cost_usd=self.ledger.committed_usd)
            raise
        routing_tasks = {
            task: assign_slots(task, rows) for task, rows in task_results.items()
        }
        completeness = "complete" if unknown_costs == 0 else ("partial" if known_costs else "unknown")
        status = RunStatus.STOPPED_BUDGET if stopped else RunStatus.COMPLETED
        self.store.update_run(
            run_id,
            status=status.value,
            actual_cost_usd=self.ledger.committed_usd,
            cost_completeness=completeness,
        )
        return RoutingTable(
            eval_run_id=run_id,
            budget_usd=self.config.budget_usd,
            actual_cost_usd=self.ledger.committed_usd,
            cost_completeness=completeness,
            dataset_versions=dataset_versions,
            pricing_snapshot_id=snapshot_id,
            tasks=routing_tasks,
        )

    def _estimate_cost(self) -> float:
        total = 0.0
        for task_cfg in self.config.tasks:
            dataset = load_dataset(self.project_root / task_cfg.dataset_path)
            est_in, est_out = _token_priors(task_cfg.task)
            for model_id in task_cfg.candidate_model_ids:
                rates = self.models[model_id].pricing
                per = (est_in / 1_000_000) * rates.input_usd_per_million + (
                    est_out / 1_000_000
                ) * rates.output_usd_per_million
                total += per * len(dataset.cases)
        return total

    def _evaluate_model(
        self,
        run_id: str,
        task_cfg: TaskBakeOffConfig,
        model: ModelConfig,
        cases: list[EvalCase],
    ) -> tuple[ModelTaskResult, bool, int, int]:
        missing_caps = [c for c in task_cfg.required_capabilities if c not in model.capabilities]
        if missing_caps or not model.enabled:
            reason = "disabled" if not model.enabled else f"missing_capabilities:{','.join(missing_caps)}"
            result = self._ineligible(model, task_cfg.task, len(cases), reason)
            return result, False, 0, 0

        records = []
        unknown = 0
        known = 0
        stopped = False
        done = self.store.completed_keys(run_id)
        max_tokens = task_cfg.max_output_tokens or model.max_output_tokens
        for case in cases:
            key = (task_cfg.task.value, model.model_id, case.id)
            if key in done:
                continue
            reserve = self.config.pessimistic_unknown_cost_usd
            try:
                self.ledger.reserve(f"{model.model_id}:{case.id}", reserve)
            except BudgetExceeded:
                stopped = True
                break
            provider_result = self._call_with_retry(model, case, max_tokens)
            settled, calculated, source = settle_cost(
                provider_result,
                model.pricing,
                pessimistic_unknown_usd=self.config.pessimistic_unknown_cost_usd,
            )
            self.ledger.settle(f"{model.model_id}:{case.id}", reserve, settled)
            if source in {CostSource.UNKNOWN, CostSource.RESERVE}:
                unknown += 1
            else:
                known += 1
            status = RequestStatus.ERROR
            case_score = None
            metrics: dict[str, float] = {}
            parsed = None
            if provider_result.error:
                error = provider_result.error.message
            else:
                error = None
                status = RequestStatus.CACHED if provider_result.cached else RequestStatus.OK
                case_score, metrics, parsed = score_case(case, provider_result.output)
            record = {
                "task": task_cfg.task.value,
                "model_id": model.model_id,
                "test_case_id": case.id,
                "status": status.value if not provider_result.error else RequestStatus.ERROR.value,
                "output": provider_result.output,
                "error": error,
                "latency_ms": provider_result.original_latency_ms
                if provider_result.cached
                else provider_result.latency_ms,
                "latency_is_replayed": provider_result.cached,
                "prompt_tokens": provider_result.usage.prompt_tokens,
                "completion_tokens": provider_result.usage.completion_tokens,
                "cached_tokens": provider_result.usage.cached_tokens,
                "reasoning_tokens": provider_result.usage.reasoning_tokens,
                "provider_cost_usd": provider_result.provider_cost_usd,
                "calculated_cost_usd": calculated,
                "settled_cost_usd": settled,
                "cost_source": source.value,
                "case_score": case_score,
                "metrics": metrics,
            }
            self.store.upsert_request(run_id, record)
            records.append(record)
            log.info(
                "case_complete",
                task=task_cfg.task.value,
                model=model.model_id,
                case=case.id,
                status=record["status"],
                settled=settled,
                budget_used=self.ledger.committed_usd,
            )
        loaded = [
            dict(row)
            for row in self.store.load_requests(run_id)
            if row["task"] == task_cfg.task.value and row["model_id"] == model.model_id
        ]
        return self._aggregate(model, task_cfg, cases, loaded), stopped, unknown, known

    def _call_with_retry(self, model: ModelConfig, case: EvalCase, max_tokens: int) -> ProviderResult:
        messages = build_messages(case)
        cache_key = ResponseCache.make_key(
            provider=model.provider,
            model_id=model.model_id,
            messages=messages,
            temperature=model.temperature,
            max_tokens=max_tokens,
        )
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        last: ProviderResult | None = None
        for attempt in range(self.config.max_retries + 1):
            last = self.provider.complete(
                model_id=model.model_id,
                messages=messages,
                temperature=model.temperature,
                max_tokens=max_tokens,
                timeout_s=self.config.request_timeout_s,
            )
            if last.error is None:
                self.cache.put(cache_key, last)
                return last
            if not last.error.retryable or attempt == self.config.max_retries:
                return last
            time.sleep(min(2**attempt, 8))
        assert last is not None
        return last

    def _aggregate(
        self,
        model: ModelConfig,
        task_cfg: TaskBakeOffConfig,
        cases: list[EvalCase],
        rows: list[dict],
    ) -> ModelTaskResult:
        n_ok = sum(1 for r in rows if r["status"] in {"ok", "cached"})
        n_error = sum(1 for r in rows if r["status"] == "error")
        n_cached = sum(1 for r in rows if r["status"] == "cached" or r["latency_is_replayed"])
        scores = [r["case_score"] for r in rows if r["case_score"] is not None]
        quality = statistics.fmean(scores) if scores else 0.0
        live_latencies = [
            r["latency_ms"]
            for r in rows
            if r["latency_ms"] is not None and not r["latency_is_replayed"]
        ]
        costs = [r["settled_cost_usd"] for r in rows if r["settled_cost_usd"] is not None]
        metric_keys = set()
        parsed_metrics: list[dict] = []
        for r in rows:
            raw = r["metrics_json"] if "metrics_json" in r.keys() else r.get("metrics")
            metrics = json.loads(raw) if isinstance(raw, str) else (raw or {})
            parsed_metrics.append(metrics)
            metric_keys.update(metrics.keys())
        quality_metrics: dict[str, float] = {}
        for key in metric_keys:
            values = [float(m[key]) for m in parsed_metrics if key in m]
            if values:
                quality_metrics[key] = statistics.fmean(values)
        complete = n_ok == len(cases)
        eligible = complete and quality >= task_cfg.quality_min
        reason = None
        if not complete:
            reason = "incomplete_run"
        elif quality < task_cfg.quality_min:
            reason = "below_quality_threshold"
        return ModelTaskResult(
            model_id=model.model_id,
            provider=model.provider,
            task=task_cfg.task,
            eligible=eligible,
            disqualify_reason=reason,
            quality_score=quality,
            quality_metrics=quality_metrics,
            mean_latency_ms=statistics.fmean(live_latencies) if live_latencies else None,
            p50_latency_ms=statistics.median(live_latencies) if live_latencies else None,
            mean_cost_usd=statistics.fmean(costs) if costs else None,
            total_cost_usd=sum(costs),
            n_ok=n_ok,
            n_error=n_error,
            n_cached=n_cached,
            n_cases=len(cases),
        )

    def _ineligible(
        self, model: ModelConfig, task: TaskCategory, n_cases: int, reason: str
    ) -> ModelTaskResult:
        return ModelTaskResult(
            model_id=model.model_id,
            provider=model.provider,
            task=task,
            eligible=False,
            disqualify_reason=reason,
            n_cases=n_cases,
        )


def _token_priors(task: TaskCategory) -> tuple[int, int]:
    return {
        TaskCategory.CREATIVE_WRITING: (220, 180),
        TaskCategory.SUMMARISATION: (400, 90),
        TaskCategory.CODING: (280, 160),
        TaskCategory.EXTRACTION: (350, 80),
        TaskCategory.DOC_QA: (500, 60),
    }[task]
