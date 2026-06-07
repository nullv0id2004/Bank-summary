"""Deterministic Excel adapter: header detect, column map, day-first, lakh parse."""

from datetime import date
from decimal import Decimal

import pytest
from openpyxl import Workbook

from src import excel_extract, ingest


def _write(path, rows, start_col=1, sheet="Sheet1"):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r, cells in enumerate(rows, start=1):
        for i, v in enumerate(cells):
            if v is not None:
                ws.cell(r, start_col + i, v)
    wb.save(path)


def _idbi_like(path):
    # Two leading empty columns (start_col=3), preamble, then header + data.
    rows = [
        ["Account Statement for 1234567890123456"],
        [],
        ["Account Id 1234567890123456: TEST USER"],
        [],
        ["Srl", "Txn Date", "Value Date", "Description", "Cheque No",
         "CR/DR", "CCY", "Amount (INR)", "Balance (INR)"],
        [1, "04/03/2026 10:00:00", "04/03/2026", "IOCL LPG SUBSIDY", "",
         "Cr.", "INR", "4,80,000.00", "5,00,000.00"],
        [2, "03/03/2026 09:00:00", "03/03/2026", "SMS CHARGE", "",
         "Dr.", "INR", "100.00", "4,99,900.00"],
    ]
    # Preamble cells in col A; table starting col C to mimic the 2 empty columns.
    wb = Workbook()
    ws = wb.active
    ws.title = "OpTransactionHistoryUX5_XLS"
    ws.cell(1, 1, rows[0][0])
    ws.cell(3, 1, rows[2][0])
    for i, h in enumerate(rows[4]):
        ws.cell(5, 3 + i, h)
    for i, v in enumerate(rows[5]):
        ws.cell(6, 3 + i, v)
    for i, v in enumerate(rows[6]):
        ws.cell(7, 3 + i, v)
    wb.save(path)


def test_single_amount_plus_direction(tmp_path):
    p = tmp_path / "idbi.xlsx"
    _idbi_like(str(p))
    source = ingest.load(str(p))
    assert source.account_holder == "TEST USER"
    txns, meta = excel_extract.extract(source, client=None)

    assert len(txns) == 2
    by_desc = {t.description: t for t in txns}
    lpg = by_desc["IOCL LPG SUBSIDY"]
    # Day-first: 04/03/2026 is 4 March, NOT 3 April.
    assert lpg.txn_date == date(2026, 3, 4)
    # Indian lakh grouping parsed.
    assert lpg.amount_abs == Decimal("480000.00")
    assert lpg.cr_dr == "Cr."
    assert lpg.amount_signed == Decimal("480000.00")

    sms = by_desc["SMS CHARGE"]
    assert sms.cr_dr == "Dr."
    assert sms.amount_signed == Decimal("-100.00")


def test_separate_debit_credit_columns(tmp_path):
    p = tmp_path / "other.xlsx"
    _write(str(p), [
        ["My Bank Ltd  Statement"],
        ["Date", "Description", "Withdrawal", "Deposit", "Balance"],
        ["05/01/2026", "SALARY CREDIT", "", "50000", "60000"],
        ["06/01/2026", "RENT PAYMENT", "20000", "", "40000"],
    ])
    source = ingest.load(str(p))
    txns, _ = excel_extract.extract(source, client=None)

    assert len(txns) == 2
    by_desc = {t.description: t for t in txns}
    assert by_desc["SALARY CREDIT"].cr_dr == "Cr."
    assert by_desc["SALARY CREDIT"].amount_signed == Decimal("50000")
    assert by_desc["RENT PAYMENT"].cr_dr == "Dr."
    assert by_desc["RENT PAYMENT"].amount_signed == Decimal("-20000")
    # Day-first dates.
    assert by_desc["SALARY CREDIT"].txn_date == date(2026, 1, 5)


def test_decimal_and_direction_helpers():
    assert excel_extract._to_decimal("4,80,000.00") == Decimal("480000.00")
    assert excel_extract._to_decimal("₹ 5,385.60") == Decimal("5385.60")
    assert excel_extract._to_decimal("", ) is None
    assert excel_extract._to_decimal("(1,200.00)", signed=True) == Decimal("-1200.00")
    assert excel_extract._direction("Cr.") == "Cr."
    assert excel_extract._direction("DR") == "Dr."


def test_header_detection_skips_preamble(tmp_path):
    p = tmp_path / "h.xlsx"
    _write(str(p), [
        ["Some Bank"],
        ["Search Criteria blah"],
        ["Date", "Description", "Amount", "Cr/Dr", "Balance"],
        ["01/01/2026", "TEST", "100", "Cr.", "1100"],
    ])
    _, rows, _ = excel_extract.load_raw(str(p))
    idx, score = excel_extract.detect_header(rows)
    assert idx == 2          # 0-based: the "Date | Description | ..." row
    assert score >= 3
