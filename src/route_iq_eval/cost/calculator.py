from __future__ import annotations

from route_iq_eval.contracts.enums import CostSource
from route_iq_eval.contracts.models import PricingRates, ProviderResult


def calculate_cost(usage_prompt: int | None, usage_completion: int | None, rates: PricingRates) -> float | None:
    if usage_prompt is None or usage_completion is None:
        return None
    input_cost = (usage_prompt / 1_000_000) * rates.input_usd_per_million
    output_cost = (usage_completion / 1_000_000) * rates.output_usd_per_million
    return input_cost + output_cost


def settle_cost(
    result: ProviderResult,
    rates: PricingRates,
    *,
    pessimistic_unknown_usd: float,
) -> tuple[float, float | None, CostSource]:
    """Return (ledger_amount, calculated_amount, source).

    Ledger amount is always >= 0 and is what the budget consumes.
    Cache replays do not consume budget.
    """
    calculated = calculate_cost(result.usage.prompt_tokens, result.usage.completion_tokens, rates)
    if result.cached:
        return 0.0, calculated, CostSource.CACHE_REPLAY
    if result.provider_cost_usd is not None:
        return result.provider_cost_usd, calculated, CostSource.PROVIDER
    if calculated is not None:
        return calculated, calculated, CostSource.CALCULATED
    return pessimistic_unknown_usd, None, CostSource.RESERVE
