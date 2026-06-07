"""Reconciliation, opening-before-first-txn, per-row balance breaks, dedupe."""

from datetime import date
from decimal import Decimal

from src import validate
from src.schemas import ParsedStatement, StatementMetadata, Transaction


def txn(d, desc, cr_dr, amount, balance):
    amt = Decimal(str(amount))
    return Transaction(
        txn_date=date.fromisoformat(d),
        description=desc,
        cr_dr=cr_dr,
        amount_signed=amt if cr_dr == "Cr." else -amt,
        amount_abs=amt,
        balance=Decimal(str(balance)),
    )


def _clean():
    # Ascending (oldest-first), like normalize produces.
    txns = [
        txn("2025-04-03", "LPG SUBSIDY", "Cr.", "17.88", "38205.16"),
        txn("2025-04-22", "SMS CHARGE", "Dr.", "5.32", "38199.84"),
    ]
    return ParsedStatement(metadata=StatementMetadata(), transactions=txns)


def test_opening_balance_is_before_first_txn():
    ps, recon = validate.build(_clean())
    # 38205.16 - 17.88 = 38187.28 (NOT the first row's post-txn balance).
    assert ps.metadata.opening_balance == Decimal("38187.28")
    assert ps.metadata.closing_balance == Decimal("38199.84")
    assert recon.attempted is True
    assert ps.reconciled is True


def test_reconcile_fails_and_warns_on_corruption():
    ps = _clean()
    ps.transactions[1].balance = Decimal("99999.00")  # corrupt the running balance
    ps, recon = validate.build(ps)
    assert ps.reconciled is False
    assert any("did NOT reconcile" in w for w in ps.warnings)
    assert any("running-balance break" in w for w in ps.warnings)


def test_reconcile_unverified_without_balances():
    txns = [
        Transaction(txn_date=date(2026, 1, 1), description="X", cr_dr="Cr.",
                    amount_signed=Decimal("100"), amount_abs=Decimal("100")),
    ]
    ps, recon = validate.build(ParsedStatement(metadata=StatementMetadata(), transactions=txns))
    assert ps.reconciled is None
    assert recon.attempted is False


def test_dedupe_removes_exact_duplicates():
    a = txn("2025-04-03", "LPG", "Cr.", "17.88", "100.00")
    dup = txn("2025-04-03", "LPG", "Cr.", "17.88", "100.00")
    b = txn("2025-04-04", "SMS", "Dr.", "5.00", "95.00")
    result = validate.dedupe([a, dup, b])
    assert len(result) == 2
