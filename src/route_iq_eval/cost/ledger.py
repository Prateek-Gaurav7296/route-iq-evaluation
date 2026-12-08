from __future__ import annotations

from dataclasses import dataclass, field


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class BudgetLedger:
    limit_usd: float
    committed_usd: float = 0.0
    reserved_usd: float = 0.0
    entries: list[dict[str, float | str]] = field(default_factory=list)

    @property
    def available_usd(self) -> float:
        return self.limit_usd - self.committed_usd - self.reserved_usd

    def can_schedule(self, reserve_usd: float) -> bool:
        return self.available_usd >= reserve_usd

    def reserve(self, key: str, amount_usd: float) -> None:
        if not self.can_schedule(amount_usd):
            raise BudgetExceeded(
                f"budget exhausted: need {amount_usd:.6f}, available {self.available_usd:.6f}"
            )
        self.reserved_usd += amount_usd
        self.entries.append({"op": "reserve", "key": key, "amount": amount_usd})

    def settle(self, key: str, reserved_usd: float, actual_usd: float) -> None:
        self.reserved_usd = max(0.0, self.reserved_usd - reserved_usd)
        self.committed_usd += actual_usd
        self.entries.append(
            {"op": "settle", "key": key, "reserved": reserved_usd, "actual": actual_usd}
        )

    def release(self, key: str, reserved_usd: float) -> None:
        self.reserved_usd = max(0.0, self.reserved_usd - reserved_usd)
        self.entries.append({"op": "release", "key": key, "amount": reserved_usd})
