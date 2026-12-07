import pytest

from app.ai.rag import chunk_text
from app.core.expressions import ExpressionError, evaluate, number_to_words
from app.services.calculators import amortization_schedule, installment


def test_expressions_basic_and_safe():
    ctx = {"loan": {"amount": 30000}, "metrics": {"dbr": 42.5}, "collateral": [{"type": "VEHICLE", "value": 10}]}
    assert evaluate("loan.amount > 20000 and metrics.dbr <= 45", ctx) is True
    assert evaluate("'VEHICLE' in pluck(collateral, 'type')", ctx) is True
    assert evaluate("fmt_money(loan.amount)", ctx) == "30,000.00"
    assert evaluate("missing.attr", ctx) is None
    assert evaluate("missing.attr > 3", ctx) is False
    for bad in ("__import__('os')", "loan.__class__", "(lambda: 1)()", "[x for x in range(3)]", "open('x')"):
        with pytest.raises(ExpressionError):
            evaluate(bad, ctx)


def test_number_to_words():
    assert number_to_words(18000, "USD") == "Eighteen thousand USD"
    assert number_to_words(1250.5) == "One thousand two hundred and fifty and fifty cents"


def test_installment_and_schedule():
    assert installment(10000, 0, 10) == 1000
    pay = installment(18000, 7.25, 60)
    assert 358 < pay < 359
    rows = amortization_schedule(18000, 7.25, 60)
    assert len(rows) == 60 and rows[-1]["balance"] == 0


def test_chunking_keeps_headings():
    text = "# Policy\n\n## 4. Repayment Capacity\n\n4.2 Maximum DBR is 50%.\n\n## 5. Credit History\n\nBureau report."
    chunks = chunk_text(text, size=60, overlap=0)
    assert any(c["heading"].startswith("4. Repayment") and "DBR" in c["content"] for c in chunks)
