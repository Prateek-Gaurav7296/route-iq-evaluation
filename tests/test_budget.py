import pytest

from route_iq_eval.cost.ledger import BudgetExceeded, BudgetLedger


def test_budget_hard_stop_before_next_reserve():
    ledger = BudgetLedger(limit_usd=0.05)
    ledger.reserve("a", 0.02)
    ledger.settle("a", 0.02, 0.02)
    ledger.reserve("b", 0.02)
    ledger.settle("b", 0.02, 0.02)
    with pytest.raises(BudgetExceeded):
        ledger.reserve("c", 0.02)
    assert ledger.committed_usd == pytest.approx(0.04)
