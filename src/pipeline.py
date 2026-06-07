"""End-to-end orchestration for a single statement.

    ingest (route) -> extract (excel | pdf) -> normalize -> validate
    -> categorize -> aggregate -> review

Stages after extraction are identical regardless of input format. The client is
injected so the whole pipeline is testable with a mocked LLM. Rendering and
recalc are the caller's responsibility (main.py).
"""

from __future__ import annotations

import logging
from typing import Callable

import config
from src import (
    aggregate, categorize, excel_extract, ingest, normalize, pdf_extract, review, validate,
)
from src.aggregate import ComputedSummary
from src.llm_client import LLMClient
from src.review import ReviewItem
from src.schemas import ParsedStatement

log = logging.getLogger(__name__)


def process(
    path: str,
    *,
    client: LLMClient,
    password: str | None = None,
    model: str | None = None,          # global override for all jobs
    extract_model: str | None = None,
    categorize_model: str | None = None,
    review_model: str | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> tuple[ParsedStatement, ComputedSummary, list[ReviewItem]]:
    # Precedence: explicit per-job arg > global --model override > config default.
    extract_model = model or extract_model or config.EXTRACT_MODEL
    categorize_model = model or categorize_model or config.CATEGORIZE_MODEL
    review_model = model or review_model or config.REVIEW_MODEL

    # Optional progress hook (used by the web frontend); a no-op for the CLI.
    def stage(name: str) -> None:
        if on_stage is not None:
            on_stage(name)

    stage("ingest")
    source = ingest.load(path, password=password)

    stage("extract")
    if source.kind == "excel":
        txns, metadata = excel_extract.extract(source, client=client, model=extract_model)
    else:
        txns, metadata = pdf_extract.extract(source, client, extract_model)

    stage("normalize")
    ps = normalize.normalize(txns, metadata)
    stage("validate")
    ps, recon = validate.build(ps)

    # Escalate only PDF reconciliation failures (Excel parse errors are deterministic).
    if (source.kind == "pdf" and recon.attempted and ps.reconciled is False
            and extract_model != config.ESCALATION_MODEL):
        log.warning("PDF reconciliation failed (%s); re-extracting with %s.",
                    recon.reason, config.ESCALATION_MODEL)
        stage("re-extract")
        txns2, meta2 = pdf_extract.extract(source, client, config.ESCALATION_MODEL)
        ps2 = normalize.normalize(txns2, meta2)
        ps2, _ = validate.build(ps2)
        ps = ps2
        if ps.reconciled is False:
            ps.warnings.append(
                f"Re-extraction with {config.ESCALATION_MODEL} still did not reconcile; "
                "figures are unverified."
            )

    stage("categorize")
    categorize.categorize(ps.transactions, client, categorize_model)
    stage("aggregate")
    summary = aggregate.aggregate(ps)
    stage("review")
    review_items = review.build(ps, client, review_model)
    stage("done")
    return ps, summary, review_items
