"""Fuzzy job #1 — the LLM assigns specific, accounting-style category labels.

No persisted mapping and no fixed taxonomy (per the v2 design): labels are
inferred fresh each run in the style of a CA's working papers
(e.g. 'UPI Receipts - C.K. Sharma (Family)', 'LPG Subsidy (Govt.)').

The only token optimization is deduping identical descriptions within the run —
which is also free correctness, since identical descriptions get identical labels.
"""

from __future__ import annotations

import logging

from src.llm_client import LLMClient, ToolRequest, load_prompt
from src.schemas import CATEGORIZE_TOOL, Transaction

log = logging.getLogger(__name__)

# Cap descriptions per call so a huge statement splits into a few calls and the
# JSON output stays well within the response token budget.
_BATCH_SIZE = 120


def _context_line(t: Transaction) -> str:
    cheque = " [cheque]" if t.cheque_no else ""
    band = _amount_band(t.amount_abs)
    return f"{t.description}\t({t.cr_dr}, ~{band}{cheque})"


def _amount_band(amount) -> str:
    a = float(amount)
    if a < 1000:
        return "<1k"
    if a < 10000:
        return "1k-10k"
    if a < 100000:
        return "10k-1L"
    return ">1L"


def categorize(transactions: list[Transaction], client: LLMClient, model: str) -> dict[str, str]:
    """Assign t.category for every transaction. Returns the description->label map."""
    # Unique descriptions (with one representative context each).
    reps: dict[str, Transaction] = {}
    for t in transactions:
        reps.setdefault(t.description, t)
    uniques = list(reps)
    if not uniques:
        return {}

    system = load_prompt("categorize")
    mapping: dict[str, str] = {}
    for start in range(0, len(uniques), _BATCH_SIZE):
        batch = uniques[start:start + _BATCH_SIZE]
        listing = "\n".join(_context_line(reps[d]) for d in batch)
        req = ToolRequest(
            custom_id=f"categorize-{start}",
            system=system,
            user_text="Transactions to categorize (description<TAB>context):\n" + listing,
            tool=CATEGORIZE_TOOL,
            max_tokens=8000,
        )
        result = client.run_tool_requests(model, [req])[0] or {}
        assignments = result.get("assignments", {}) or {}
        for d in batch:
            mapping[d] = (assignments.get(d) or "Uncategorized").strip() or "Uncategorized"

    log.info("Categorized %d unique description(s) into %d label(s).",
             len(uniques), len(set(mapping.values())))
    for t in transactions:
        t.category = mapping.get(t.description, "Uncategorized")
    return mapping
