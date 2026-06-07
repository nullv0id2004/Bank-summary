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

from src.schemas import ParsedStatement, StatementMetadata, Transaction

log = logging.getLogger(__name__)


def normalize(transactions: list[Transaction], metadata: StatementMetadata) -> ParsedStatement:
    txns = list(transactions)

    # Orient oldest-first. If the source is newest-first (first date later than
    # last), reverse it — this preserves the native intra-day posting order.
    if len(txns) >= 2 and txns[0].txn_date > txns[-1].txn_date:
        txns.reverse()
    # Stable sort by date keeps the native within-day order intact.
    txns.sort(key=lambda t: t.txn_date)

    for i, t in enumerate(txns, start=1):
        t.description = (t.description or "").strip()
        t.srl = i  # sequential, oldest-first (display order)

    if txns:
        metadata.period_start = txns[0].txn_date     # derived from data, not preamble
        metadata.period_end = txns[-1].txn_date

    log.info("Normalized %d transaction(s); period %s..%s.",
             len(txns), metadata.period_start, metadata.period_end)
    return ParsedStatement(metadata=metadata, transactions=txns)
