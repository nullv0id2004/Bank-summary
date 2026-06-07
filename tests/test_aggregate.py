"""Category rollups, totals, and percentages — hand-checked with Decimal."""

from datetime import date
from decimal import Decimal

from src import aggregate
from src.schemas import ParsedStatement, StatementMetadata, Transaction


def txn(desc, cr_dr, amount, category):
    amt = Decimal(str(amount))
    return Transaction(
        txn_date=date(2026, 1, 1),
        description=desc,
        cr_dr=cr_dr,
        amount_signed=amt if cr_dr == "Cr." else -amt,
        amount_abs=amt,
        category=category,
    )


def _ps():
    txns = [
        txn("INT1", "Cr.", "33", "Bank Interest Income"),
        txn("INT2", "Cr.", "48", "Bank Interest Income"),
        txn("LPG1", "Cr.", "17.88", "LPG Subsidy (Govt.)"),
        txn("LPG2", "Cr.", "17.88", "LPG Subsidy (Govt.)"),
        txn("SMS1", "Dr.", "2.07", "Bank Charges - SMS"),
        txn("SMS2", "Dr.", "4.72", "Bank Charges - SMS"),
        txn("ATOM", "Dr.", "29000", "Investment Payment - ATOM (Stock/MF)"),
    ]
    meta = StatementMetadata(opening_balance=Decimal("100"), closing_balance=Decimal("-28790.03"))
    return ParsedStatement(metadata=meta, transactions=txns)


def test_totals():
    s = aggregate.aggregate(_ps())
    assert s.total_credits == Decimal("116.76")
    assert s.total_debits == Decimal("29006.79")
    assert s.net_movement == Decimal("-28890.03")
    assert s.transaction_count == 7
    assert s.credit_count == 4
    assert s.debit_count == 3


def test_category_rollup_sorted_with_pct():
    s = aggregate.aggregate(_ps())
    top_credit = s.credit_categories[0]
    assert top_credit["category"] == "Bank Interest Income"
    assert top_credit["amount"] == Decimal("81")
    assert top_credit["count"] == 2
    # Percentages within a section sum to 1.
    assert sum(r["pct"] for r in s.credit_categories) == Decimal("1")

    top_debit = s.debit_categories[0]
    assert top_debit["category"] == "Investment Payment - ATOM (Stock/MF)"
    assert top_debit["amount"] == Decimal("29000")


def test_balances_passed_through():
    s = aggregate.aggregate(_ps())
    assert s.opening_balance == Decimal("100")
    assert s.closing_balance == Decimal("-28790.03")
