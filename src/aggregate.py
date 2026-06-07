"""Deterministic numbers, computed in code — the test oracle for the Excel formulas.

Produces total credits/debits/net, and per-category credit & debit rollups with
counts and % of section total. These feed the JSON export and must equal what the
workbook's SUMIFS/COUNTIFS formulas recompute.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from src.schemas import ParsedStatement

_ZERO = Decimal("0")


@dataclass
class ComputedSummary:
    total_credits: Decimal
    total_debits: Decimal
    net_movement: Decimal
    credit_count: int
    debit_count: int
    transaction_count: int
    credit_categories: list[dict] = field(default_factory=list)  # {category,count,amount,pct}
    debit_categories: list[dict] = field(default_factory=list)
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    period_start: object | None = None
    period_end: object | None = None


def _rollup(transactions, direction: str) -> tuple[list[dict], Decimal, int]:
    by_cat: dict[str, list] = defaultdict(lambda: [0, _ZERO])  # cat -> [count, amount]
    for t in transactions:
        if t.cr_dr == direction:
            entry = by_cat[t.category or "Uncategorized"]
            entry[0] += 1
            entry[1] += t.amount_abs
    total = sum((amt for _, amt in by_cat.values()), _ZERO)
    count = sum(cnt for cnt, _ in by_cat.values())
    rows = [
        {
            "category": cat,
            "count": cnt,
            "amount": amt,
            "pct": (amt / total) if total else _ZERO,
        }
        for cat, (cnt, amt) in by_cat.items()
    ]
    rows.sort(key=lambda r: r["amount"], reverse=True)
    return rows, total, count


def aggregate(ps: ParsedStatement) -> ComputedSummary:
    txns = ps.transactions
    credit_rows, total_credits, credit_count = _rollup(txns, "Cr.")
    debit_rows, total_debits, debit_count = _rollup(txns, "Dr.")
    return ComputedSummary(
        total_credits=total_credits,
        total_debits=total_debits,
        net_movement=total_credits - total_debits,
        credit_count=credit_count,
        debit_count=debit_count,
        transaction_count=len(txns),
        credit_categories=credit_rows,
        debit_categories=debit_rows,
        opening_balance=ps.metadata.opening_balance,
        closing_balance=ps.metadata.closing_balance,
        period_start=ps.metadata.period_start,
        period_end=ps.metadata.period_end,
    )
