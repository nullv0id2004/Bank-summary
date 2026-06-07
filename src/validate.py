"""Reconciliation, opening/closing derivation, per-row balance checks, dedupe.

Correctness is bank-agnostic: it depends only on the running balance and the
signed amounts, not on layout.

Opening balance is the balance *before* the first transaction
(``first.balance − first.amount_signed``) — using the first row's
post-transaction balance is the off-by-one bug in the sample (the ₹17.88 gap).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from config import RECON_TOLERANCE
from src.schemas import ParsedStatement

log = logging.getLogger(__name__)


@dataclass
class ReconResult:
    reconciled: bool | None
    attempted: bool
    reason: str
    diff: Decimal | None = None


def dedupe(transactions):
    """Drop exact-duplicate rows (same date, description, signed amount, balance)."""
    seen = set()
    out = []
    dropped = 0
    for t in transactions:
        key = (t.txn_date, t.description, t.amount_signed, t.balance)
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        out.append(t)
    if dropped:
        log.info("Dropped %d exact-duplicate row(s).", dropped)
    return out


def build(ps: ParsedStatement, tolerance: Decimal = Decimal(RECON_TOLERANCE)
          ) -> tuple[ParsedStatement, ReconResult]:
    txns = dedupe(ps.transactions)
    ps.transactions = txns
    warnings: list[str] = []

    have_balances = bool(txns) and all(t.balance is not None for t in txns)

    # Opening = balance BEFORE the first transaction; closing = last balance.
    if txns and txns[0].balance is not None:
        opening = txns[0].balance - txns[0].amount_signed
    else:
        opening = ps.metadata.opening_balance
    if txns and txns[-1].balance is not None:
        closing = txns[-1].balance
    else:
        closing = ps.metadata.closing_balance
    ps.metadata.opening_balance = opening
    ps.metadata.closing_balance = closing

    # Per-row running-balance consistency.
    if have_balances:
        breaks = 0
        for i in range(1, len(txns)):
            expected = txns[i - 1].balance + txns[i].amount_signed
            if abs(txns[i].balance - expected) > tolerance:
                breaks += 1
        if breaks:
            warnings.append(
                f"{breaks} running-balance break(s) detected — possible parse "
                "error or a missing transaction."
            )

    # Reconcile.
    total = sum((t.amount_signed for t in txns), Decimal("0"))
    if opening is not None and closing is not None:
        diff = abs(opening + total - closing)
        reconciled: bool | None = diff <= tolerance
        attempted = True
        if not reconciled:
            warnings.insert(
                0,
                f"Statement did NOT reconcile: opening {opening} + net {total} "
                f"= {opening + total}, but closing is {closing} (off by {diff}).",
            )
        reason = "reconciled" if reconciled else "reconciliation failed"
    else:
        reconciled, attempted, diff = None, False, None
        warnings.append("Opening/closing balance unavailable — could not reconcile.")
        reason = "no balances to reconcile against"

    ps.reconciled = reconciled
    ps.warnings.extend(warnings)
    return ps, ReconResult(reconciled=reconciled, attempted=attempted, reason=reason, diff=diff)
