from route_iq_eval.contracts.enums import SlotName, TaskCategory
from route_iq_eval.contracts.models import ModelTaskResult
from route_iq_eval.ranking.slots import assign_slots


def _row(model_id: str, quality: float, cost: float, eligible: bool = True) -> ModelTaskResult:
    return ModelTaskResult(
        model_id=model_id,
        provider="openrouter",
        task=TaskCategory.SUMMARISATION,
        eligible=eligible,
        quality_score=quality,
        mean_cost_usd=cost,
        mean_latency_ms=800,
        n_ok=10,
        n_cases=10,
        disqualify_reason=None if eligible else "below_quality_threshold",
    )


def test_slots_are_distinct_high_good_cheapest():
    rows = [
        _row("expensive-best", 0.9, 0.02),
        _row("mid", 0.8, 0.01),
        _row("cheap", 0.7, 0.001),
    ]
    table = assign_slots(TaskCategory.SUMMARISATION, rows)
    assert table.slots[SlotName.HIGH].model_id == "expensive-best"
    assert table.slots[SlotName.CHEAPEST].model_id == "cheap"
    assert table.slots[SlotName.GOOD].model_id == "mid"


def test_failed_quality_never_occupies_a_slot():
    rows = [
        _row("winner", 0.9, 0.02),
        _row("fail", 0.1, 0.0001, eligible=False),
        _row("other", 0.7, 0.01),
    ]
    table = assign_slots(TaskCategory.DOC_QA, rows)
    occupied = {slot.model_id for slot in table.slots.values() if slot.model_id}
    assert "fail" not in occupied
    assert table.excluded[0]["model_id"] == "fail"
