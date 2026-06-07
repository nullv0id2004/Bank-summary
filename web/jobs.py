"""In-memory job store + a single background worker.

Each upload becomes a Job processed on one worker thread, so the pipeline runs
exactly as the CLI does — one statement at a time. Serial processing also lets us
safely apply per-job runtime overrides (review threshold, date order) onto the
shared ``config`` module without races, restoring them afterwards.

State is intentionally in-memory and ephemeral: this is a local, single-user tool.
Temp files live under a per-job directory and are swept on a TTL.
"""

from __future__ import annotations

import atexit
import logging
import shutil
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import config
from src import ingest, pipeline, recalc, render_xlsx
from src.llm_client import LLMClient
from web.serialize import serialize_result

log = logging.getLogger("bank_summarizer.web")

JOB_TTL_SECONDS = 60 * 60      # reclaim finished jobs (and their temp files) after an hour
STUCK_TTL_SECONDS = 30 * 60    # a job still "processing" this long is treated as dead
SWEEP_THROTTLE_SECONDS = 60    # don't re-scan more often than this on hot paths

# Ordered pipeline stages surfaced to the frontend. 're-extract' is the PDF
# reconciliation-failure retry; it sits after 'validate' so stage_index stays
# monotonic whether or not the retry fires.
STAGE_ORDER = [
    "queued", "ingest", "extract", "normalize", "validate", "re-extract",
    "categorize", "aggregate", "review", "render", "done",
]


@dataclass
class JobOptions:
    json_out: bool = False
    password: Optional[str] = None
    batch: bool = False
    review_threshold: Optional[str] = None
    date_order: Optional[str] = None
    model: Optional[str] = None


@dataclass
class Job:
    id: str
    filename: str
    workdir: str
    input_path: str
    options: JobOptions
    status: str = "queued"          # queued | processing | done | error
    stage: str = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    result: Optional[dict] = None
    error: Optional[str] = None
    error_kind: Optional[str] = None   # ingest error class name, when applicable
    xlsx_path: Optional[str] = None
    json_path: Optional[str] = None
    recalc_status: Optional[str] = None

    def public(self) -> dict:
        """Snapshot safe to serialise over the API (no filesystem paths)."""
        return {
            "id": self.id,
            "filename": self.filename,
            "status": self.status,
            "stage": self.stage,
            "stage_index": STAGE_ORDER.index(self.stage) if self.stage in STAGE_ORDER else 0,
            "stage_total": len(STAGE_ORDER) - 1,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "error_kind": self.error_kind,
            "recalc_status": self.recalc_status,
            "downloads": {
                "xlsx": f"/api/jobs/{self.id}/download/xlsx" if self.xlsx_path else None,
                "json": f"/api/jobs/{self.id}/download/json" if self.json_path else None,
            },
            "result": self.result,
        }


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._last_sweep = 0.0
        # One worker == one statement at a time (matches the CLI; avoids config races).
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="summarize")
        # Best-effort cleanup of any surviving temp dirs at process exit.
        atexit.register(self._cleanup_all)

    # -- lifecycle ---------------------------------------------------------- #
    def create(self, *, filename: str, data: bytes, options: JobOptions) -> Job:
        self._sweep()
        job_id = uuid.uuid4().hex
        workdir = tempfile.mkdtemp(prefix=f"bss_{job_id}_")
        # Keep the original (sanitised) name so the extension drives routing.
        safe_name = Path(filename).name or "statement"
        input_path = str(Path(workdir) / safe_name)
        with open(input_path, "wb") as fh:
            fh.write(data)
        job = Job(
            id=job_id, filename=safe_name, workdir=workdir,
            input_path=input_path, options=options,
        )
        with self._lock:
            self._jobs[job_id] = job
        self._pool.submit(self._run, job_id)
        return job

    def get(self, job_id: str) -> Optional[Job]:
        # Polling/downloads hit get() regularly, so drive the sweep from here too —
        # otherwise a finished job's temp dir leaks until the *next* upload.
        self._sweep()
        with self._lock:
            return self._jobs.get(job_id)

    # -- worker ------------------------------------------------------------- #
    def _run(self, job_id: str) -> None:
        job = self.get(job_id)
        if job is None:
            return
        job.status = "processing"
        job.stage = "ingest"
        job.started_at = time.time()

        opts = job.options
        prev_threshold = config.REVIEW_VALUE_THRESHOLD
        prev_date_order = config.DATE_ORDER
        try:
            if opts.review_threshold:
                config.REVIEW_VALUE_THRESHOLD = opts.review_threshold
            if opts.date_order:
                config.DATE_ORDER = opts.date_order

            client = LLMClient(batch=opts.batch)

            def on_stage(name: str) -> None:
                job.stage = name

            ps, summary, review_items = pipeline.process(
                job.input_path,
                client=client,
                model=opts.model,
                password=opts.password,
                on_stage=on_stage,
            )

            job.stage = "render"
            xlsx_path = render_xlsx.write_workbook(ps, summary, review_items, job.workdir)
            recalc_result = recalc.recalc(xlsx_path)
            job.recalc_status = recalc_result.get("status")
            job.xlsx_path = xlsx_path

            if opts.json_out:
                job.json_path = _write_json(ps, summary, review_items, client, job.workdir)

            job.result = serialize_result(ps, summary, review_items, client.cost.as_dict())
            client.cost.log_summary()
            job.stage = "done"
            job.status = "done"
        except ingest.IngestError as exc:
            job.status = "error"
            job.error_kind = type(exc).__name__
            # Client-safe message: never echo the temp path or raw library text
            # (which can carry the account number) across the API boundary.
            job.error = _client_ingest_message(exc, job.filename)
            log.warning("Ingest failed for %s: %s", job.filename, exc)
        except Exception as exc:  # noqa: BLE001 — keep detail server-side only
            job.status = "error"
            job.error_kind = type(exc).__name__
            job.error = "Processing failed. Check the statement and try again."
            log.exception("Pipeline failed for %s", job.filename)
        finally:
            job.finished_at = time.time()
            config.REVIEW_VALUE_THRESHOLD = prev_threshold
            config.DATE_ORDER = prev_date_order

    # -- housekeeping ------------------------------------------------------- #
    def _sweep(self) -> None:
        now = time.time()
        with self._lock:
            if now - self._last_sweep < SWEEP_THROTTLE_SECONDS:
                return
            self._last_sweep = now
            stale: list[Job] = []
            for jid, job in list(self._jobs.items()):
                expired = (
                    job.status in ("done", "error")
                    and (now - (job.finished_at or job.created_at)) > JOB_TTL_SECONDS
                )
                # A worker killed mid-run (OOM/crash) leaves a job wedged in
                # 'processing'; age it out on started_at so its temp dir can't leak.
                wedged = (
                    job.status == "processing"
                    and job.started_at is not None
                    and (now - job.started_at) > STUCK_TTL_SECONDS
                )
                if expired or wedged:
                    stale.append(job)
                    del self._jobs[jid]
        for job in stale:
            shutil.rmtree(job.workdir, ignore_errors=True)

    def _cleanup_all(self) -> None:
        with self._lock:
            dirs = [job.workdir for job in self._jobs.values()]
            self._jobs.clear()
        for d in dirs:
            shutil.rmtree(d, ignore_errors=True)


def _client_ingest_message(exc: ingest.IngestError, filename: str) -> str:
    """A path-free, PII-free message safe to return to the browser. The full
    detail stays in the server log; the UI also shows kind-specific guidance."""
    if isinstance(exc, ingest.EncryptedPDFError):
        return "This PDF is password protected. Add the password under Advanced options."
    if isinstance(exc, ingest.ScannedPDFError):
        return ("This PDF has no text layer (it looks scanned), so transactions can’t "
                "be read. Use a digital PDF or an Excel export.")
    return f"Couldn’t read “{filename}”. It may not be a supported statement export."


def _write_json(ps, summary, review_items, client, out_dir: str) -> str:
    """Write the canonical JSON export next to the workbook (download artefact)."""
    import json
    import os

    from src.render_xlsx import _basename

    payload = serialize_result(ps, summary, review_items, client.cost.as_dict())
    path = os.path.join(out_dir, f"{_basename(ps)}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    return path
