from __future__ import annotations

from route_iq_eval.contracts.enums import SlotName, TaskCategory
from route_iq_eval.contracts.models import ModelTaskResult, RoutingSlot, TaskRoutingEntry


def assign_slots(task: TaskCategory, results: list[ModelTaskResult]) -> TaskRoutingEntry:
    excluded = [
        {"model_id": item.model_id, "reason": item.disqualify_reason or "ineligible"}
        for item in results
        if not item.eligible
    ]
    eligible = [item for item in results if item.eligible]
    slots: dict[SlotName, RoutingSlot] = {
        SlotName.HIGH: RoutingSlot(slot=SlotName.HIGH, reason="no_eligible_model"),
        SlotName.GOOD: RoutingSlot(slot=SlotName.GOOD, reason="no_eligible_model"),
        SlotName.CHEAPEST: RoutingSlot(slot=SlotName.CHEAPEST, reason="no_eligible_model"),
    }
    if not eligible:
        return TaskRoutingEntry(task=task, slots=slots, excluded=excluded)

    high = max(eligible, key=lambda m: (m.quality_score, -(m.mean_cost_usd or 1e9)))
    slots[SlotName.HIGH] = _slot(SlotName.HIGH, high, "highest_quality_among_eligible")

    remaining = [m for m in eligible if m.model_id != high.model_id]
    if not remaining:
        slots[SlotName.CHEAPEST] = _slot(
            SlotName.CHEAPEST, high, "only_eligible_model_also_fills_cheapest"
        )
        return TaskRoutingEntry(task=task, slots=slots, excluded=excluded)

    def cost_key(model: ModelTaskResult) -> float:
        return model.mean_cost_usd if model.mean_cost_usd is not None else 1e9

    cheapest = min(remaining, key=cost_key)
    slots[SlotName.CHEAPEST] = _slot(SlotName.CHEAPEST, cheapest, "lowest_mean_cost_distinct_from_high")

    leftover = [m for m in remaining if m.model_id != cheapest.model_id]
    if leftover:
        good = max(leftover, key=lambda m: (m.quality_score, -cost_key(m)))
        slots[SlotName.GOOD] = _slot(SlotName.GOOD, good, "remaining_eligible_candidate")
    else:
        slots[SlotName.GOOD] = RoutingSlot(
            slot=SlotName.GOOD,
            reason="only_two_eligible_models_high_and_cheapest_filled",
        )
    return TaskRoutingEntry(task=task, slots=slots, excluded=excluded)


def _slot(name: SlotName, model: ModelTaskResult, reason: str) -> RoutingSlot:
    return RoutingSlot(
        slot=name,
        model_id=model.model_id,
        provider=model.provider,
        quality_score=model.quality_score,
        quality_metrics=model.quality_metrics,
        mean_cost_usd=model.mean_cost_usd,
        mean_latency_ms=model.mean_latency_ms,
        eligible=True,
        reason=reason,
    )
