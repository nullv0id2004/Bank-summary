"""Render the workbook, reload it, and (if LibreOffice is present) recalc + verify
formula results equal the Python aggregates."""

import shutil
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from src import aggregate, normalize, recalc, render_xlsx, review, validate
from src.schemas import StatementMetadata, Transaction


def _txn(d, desc, cr_dr, amount, balance, category):
    amt = Decimal(str(amount))
    return Transaction(
        txn_date=date.fromisoformat(d),
        description=desc,
        cr_dr=cr_dr,
        amount_signed=amt if cr_dr == "Cr." else -amt,
        amount_abs=amt,
        balance=Decimal(str(balance)),
        category=category,
    )


def _pipeline_state():
    txns = [
        _txn("2026-01-02", "RENT PAYMENT", "Dr.", "40", "1060", "Rent - Landlord"),
        _txn("2026-01-01", "SALARY", "Cr.", "100", "1100", "Salary Income"),
    ]
    meta = StatementMetadata(bank_name="Test Bank", account_holder="JOHN DOE",
                             account_no="123456")
    ps = normalize.normalize(txns, meta)
    ps, _ = validate.build(ps)
    summary = aggregate.aggregate(ps)
    return ps, summary


def test_workbook_structure(tmp_path):
    ps, summary = _pipeline_state()
    path = render_xlsx.write_workbook(ps, summary, [], str(tmp_path))

    wb = load_workbook(path)  # keep formulas
    assert wb.sheetnames == ["Transactions", "Category Summary", "Review with Client"]
    tx = wb["Transactions"]
    assert tx["A5"].value == "Srl"
    assert tx["I5"].value == "Category"
    b6 = tx["B6"].value                              # ascending; real date cell
    assert (b6.year, b6.month, b6.day) == (2026, 1, 1)
    assert tx["B6"].number_format == "DD/MM/YYYY"
    assert tx["F6"].value == "Cr."
    assert tx["G6"].value == 100.0
    # Category Summary uses live formulas.
    cs = wb["Category Summary"]
    formulas = [c.value for row in cs.iter_rows() for c in row
                if isinstance(c.value, str) and c.value.startswith("=")]
    assert any("SUMIFS" in f for f in formulas)
    assert any("COUNTIFS" in f for f in formulas)


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")),
                    reason="LibreOffice not installed")
def test_recalc_zero_errors_and_matches_aggregates(tmp_path):
    ps, summary = _pipeline_state()
    path = render_xlsx.write_workbook(ps, summary, [], str(tmp_path))

    result = recalc.recalc(path)
    assert result["status"] == "success", result
    assert result["total_errors"] == 0

    wb = load_workbook(path, data_only=True)
    tx = wb["Transactions"]
    # Find the "Total Credits:" label and read the adjacent computed value.
    total_credits = None
    for row in tx.iter_rows():
        for c in row:
            if c.value == "Total Credits:":
                total_credits = tx.cell(c.row, c.column + 1).value
    assert total_credits == float(summary.total_credits) == 100.0
