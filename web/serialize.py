"""Turn the pipeline's domain objects into JSON-friendly dicts for the frontend.

Money is ``Decimal`` throughout the pipeline; here it becomes ``float`` purely for
transport/display (the authoritative, full-precision figures live in the rendered
workbook + JSON export). Dates become ISO strings.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from src.aggregate import ComputedSummary
from src.review import ReviewItem
from src.schemas import ParsedStatement


def _num(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _category_rows(rows: list[dict]) -> list[dict]:
    return [
        {
            "category": r["category"],
            "count": r["count"],
            "amount": _num(r["amount"]),
            "pct": _num(r["pct"]),
        }
        for r in rows
    ]


def serialize_result(
    ps: ParsedStatement,
    summary: ComputedSummary,
    review_items: list[ReviewItem],
    cost: dict,
) -> dict:
    """Build the canonical JSON payload the frontend renders."""
    m = ps.metadata
    return {
        "metadata": {
            "bank_name": m.bank_name,
            "account_holder": m.account_holder,
            "account_no": m.account_no,
            "currency": m.currency,
            "period_start": _iso(m.period_start),
            "period_end": _iso(m.period_end),
            "opening_balance": _num(m.opening_balance),
            "closing_balance": _num(m.closing_balance),
        },
        "reconciled": ps.reconciled,
        "warnings": list(ps.warnings),
        "summary": {
            "total_credits": _num(summary.total_credits),
            "total_debits": _num(summary.total_debits),
            "net_movement": _num(summary.net_movement),
            "transaction_count": summary.transaction_count,
            "credit_count": summary.credit_count,
            "debit_count": summary.debit_count,
            "opening_balance": _num(summary.opening_balance),
            "closing_balance": _num(summary.closing_balance),
            "period_start": _iso(summary.period_start),
            "period_end": _iso(summary.period_end),
            "credit_categories": _category_rows(summary.credit_categories),
            "debit_categories": _category_rows(summary.debit_categories),
        },
        "transactions": [
            {
                "srl": t.srl,
                "txn_date": _iso(t.txn_date),
                "value_date": _iso(t.value_date),
                "description": t.description,
                "cheque_no": t.cheque_no,
                "cr_dr": t.cr_dr,
                "amount_abs": _num(t.amount_abs),
                "amount_signed": _num(t.amount_signed),
                "balance": _num(t.balance),
                "category": t.category,
                "remarks": t.remarks,
            }
            for t in ps.transactions
        ],
        "review_items": [
            {
                "srl": r.srl,
                "txn_date": _iso(r.txn_date),
                "description": r.description,
                "cr_dr": r.cr_dr,
                "amount_abs": _num(r.amount_abs),
                "category": r.category,
                "question": r.question,
            }
            for r in review_items
        ],
        "cost": cost,
    }
