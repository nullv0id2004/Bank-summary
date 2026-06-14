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


# Hard ceiling for the single-page truncation retry. A page denser than this
# can't be recovered by splitting (already one page), so we give it more room.
_MAX_SINGLE_PAGE_OUTPUT_TOKENS = 16000


def _ranges(n_pages: int, size: int):
    """Yield (lo, hi) half-open 0-based page ranges of at most `size` pages."""
    for start in range(0, n_pages, size):
        yield start, min(start + size, n_pages)


def _range_request(system: str, metadata: StatementMetadata, pages: list[str],
                   lo: int, hi: int, max_tokens: int) -> ToolRequest | None:
    text = "\n\n".join(p for p in pages[lo:hi] if p.strip())
    if not text.strip():
        return None
    return ToolRequest(
        custom_id=f"txn-{lo}-{hi}",
        system=system,
        user_text=(
            "Extract every transaction from the following statement text "
            f"(pages {lo + 1}-{hi}). Currency {metadata.currency}; dates are "
            f"day-first (DD/MM/YYYY):\n\n{text}"
        ),
        tool=EXTRACT_TRANSACTIONS_TOOL,
        max_tokens=max_tokens,
    )


def _is_usable(result: dict | None) -> bool:
    """A truncated tool response comes back as an empty/keyless dict; a real
    (even empty) extraction carries the 'transactions' key."""
    return bool(result) and "transactions" in result


def _extract_range(client: LLMClient, system: str, metadata: StatementMetadata,
                   pages: list[str], lo: int, hi: int, model: str,
                   max_tokens: int = MAX_EXTRACTION_OUTPUT_TOKENS) -> list[dict]:
    """Extract one page range, splitting and retrying if the response truncates."""
    req = _range_request(system, metadata, pages, lo, hi, max_tokens)
    if req is None:
        return []
    result = client.run_tool_requests(model, [req])[0]
    if _is_usable(result):
        return result.get("transactions", []) or []

    # Truncated or failed. Split the range and retry each half independently.
    if hi - lo > 1:
        mid = lo + (hi - lo) // 2
        log.warning("Pages %d-%d truncated; splitting into %d-%d and %d-%d.",
                    lo + 1, hi, lo + 1, mid, mid + 1, hi)
        return (_extract_range(client, system, metadata, pages, lo, mid, model, max_tokens)
                + _extract_range(client, system, metadata, pages, mid, hi, model, max_tokens))

    # A single page that still truncates: retry once with a larger budget.
    if max_tokens < _MAX_SINGLE_PAGE_OUTPUT_TOKENS:
        log.warning("Page %d still truncating; retrying at %d output tokens.",
                    lo + 1, _MAX_SINGLE_PAGE_OUTPUT_TOKENS)
        return _extract_range(client, system, metadata, pages, lo, hi, model,
                              _MAX_SINGLE_PAGE_OUTPUT_TOKENS)

    log.error("Page %d could not be fully extracted even at max budget; rows may be lost.", lo + 1)
    return (result or {}).get("transactions", []) or []


def extract(source: "SourceDoc", client: LLMClient, model: str
            ) -> tuple[list[Transaction], StatementMetadata]:
    pages = _read_pages(source)
    metadata = _extract_metadata(client, pages, model, source)

    system = load_prompt("extract_transactions")
    # Initial pass: chunk the document and run it in one go (batched if enabled).
    chunks = [(lo, hi) for lo, hi in _ranges(len(pages), EXTRACTION_PAGE_CHUNK_SIZE)]
    reqs, req_ranges = [], []
    for lo, hi in chunks:
        req = _range_request(system, metadata, pages, lo, hi, MAX_EXTRACTION_OUTPUT_TOKENS)
        if req is not None:
            reqs.append(req)
            req_ranges.append((lo, hi))
    results = client.run_tool_requests(model, reqs)

    raw_rows: list[dict] = []
    for (lo, hi), result in zip(req_ranges, results):
        if _is_usable(result):
            raw_rows.extend(result.get("transactions", []) or [])
        else:
            # Truncated/failed chunk — recover it by splitting that range.
            raw_rows.extend(_extract_range(client, system, metadata, pages, lo, hi, model))

    txns: list[Transaction] = []
    for raw in raw_rows:
        t = _to_transaction(raw)
        if t is not None:
            txns.append(t)
    log.info("PDF adapter extracted %d transaction(s) from %d page(s).", len(txns), len(pages))
    return txns, metadata
