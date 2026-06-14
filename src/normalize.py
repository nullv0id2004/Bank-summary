"""Merge extractor output into a ParsedStatement, oldest-first.

The running balance is consistent in the bank's *native posting order*, but
intra-day timestamps often don't reflect that order — so sorting by timestamp
scrambles same-day rows and breaks the balance chain. Instead we orient the
sequence oldest-first (reversing a newest-first export) and STABLE-sort by date
(day granularity only), which preserves the native intra-day order and makes the
running balance reconcile cleanly.

The period is derived from the actual transactions (never the unreliable
preamble date-range line), and Srl is renumbered for display.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from config import RECON_TOLERANCE
from src.schemas import ParsedStatement, StatementMetadata, Transaction

log = logging.getLogger(__name__)


def _correct_directions(txns: list[Transaction],
                        tolerance: Decimal = Decimal(RECON_TOLERANCE)) -> int:
    """Derive Cr./Dr. from the running balance, the ground truth.

    The raw text often hides which column (Withdrawal vs Deposit) an amount sits
    in, so the model's direction guess can be wrong. When consecutive rows both
    carry a balance, the change between them tells us the direction unambiguously:
    balance rose by the amount -> Cr., fell by the amount -> Dr. We only override
    when the arithmetic matches within tolerance; otherwise (a balance break or a
    missing row) we leave the model's guess alone. Requires oldest-first order.
    """
    corrected = 0
    for i in range(1, len(txns)):
        prev, cur = txns[i - 1], txns[i]
        if prev.balance is None or cur.balance is None:
            continue
        delta = cur.balance - prev.balance
        amt = cur.amount_abs
        if abs(delta - amt) <= tolerance:
            direction, signed = "Cr.", amt
        elif abs(delta + amt) <= tolerance:
            direction, signed = "Dr.", -amt
        else:
            continue  # balance doesn't confirm either way — trust the model
        if cur.cr_dr != direction:
            cur.cr_dr = direction
            cur.amount_signed = signed
            corrected += 1
    if corrected:
        log.info("Corrected %d transaction direction(s) from the balance sequence.", corrected)
    return corrected


def normalize(transactions: list[Transaction], metadata: StatementMetadata) -> ParsedStatement:
    txns = list(transactions)

    # Orient oldest-first. If the source is newest-first (first date later than
    # last), reverse it — this preserves the native intra-day posting order.
    if len(txns) >= 2 and txns[0].txn_date > txns[-1].txn_date:
        txns.reverse()
    # Stable sort by date keeps the native within-day order intact.
    txns.sort(key=lambda t: t.txn_date)

    # With the rows in posting order, the running balance is the ground truth for
    # direction — fix any Cr./Dr. the model mislabeled from the flattened text.
    _correct_directions(txns)

    for i, t in enumerate(txns, start=1):
        t.description = (t.description or "").strip()
        t.srl = i  # sequential, oldest-first (display order)

    if txns:
        metadata.period_start = txns[0].txn_date     # derived from data, not preamble
        metadata.period_end = txns[-1].txn_date

    log.info("Normalized %d transaction(s); period %s..%s.",
             len(txns), metadata.period_start, metadata.period_end)
    return ParsedStatement(metadata=metadata, transactions=txns)
