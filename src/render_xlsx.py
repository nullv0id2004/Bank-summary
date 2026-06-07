"""Render the 3-sheet output workbook (openpyxl), matching the reference format.

Everything derived (totals, the whole Category Summary) is written as **live
Excel formulas** (SUMIF/SUMIFS/COUNTIFS), not hardcoded values — the data lives
only on the Transactions sheet. `recalc.py` evaluates them afterward.

Opening/closing balances are written as computed values (from validate), not as
=Transactions!H… formulas, to avoid the sample's off-by-one opening-balance bug.
"""

from __future__ import annotations

import logging
import os
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from config import (
    DATE_FORMAT, FONT, HEADER_FILL, HEADER_FONT_COLOR, MONEY_FORMAT,
    PERCENT_FORMAT, TITLE_SIZE,
)
from src.aggregate import ComputedSummary
from src.review import ReviewItem
from src.schemas import ParsedStatement

log = logging.getLogger(__name__)

TX_SHEET = "Transactions"

_title_font = Font(name=FONT, bold=True, size=TITLE_SIZE)
_section_font = Font(name=FONT, bold=True, size=12)
_header_font = Font(name=FONT, bold=True, color=HEADER_FONT_COLOR)
_bold = Font(name=FONT, bold=True)
_base = Font(name=FONT)
_warn_font = Font(name=FONT, bold=True, color="C00000")
_header_fill = PatternFill("solid", fgColor=HEADER_FILL)
_right = Alignment(horizontal="right")
_wrap = Alignment(wrap_text=True, vertical="top")


def _to_float(d):
    return float(d) if d is not None else None


def _set(ws, coord, value, *, font=_base, fmt=None, fill=None, align=None):
    c = ws[coord]
    c.value = value
    c.font = font
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    if align:
        c.alignment = align
    return c


def _header_row(ws, row, headers, widths=None):
    for i, text in enumerate(headers, start=1):
        c = ws.cell(row, i, text)
        c.font = _header_font
        c.fill = _header_fill
    if widths:
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w


def _fy_label(period_start) -> str:
    if period_start is None:
        return "Statement Period"
    y = period_start.year
    start = y if period_start.month >= 4 else y - 1
    return f"FY {start}-{(start + 1) % 100:02d}"


# --------------------------------------------------------------------------- #
# Sheets
# --------------------------------------------------------------------------- #
def _build_transactions(wb, ps: ParsedStatement) -> int:
    ws = wb.active
    ws.title = TX_SHEET
    m = ps.metadata
    bank = m.bank_name or "Bank"

    _set(ws, "A1", f"{bank} — Account Statement Analysis", font=_title_font)
    _set(ws, "A2", "Account Holder:", font=_bold)
    _set(ws, "B2", m.account_holder or "")
    _set(ws, "D2", "Account No:", font=_bold)
    _set(ws, "E2", m.account_no or "")
    _set(ws, "A3", "Period:", font=_bold)
    period = (f"{m.period_start.strftime('%d/%m/%Y')} to {m.period_end.strftime('%d/%m/%Y')}"
              if m.period_start and m.period_end else "")
    _set(ws, "B3", period)
    _set(ws, "D3", "Total Transactions:", font=_bold)
    _set(ws, "E3", len(ps.transactions))

    headers = ["Srl", "Txn Date", "Value Date", "Description", "Cheque No",
               "Cr/Dr", "Amount (₹)", "Balance (₹)", "Category", "Remarks"]
    widths = [6.7, 16, 16, 57, 13, 8.6, 19, 19, 42, 19]
    _header_row(ws, 5, headers, widths)

    first = 6
    for i, t in enumerate(ps.transactions):
        r = first + i
        _set(ws, f"A{r}", t.srl)
        _set(ws, f"B{r}", t.txn_date, fmt=DATE_FORMAT)
        _set(ws, f"C{r}", t.value_date, fmt=DATE_FORMAT)
        _set(ws, f"D{r}", t.description)
        _set(ws, f"E{r}", t.cheque_no or "")
        _set(ws, f"F{r}", t.cr_dr)
        _set(ws, f"G{r}", _to_float(t.amount_abs), fmt=MONEY_FORMAT)
        _set(ws, f"H{r}", _to_float(t.balance), fmt=MONEY_FORMAT)
        _set(ws, f"I{r}", t.category or "")
        _set(ws, f"J{r}", t.remarks or "")
    last = first + len(ps.transactions) - 1

    tr = last + 2
    _set(ws, f"F{tr}", "Total Credits:", font=_bold, align=_right)
    _set(ws, f"G{tr}", f'=SUMIF(F{first}:F{last},"Cr.",G{first}:G{last})', fmt=MONEY_FORMAT)
    _set(ws, f"F{tr+1}", "Total Debits:", font=_bold, align=_right)
    _set(ws, f"G{tr+1}", f'=SUMIF(F{first}:F{last},"Dr.",G{first}:G{last})', fmt=MONEY_FORMAT)
    _set(ws, f"F{tr+2}", "Net Movement:", font=_bold, align=_right)
    _set(ws, f"G{tr+2}", f"=G{tr}-G{tr+1}", fmt=MONEY_FORMAT)

    ws.freeze_panes = "A6"
    return last


def _build_category_summary(wb, ps: ParsedStatement, summary: ComputedSummary, tx_last: int):
    ws = wb.create_sheet("Category Summary")
    m = ps.metadata
    first, last = 6, tx_last
    icol, fcol, gcol = "I", "F", "G"

    _set(ws, "A1", f"Category-wise Summary — {_fy_label(m.period_start)}", font=_title_font)
    _set(ws, "A2", f"{m.account_holder or ''} — A/c {m.account_no or ''} "
                   f"({m.bank_name or 'Bank'})", font=_bold)

    r = 3
    if ps.reconciled is False or ps.warnings:
        r += 1
        note = ("⚠ " + (ps.warnings[0] if ps.warnings else "Statement did not reconcile."))
        _set(ws, f"A{r}", note, font=_warn_font)

    def section(title, rows, direction, pct_header):
        nonlocal r
        r += 2
        _set(ws, f"A{r}", title, font=_section_font)
        r += 1
        for j, text in enumerate(["Category", "No. of Txns", "Total Amount (₹)", pct_header]):
            c = ws.cell(r, j + 1, text)
            c.font = _header_font
            c.fill = _header_fill
        data_start = r + 1
        for row in rows:
            r += 1
            cat = row["category"]
            _set(ws, f"A{r}", cat)
            _set(ws, f"B{r}",
                 f'=COUNTIFS({TX_SHEET}!${icol}${first}:${icol}${last},A{r},'
                 f'{TX_SHEET}!${fcol}${first}:${fcol}${last},"{direction}")')
            _set(ws, f"C{r}",
                 f'=SUMIFS({TX_SHEET}!${gcol}${first}:${gcol}${last},'
                 f'{TX_SHEET}!${icol}${first}:${icol}${last},A{r},'
                 f'{TX_SHEET}!${fcol}${first}:${fcol}${last},"{direction}")',
                 fmt=MONEY_FORMAT)
        data_end = r
        r += 2
        total_row = r
        _set(ws, f"A{r}", f"TOTAL {'CREDITS' if direction == 'Cr.' else 'DEBITS'}", font=_bold)
        _set(ws, f"B{r}", f"=SUM(B{data_start}:B{data_end})" if rows else 0, font=_bold)
        _set(ws, f"C{r}", f"=SUM(C{data_start}:C{data_end})" if rows else 0,
             font=_bold, fmt=MONEY_FORMAT)
        # Fill % column now that we know the total row.
        for rr in range(data_start, data_end + 1):
            _set(ws, f"D{rr}", f"=IF(C${total_row}=0,0,C{rr}/C${total_row})", fmt=PERCENT_FORMAT)
        _set(ws, f"D{r}", f"=IF(C{total_row}=0,0,C{total_row}/C{total_row})",
             font=_bold, fmt=PERCENT_FORMAT)
        return total_row

    tc_row = section("INCOME / RECEIPTS (CREDITS)", summary.credit_categories, "Cr.",
                     "% of Total Credits")
    td_row = section("EXPENSES / PAYMENTS (DEBITS)", summary.debit_categories, "Dr.",
                     "% of Total Debits")

    r += 2
    _set(ws, f"A{r}", "NET SUMMARY", font=_section_font)
    r += 1
    _set(ws, f"A{r}", "Total Credits (Inflows)")
    _set(ws, f"B{r}", f"=B{tc_row}")
    _set(ws, f"C{r}", f"=C{tc_row}", fmt=MONEY_FORMAT)
    ns_credit = r
    r += 1
    _set(ws, f"A{r}", "Total Debits (Outflows)")
    _set(ws, f"B{r}", f"=B{td_row}")
    _set(ws, f"C{r}", f"=C{td_row}", fmt=MONEY_FORMAT)
    ns_debit = r
    r += 1
    _set(ws, f"A{r}", "Net Movement", font=_bold)
    _set(ws, f"C{r}", f"=C{ns_credit}-C{ns_debit}", font=_bold, fmt=MONEY_FORMAT)

    r += 2
    os_date = m.period_start.strftime("%d/%m/%Y") if m.period_start else ""
    cs_date = m.period_end.strftime("%d/%m/%Y") if m.period_end else ""
    _set(ws, f"A{r}", f"Opening Balance ({os_date})", font=_bold)
    _set(ws, f"C{r}", _to_float(m.opening_balance), font=_bold, fmt=MONEY_FORMAT)
    r += 1
    _set(ws, f"A{r}", f"Closing Balance ({cs_date})", font=_bold)
    _set(ws, f"C{r}", _to_float(m.closing_balance), font=_bold, fmt=MONEY_FORMAT)

    for col, w in {"A": 42, "B": 14, "C": 20, "D": 18}.items():
        ws.column_dimensions[col].width = w


def _build_review(wb, ps: ParsedStatement, items: list[ReviewItem]):
    ws = wb.create_sheet("Review with Client")
    holder = ps.metadata.account_holder or ""
    _set(ws, "A1", f"Items for Client Discussion — {holder}", font=_title_font)
    _set(ws, "A2", "These transactions require clarification from the client for "
                   "proper accounting treatment.")

    headers = ["#", "Date", "Description", "Cr/Dr", "Amount (₹)", "Current Category",
               "Question / Clarification Needed", "Client Response"]
    widths = [5.7, 15, 57, 7.6, 19, 38, 61, 38]
    _header_row(ws, 4, headers, widths)

    for i, item in enumerate(items, start=1):
        r = 4 + i
        _set(ws, f"A{r}", i)
        _set(ws, f"B{r}", item.txn_date, fmt=DATE_FORMAT)
        _set(ws, f"C{r}", item.description)
        _set(ws, f"D{r}", item.cr_dr)
        _set(ws, f"E{r}", _to_float(item.amount_abs), fmt=MONEY_FORMAT)
        _set(ws, f"F{r}", item.category or "")
        _set(ws, f"G{r}", item.question, align=_wrap)
        _set(ws, f"H{r}", "")  # Client Response left blank
    ws.freeze_panes = "A5"


# --------------------------------------------------------------------------- #
def _basename(ps: ParsedStatement) -> str:
    m = ps.metadata
    holder = (m.account_holder or "statement").strip()
    period = f"{m.period_start}_{m.period_end}"
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{holder}_{period}_summary").strip("_")
    return base or "statement_summary"


def write_workbook(ps: ParsedStatement, summary: ComputedSummary,
                   review_items: list[ReviewItem], out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    wb = Workbook()
    # Force a full recalculation when the workbook is opened (Excel & LibreOffice).
    try:
        wb.calculation.fullCalcOnLoad = True
    except AttributeError:  # older openpyxl
        pass
    tx_last = _build_transactions(wb, ps)
    _build_category_summary(wb, ps, summary, tx_last)
    _build_review(wb, ps, review_items)

    path = os.path.join(out_dir, f"{_basename(ps)}.xlsx")
    wb.save(path)
    log.info("Wrote %s", path)
    return path
