"""LLM extraction for digital PDFs (only path that needs the model to extract).

Produces the SAME canonical schema as the Excel adapter: Cr./Dr. direction +
positive magnitude, day-first dates. Metadata once, transactions chunked by page
group (the bottleneck is output tokens — a long statement's JSON can exceed the
model's max output).
"""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

import pdfplumber

from config import (
    CURRENCY, EXTRACTION_PAGE_CHUNK_SIZE, MAX_EXTRACTION_OUTPUT_TOKENS, METADATA_PAGES,
)
from src.llm_client import LLMClient, ToolRequest, load_prompt
from src.schemas import (
    EXTRACT_METADATA_TOOL, EXTRACT_TRANSACTIONS_TOOL, StatementMetadata, Transaction,
)

if TYPE_CHECKING:
    from src.ingest import SourceDoc

log = logging.getLogger(__name__)

_DATE_FALLBACKS = ("%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y", "%d %b %Y", "%d %B %Y")


def _parse_date(value):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        pass
    for fmt in _DATE_FALLBACKS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    log.warning("Unparseable date from model: %r", value)
    return None


def _parse_decimal(value):
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _read_pages(source: "SourceDoc") -> list[str]:
    pages = []
    with pdfplumber.open(source.path, password=source.password) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
    return _strip_repeated(pages)


def _strip_repeated(pages: list[str]) -> list[str]:
    """Drop lines that recur on most pages (running headers/footers)."""
    if len(pages) < 3:
        return pages
    counts: dict[str, int] = {}
    for page in pages:
        for line in set(l.strip() for l in page.splitlines() if len(l.strip()) >= 4):
            counts[line] = counts.get(line, 0) + 1
    threshold = math.ceil(0.6 * len(pages))
    repeated = {l for l, c in counts.items() if c >= threshold}
    return ["\n".join(l for l in p.splitlines() if l.strip() not in repeated) for p in pages]


def _to_transaction(raw: dict) -> Transaction | None:
    dt = _parse_date(raw.get("txn_date"))
    amount = _parse_decimal(raw.get("amount"))
    cr_dr = (raw.get("cr_dr") or "").strip()
    if dt is None or amount is None or cr_dr not in ("Cr.", "Dr."):
        log.warning("Dropping PDF row with bad fields: %r", raw)
        return None
    magnitude = abs(amount)
    vd = _parse_date(raw.get("value_date"))
    return Transaction(
        srl=raw.get("srl"),
        txn_datetime=dt,
        txn_date=dt.date(),
        value_date=vd.date() if vd else None,
        description=str(raw.get("description", "")).strip() or "(no description)",
        cheque_no=(str(raw["cheque_no"]).strip() if raw.get("cheque_no") else None),
        cr_dr=cr_dr,
        amount_signed=magnitude if cr_dr == "Cr." else -magnitude,
        amount_abs=magnitude,
        balance=_parse_decimal(raw.get("balance")),
    )


def _extract_metadata(client: LLMClient, pages: list[str], model: str,
                      source: "SourceDoc") -> StatementMetadata:
    text = "\n\n".join(pages[:METADATA_PAGES]).strip()
    req = ToolRequest(
        custom_id="metadata",
        system=load_prompt("extract_metadata"),
        user_text=f"Statement text (first pages):\n\n{text}",
        tool=EXTRACT_METADATA_TOOL,
        max_tokens=1024,
    )
    raw = client.run_tool_requests(model, [req])[0] or {}
    return StatementMetadata(
        bank_name=raw.get("bank_name") or source.bank_name,
        account_holder=raw.get("account_holder") or source.account_holder,
        account_no=raw.get("account_no") or source.account_no,
        currency=(raw.get("currency") or CURRENCY).upper()[:3],
    )


def _chunk(pages: list[str], size: int):
    for start in range(0, len(pages), size):
        group = pages[start:start + size]
        text = "\n\n".join(p for p in group if p.strip())
        if text.strip():
            yield start + 1, start + len(group), text


def extract(source: "SourceDoc", client: LLMClient, model: str
            ) -> tuple[list[Transaction], StatementMetadata]:
    pages = _read_pages(source)
    metadata = _extract_metadata(client, pages, model, source)

    system = load_prompt("extract_transactions")
    reqs = [
        ToolRequest(
            custom_id=f"txn-{i}",
            system=system,
            user_text=(
                "Extract every transaction from the following statement text "
                f"(pages {lo}-{hi}). Currency {metadata.currency}; dates are "
                f"day-first (DD/MM/YYYY):\n\n{text}"
            ),
            tool=EXTRACT_TRANSACTIONS_TOOL,
            max_tokens=MAX_EXTRACTION_OUTPUT_TOKENS,
        )
        for i, (lo, hi, text) in enumerate(_chunk(pages, EXTRACTION_PAGE_CHUNK_SIZE))
    ]
    results = client.run_tool_requests(model, reqs)

    txns: list[Transaction] = []
    for result in results:
        if not result:
            continue
        for raw in result.get("transactions", []):
            t = _to_transaction(raw)
            if t is not None:
                txns.append(t)
    log.info("PDF adapter extracted %d transaction(s) from %d page(s).", len(txns), len(pages))
    return txns, metadata
