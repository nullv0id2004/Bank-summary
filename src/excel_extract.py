"""Deterministic, format-agnostic Excel adapter — the main path for this tool.

Turns any bank's Excel export into canonical transactions with **no LLM** in the
common case: detect the header row by scoring against known tokens, map columns
to canonical roles, parse day-first dates and Indian lakh-grouped amounts. Only
unrecognized layouts fall back to one cheap LLM `map_columns` call.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

import pandas as pd

import config
from config import (
    CURRENCY, HEADER_MIN_SCORE, HEADER_SCAN_ROWS, HEADER_TOKENS,
)
from src.schemas import StatementMetadata, Transaction

if TYPE_CHECKING:  # avoid a runtime import cycle with ingest
    from src.ingest import SourceDoc

log = logging.getLogger(__name__)

_HEADER_TOKEN_SET = set(HEADER_TOKENS)


# --------------------------------------------------------------------------- #
# Raw loading
# --------------------------------------------------------------------------- #
def _df_to_rows(df: pd.DataFrame) -> list[list[str]]:
    rows: list[list[str]] = []
    for rec in df.itertuples(index=False, name=None):
        row = ["" if (pd.isna(v) if not isinstance(v, (list, dict)) else False) else str(v).strip()
               for v in rec]
        rows.append(row)
    # Trim trailing all-empty rows.
    while rows and not any(c for c in rows[-1]):
        rows.pop()
    return rows


def _soffice_to_xlsx(path: str) -> str:
    """Convert a legacy .xls to .xlsx via LibreOffice; return the new path."""
    outdir = tempfile.mkdtemp(prefix="xls2xlsx_")
    subprocess.run(
        ["soffice", "--headless", "--convert-to", "xlsx", "--outdir", outdir, path],
        check=True, capture_output=True, timeout=120,
    )
    base = os.path.splitext(os.path.basename(path))[0] + ".xlsx"
    out = os.path.join(outdir, base)
    if not os.path.exists(out):
        raise RuntimeError("LibreOffice conversion produced no output.")
    return out


def _read_all_sheets(path: str) -> dict[str, pd.DataFrame]:
    engine = "xlrd" if path.lower().endswith(".xls") else "openpyxl"
    try:
        return pd.read_excel(path, sheet_name=None, header=None, dtype=str, engine=engine)
    except Exception as exc:
        if engine == "xlrd":
            log.warning("xlrd failed (%s); falling back to LibreOffice conversion.", exc)
            converted = _soffice_to_xlsx(path)
            return pd.read_excel(converted, sheet_name=None, header=None,
                                 dtype=str, engine="openpyxl")
        raise


def load_raw(path: str) -> tuple[str, list[list[str]], int]:
    """Return (best_sheet_name, rows, sheet_count). The 'best' sheet is the one
    whose rows look most like a transaction table."""
    sheets = _read_all_sheets(path)
    best = (None, [], -1)
    for name, df in sheets.items():
        rows = _df_to_rows(df)
        _, score = detect_header(rows)
        if score > best[2]:
            best = (name, rows, score)
    return best[0], best[1], len(sheets)


# --------------------------------------------------------------------------- #
# Header detection + column mapping
# --------------------------------------------------------------------------- #
def _norm(s: object) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def _row_header_score(row: list[str]) -> int:
    score = 0
    for cell in row:
        h = _norm(cell)
        if not h:
            continue
        if h in _HEADER_TOKEN_SET:
            score += 1
        elif any(tok in h for tok in HEADER_TOKENS):
            score += 1
    return score


def detect_header(rows: list[list[str]]) -> tuple[int, int]:
    """Return (header_row_index, score). index -1 if nothing scored."""
    best_idx, best_score = -1, -1
    for i in range(min(len(rows), HEADER_SCAN_ROWS)):
        s = _row_header_score(rows[i])
        if s > best_score:
            best_idx, best_score = i, s
    return best_idx, best_score


def _classify(h: str) -> str | None:
    if "value date" in h or "value dt" in h:
        return "value_date"
    if "txn date" in h or "transaction date" in h or "tran date" in h:
        return "txn_date"
    if h in ("date", "dt") or (h.endswith(" date") and "value" not in h):
        return "txn_date"
    if "particular" in h or "narration" in h or "description" in h or h == "details":
        return "description"
    if "cheque" in h or h == "chq" or "chq no" in h:
        return "cheque_no"
    if "cr/dr" in h or "dr/cr" in h or h == "type" or "indicator" in h:
        return "cr_dr"
    if "withdraw" in h or (("debit" in h) and "credit" not in h):
        return "debit"
    if "deposit" in h or (("credit" in h) and "debit" not in h):
        return "credit"
    if "amount" in h:
        return "amount"
    if "balance" in h:
        return "balance"
    if h in ("srl", "sr no", "sr. no", "s.no", "sno", "#", "sl no"):
        return "srl"
    if "remark" in h or h == "notes" or h == "note":
        return "remarks"
    return None


def map_columns(header_row: list[str]) -> dict[str, int]:
    roles: dict[str, int] = {}
    for idx, cell in enumerate(header_row):
        h = _norm(cell)
        if not h:
            continue
        role = _classify(h)
        if role and role not in roles:   # first occurrence wins
            roles[role] = idx
    return roles


def _has_amount_mapping(roles: dict[str, int]) -> bool:
    return "amount" in roles or ("debit" in roles and "credit" in roles)


# --------------------------------------------------------------------------- #
# Cell parsing
# --------------------------------------------------------------------------- #
def _cell(row: list[str], roles: dict[str, int], role: str) -> str:
    idx = roles.get(role)
    if idx is None or idx >= len(row):
        return ""
    return row[idx]


def _to_decimal(value: str, *, signed: bool = False) -> Decimal | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "-"):
        return None
    neg = signed and (s.lstrip().startswith("-") or (s.startswith("(") and s.endswith(")")))
    s = re.sub(r"(?i)\binr\b|₹|rs\.?", "", s)
    s = s.replace(",", "")
    s = re.sub(r"[^0-9.]", "", s)
    if s in ("", "."):
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return -abs(d) if neg else d


def _to_datetime(value: str):
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() == "nan":
        return None
    ts = pd.to_datetime(s, dayfirst=(config.DATE_ORDER == "dayfirst"), errors="coerce")
    if pd.isna(ts):
        return None
    return ts.to_pydatetime()


def _direction(value: str) -> str | None:
    s = str(value or "").strip().upper()
    if not s:
        return None
    if s[0] == "C" or "CR" in s:
        return "Cr."
    if s[0] == "D" or "DR" in s:
        return "Dr."
    return None


def _parse_rows(rows: list[list[str]], header_idx: int, roles: dict[str, int]):
    """Return (transactions, candidate_count, parsed_count)."""
    txns: list[Transaction] = []
    candidates = 0
    for row in rows[header_idx + 1:]:
        if not any(c for c in row):
            continue
        candidates += 1
        dt = _to_datetime(_cell(row, roles, "txn_date"))
        if dt is None:
            continue

        cr_dr = None
        magnitude = None
        if "amount" in roles:
            mag = _to_decimal(_cell(row, roles, "amount"))
            cr_dr = _direction(_cell(row, roles, "cr_dr"))
            if cr_dr is None and "cr_dr" not in roles:
                # signed single amount column (no direction column at all)
                signed = _to_decimal(_cell(row, roles, "amount"), signed=True)
                if signed is None:
                    continue
                cr_dr = "Cr." if signed >= 0 else "Dr."
                magnitude = abs(signed)
            else:
                magnitude = mag
        elif "debit" in roles or "credit" in roles:
            cr = _to_decimal(_cell(row, roles, "credit"))
            dr = _to_decimal(_cell(row, roles, "debit"))
            if cr and cr != 0:
                cr_dr, magnitude = "Cr.", abs(cr)
            elif dr and dr != 0:
                cr_dr, magnitude = "Dr.", abs(dr)

        if magnitude is None or cr_dr is None:
            continue

        amount_signed = magnitude if cr_dr == "Cr." else -magnitude
        srl_raw = _cell(row, roles, "srl")
        srl = None
        if srl_raw:
            try:
                srl = int(float(srl_raw))
            except ValueError:
                srl = None
        vd = _to_datetime(_cell(row, roles, "value_date"))

        txns.append(Transaction(
            srl=srl,
            txn_datetime=dt,
            txn_date=dt.date(),
            value_date=vd.date() if vd else None,
            description=_cell(row, roles, "description").strip() or "(no description)",
            cheque_no=(_cell(row, roles, "cheque_no").strip() or None),
            cr_dr=cr_dr,
            amount_signed=amount_signed,
            amount_abs=magnitude,
            balance=_to_decimal(_cell(row, roles, "balance"), signed=True),
            remarks=(_cell(row, roles, "remarks").strip() or None),
        ))
    return txns, candidates, len(txns)


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def extract(source: "SourceDoc", client=None, model: str | None = None
            ) -> tuple[list[Transaction], StatementMetadata]:
    """Extract canonical transactions + partial metadata from an Excel statement.

    Falls back to one LLM `map_columns` call only when the header isn't found, a
    required role is unmapped, or too many rows fail to parse.
    """
    _, rows, _ = load_raw(source.path)
    header_idx, score = detect_header(rows)
    roles = map_columns(rows[header_idx]) if header_idx >= 0 else {}

    need_fallback = (
        header_idx < 0 or score < HEADER_MIN_SCORE
        or "txn_date" not in roles or not _has_amount_mapping(roles)
    )

    txns, candidates, parsed = ([], 0, 0)
    if not need_fallback:
        txns, candidates, parsed = _parse_rows(rows, header_idx, roles)
        if candidates and parsed / candidates < 0.5:
            need_fallback = True

    if need_fallback:
        if client is None:
            raise ValueError(
                "Could not confidently detect the Excel layout and no LLM client "
                "was available for the fallback mapping."
            )
        from src import llm_layout  # local import to avoid cycle
        mapped = llm_layout.map_columns(client, model, rows)
        if mapped is None:
            raise ValueError("LLM layout mapping failed; cannot parse this spreadsheet.")
        h_idx, roles = mapped
        log.info("Using LLM column mapping: header_row=%d roles=%s", h_idx, sorted(roles))
        txns, candidates, parsed = _parse_rows(rows, h_idx, roles)

    if not txns:
        raise ValueError("No transactions could be parsed from the spreadsheet.")
    log.info("Excel adapter parsed %d/%d candidate rows (header score %d).",
             parsed, candidates, score)

    metadata = StatementMetadata(
        bank_name=source.bank_name,
        account_holder=source.account_holder,
        account_no=source.account_no,
        currency=CURRENCY,
    )
    return txns, metadata
