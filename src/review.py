"""Fuzzy job #2 — flag high-value / ambiguous transactions and write a CA-style
clarification question for each.

Selection is rule-based (deterministic, testable); only the question text is
LLM-written. Gateways / cash / cheque / tax patterns always flag; IMPS/NEFT flag
only when high-value or when a small charge shares a reference number with an
already-flagged transfer (the sample flags the ₹11.80 / ₹17.70 IMPS charges this
way).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from decimal import Decimal

import config
from config import AMBIGUITY_PATTERNS
from src.llm_client import LLMClient, ToolRequest, load_prompt
from src.schemas import REVIEW_QUESTIONS_TOOL, ParsedStatement, Transaction

log = logging.getLogger(__name__)

_RAILS = {"IMPS", "NEFT"}
_ALWAYS = [p for p in AMBIGUITY_PATTERNS if p not in _RAILS]
_REF_RE = re.compile(r"\d{5,}")


@dataclass
class ReviewItem:
    srl: int
    txn_date: object
    description: str
    cr_dr: str
    amount_abs: Decimal
    category: str | None
    question: str = ""


def _refs(description: str) -> set[str]:
    return set(_REF_RE.findall(description or ""))


def select(ps: ParsedStatement, threshold: Decimal | None = None
           ) -> list[Transaction]:
    # Read the threshold at call time so a runtime override (CLI --review-threshold
    # or the web frontend) is honoured rather than frozen at import.
    if threshold is None:
        threshold = Decimal(config.REVIEW_VALUE_THRESHOLD)
    flagged: dict[int, Transaction] = {}
    flagged_refs: set[str] = set()

    for t in ps.transactions:
        desc = (t.description or "").upper()
        reason = None
        if t.amount_abs >= threshold:
            reason = "high-value"
        elif any(p in desc for p in _ALWAYS):
            reason = "pattern"
        elif any(r in desc for r in _RAILS) and t.amount_abs >= threshold:
            reason = "rail-high-value"
        if reason:
            flagged[t.srl] = t
            if any(r in desc for r in _RAILS):
                flagged_refs |= _refs(t.description)

    # Refinement: small charges sharing a ref number with a flagged transfer.
    for t in ps.transactions:
        if t.srl in flagged:
            continue
        desc = (t.description or "").upper()
        if any(r in desc for r in _RAILS) and (_refs(t.description) & flagged_refs):
            flagged[t.srl] = t

    items = sorted(flagged.values(), key=lambda t: t.amount_abs, reverse=True)
    log.info("Flagged %d transaction(s) for client review.", len(items))
    return items


def build(ps: ParsedStatement, client: LLMClient, model: str) -> list[ReviewItem]:
    flagged = select(ps)
    if not flagged:
        return []

    listing = "\n".join(
        f"{t.srl}\t{t.cr_dr}\t{t.amount_abs}\t{t.category or ''}\t{t.description}"
        for t in flagged
    )
    req = ToolRequest(
        custom_id="review",
        system=load_prompt("review_questions"),
        user_text=(
            "Flagged transactions (srl<TAB>cr_dr<TAB>amount<TAB>category<TAB>"
            f"description). Write one question each:\n{listing}"
        ),
        tool=REVIEW_QUESTIONS_TOOL,
        max_tokens=3000,
    )
    result = client.run_tool_requests(model, [req])[0] or {}
    questions = {item["srl"]: item["question"]
                 for item in (result.get("items") or []) if "srl" in item}

    return [
        ReviewItem(
            srl=t.srl,
            txn_date=t.txn_date,
            description=t.description,
            cr_dr=t.cr_dr,
            amount_abs=t.amount_abs,
            category=t.category,
            question=questions.get(t.srl, "Clarification needed."),
        )
        for t in flagged
    ]
