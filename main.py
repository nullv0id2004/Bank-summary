"""CLI entry point.

    python main.py summarize STATEMENT.{xls,xlsx,pdf} [options]
    python main.py summarize-dir FOLDER/ --batch
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Optional

import typer
from dotenv import load_dotenv
from rich.console import Console

import config
from src import ingest, pipeline, recalc, render_xlsx
from src.llm_client import LLMClient

app = typer.Typer(
    add_completion=False,
    help="Summarize an Indian bank statement (Excel/PDF) into a 3-sheet Excel workbook.",
)
console = Console()
log = logging.getLogger("bank_summarizer")


def _configure_logging(verbose: bool) -> None:
    # INFO logs counts/metadata only; account numbers are masked, raw text never logged.
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )


def _write_json(ps, summary, out_dir: str) -> str:
    from src.render_xlsx import _basename

    def default(o):
        from datetime import date, datetime
        from decimal import Decimal
        if isinstance(o, Decimal):
            return str(o)
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        raise TypeError(str(type(o)))

    path = os.path.join(out_dir, f"{_basename(ps)}.json")
    payload = {
        "metadata": ps.metadata.model_dump(),
        "reconciled": ps.reconciled,
        "warnings": ps.warnings,
        "transactions": [t.model_dump() for t in ps.transactions],
        "summary": {
            "total_credits": summary.total_credits,
            "total_debits": summary.total_debits,
            "net_movement": summary.net_movement,
            "transaction_count": summary.transaction_count,
            "credit_categories": summary.credit_categories,
            "debit_categories": summary.debit_categories,
            "opening_balance": summary.opening_balance,
            "closing_balance": summary.closing_balance,
        },
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, default=default, indent=2)
    return path


def _finish(ps, summary, review_items, out_dir: str, want_json: bool, cost: dict) -> None:
    xlsx_path = render_xlsx.write_workbook(ps, summary, review_items, out_dir)
    result = recalc.recalc(xlsx_path)
    if result["status"] == "success":
        console.print(f"[green]Wrote[/green] {xlsx_path} "
                      f"(formulas recalculated, 0 errors)")
    elif result["status"] == "skipped":
        console.print(f"[green]Wrote[/green] {xlsx_path} "
                      f"[yellow](LibreOffice not found — formulas not pre-evaluated)[/yellow]")
    else:
        console.print(f"[yellow]Wrote[/yellow] {xlsx_path} but recalc reported "
                      f"{result['total_errors']} formula issue(s): {result.get('errors')}")

    if want_json:
        jp = _write_json(ps, summary, out_dir)
        console.print(f"[green]Wrote[/green] {jp}")

    recon = "reconciled" if ps.reconciled else ("unverified" if ps.reconciled is None else "NOT reconciled")
    console.print(
        f"  {summary.transaction_count} txns · "
        f"credits ₹{float(summary.total_credits):,.2f} · "
        f"debits ₹{float(summary.total_debits):,.2f} · {recon} · "
        f"{len(review_items)} review item(s) · ~${cost['estimated_cost_usd']:.4f}"
    )


@app.command()
def summarize(
    statement: Path = typer.Argument(..., exists=True, dir_okay=False,
                                     help="Statement .xls/.xlsx/.pdf"),
    out: Path = typer.Option(Path("output"), "--out", help="Output directory."),
    json_out: bool = typer.Option(False, "--json", help="Also write the canonical JSON."),
    password: Optional[str] = typer.Option(None, "--password", help="Password for protected PDFs."),
    batch: bool = typer.Option(False, "--batch", help="Use the Batch API (cheaper, not real-time)."),
    review_threshold: Optional[str] = typer.Option(None, "--review-threshold",
                                                   help="Override review value threshold (₹)."),
    date_order: Optional[str] = typer.Option(None, "--date-order",
                                             help="dayfirst (default) | monthfirst."),
    model: Optional[str] = typer.Option(None, "--model",
                                        help="Force ALL jobs to one model (default: Sonnet for "
                                             "categorize/review, Haiku for PDF extraction)."),
    verbose: bool = typer.Option(False, "--verbose", help="Debug logging."),
) -> None:
    """Summarize a single statement into the 3-sheet workbook."""
    _configure_logging(verbose)
    load_dotenv()
    if review_threshold:
        config.REVIEW_VALUE_THRESHOLD = review_threshold
    if date_order:
        config.DATE_ORDER = date_order

    client = LLMClient(batch=batch)
    try:
        ps, summary, review_items = pipeline.process(
            str(statement), client=client, model=model, password=password,
        )
    except ingest.IngestError as exc:
        console.print(f"[bold red]Cannot process {statement}:[/bold red] {exc}")
        raise typer.Exit(code=1)

    client.cost.log_summary()
    _finish(ps, summary, review_items, str(out), json_out, client.cost.as_dict())


@app.command("summarize-dir")
def summarize_dir(
    folder: Path = typer.Argument(..., exists=True, file_okay=False, help="Folder of statements."),
    out: Path = typer.Option(Path("output"), "--out", help="Output directory."),
    json_out: bool = typer.Option(False, "--json", help="Also write the canonical JSON."),
    batch: bool = typer.Option(False, "--batch", help="Use the Batch API (cheaper, not real-time)."),
    review_threshold: Optional[str] = typer.Option(None, "--review-threshold"),
    date_order: Optional[str] = typer.Option(None, "--date-order"),
    model: Optional[str] = typer.Option(None, "--model",
                                        help="Force ALL jobs to one model (default: Sonnet for "
                                             "categorize/review, Haiku for PDF extraction)."),
    verbose: bool = typer.Option(False, "--verbose", help="Debug logging."),
) -> None:
    """Bulk-process every statement in a folder (great with --batch)."""
    _configure_logging(verbose)
    load_dotenv()
    if review_threshold:
        config.REVIEW_VALUE_THRESHOLD = review_threshold
    if date_order:
        config.DATE_ORDER = date_order

    files = sorted(p for p in folder.iterdir()
                   if p.suffix.lower() in ingest.SUPPORTED_EXTENSIONS)
    if not files:
        console.print(f"[yellow]No supported statements in {folder}.[/yellow]")
        raise typer.Exit(code=1)
    console.print(f"Found {len(files)} statement(s).")

    client = LLMClient(batch=batch)
    ok, failed = 0, 0
    for path in files:
        console.print(f"\n[bold]── {path.name} ──[/bold]")
        try:
            ps, summary, review_items = pipeline.process(
                str(path), client=client, model=model,
            )
            _finish(ps, summary, review_items, str(out), json_out, client.cost.as_dict())
            ok += 1
        except ingest.IngestError as exc:
            console.print(f"[red]Skipped {path.name}:[/red] {exc}")
            failed += 1
        except Exception as exc:
            log.exception("Error on %s", path.name)
            console.print(f"[red]Error on {path.name}:[/red] {exc}")
            failed += 1

    client.cost.log_summary()
    console.print(f"\n[bold]Done:[/bold] {ok} ok, {failed} failed. "
                  f"~${client.cost.as_dict()['estimated_cost_usd']:.4f} total.")


if __name__ == "__main__":
    app()
