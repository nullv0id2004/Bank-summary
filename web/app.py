"""FastAPI app: upload a statement, poll a job, download the artefacts.

Run it:
    uvicorn web.app:app --reload --port 8000        # dev (with the Vite dev server)
    python -m web                                    # same, convenience wrapper

In production the built frontend (frontend/dist) is served from ``/`` by this app,
so the whole tool is one process on one port.
"""

from __future__ import annotations

import importlib.util
import logging
import shutil
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

load_dotenv()

import config  # noqa: E402  (after load_dotenv so provider/model selection sees .env)
from src import ingest  # noqa: E402
from web.jobs import JobOptions, JobStore  # noqa: E402

log = logging.getLogger("bank_summarizer.web")

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB — generous for a single statement
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

app = FastAPI(title="AMSD Bank Statement Summarizer", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    # Vite dev server origins; the bundled prod build is same-origin so needs none.
    allow_origins=[
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:4173", "http://127.0.0.1:4173",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

store = JobStore()


# --------------------------------------------------------------------------- #
# Metadata
# --------------------------------------------------------------------------- #
def _model_choices() -> list[dict]:
    if config.LLM_PROVIDER == "gemini":
        return [{"id": "", "label": f"{config.GEMINI_MODEL} (free tier)", "default": True}]
    return [
        {"id": "", "label": "Auto — Sonnet labels, Haiku extraction", "default": True},
        {"id": "claude-haiku-4-5", "label": "Haiku 4.5 — cheapest"},
        {"id": "claude-sonnet-4-6", "label": "Sonnet 4.6 — best quality"},
    ]


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "provider": config.LLM_PROVIDER,
        "models": _model_choices(),
        "soffice": shutil.which("soffice") is not None or shutil.which("libreoffice") is not None,
        "defaults": {
            "review_threshold": config.REVIEW_VALUE_THRESHOLD,
            "date_order": config.DATE_ORDER,
            "currency_symbol": config.CURRENCY_SYMBOL,
        },
        "accepted_extensions": list(ingest.SUPPORTED_EXTENSIONS),
    }


# --------------------------------------------------------------------------- #
# Jobs
# --------------------------------------------------------------------------- #
def _parse_options(
    json_out: bool, password: Optional[str], batch: bool,
    review_threshold: Optional[str], date_order: Optional[str], model: Optional[str],
) -> JobOptions:
    # Normalise empty form strings to None.
    def clean(v: Optional[str]) -> Optional[str]:
        v = (v or "").strip()
        return v or None

    do = clean(date_order)
    if do and do not in ("dayfirst", "monthfirst"):
        raise HTTPException(422, "date_order must be 'dayfirst' or 'monthfirst'.")
    rt = clean(review_threshold)
    if rt is not None:
        # Validate as the Decimal type the pipeline actually consumes, and reject
        # non-finite / negative values up front (nan would crash the worker mid-run;
        # inf would silently flag nothing).
        try:
            d = Decimal(rt)
        except InvalidOperation:
            raise HTTPException(422, "review_threshold must be a number.")
        if not d.is_finite() or d < 0:
            raise HTTPException(422, "review_threshold must be a finite, non-negative number.")
    return JobOptions(
        json_out=json_out, password=clean(password), batch=batch,
        review_threshold=rt, date_order=do, model=clean(model),
    )


@app.post("/api/jobs")
async def create_job(
    file: UploadFile = File(...),
    json_out: bool = Form(True),
    password: Optional[str] = Form(None),
    batch: bool = Form(False),
    review_threshold: Optional[str] = Form(None),
    date_order: Optional[str] = Form(None),
    model: Optional[str] = Form(None),
) -> JSONResponse:
    name = file.filename or "statement"
    ext = Path(name).suffix.lower()
    if ext not in ingest.SUPPORTED_EXTENSIONS:
        raise HTTPException(
            415,
            f"Unsupported file type '{ext or '(none)'}'. "
            f"Accepted: {', '.join(ingest.SUPPORTED_EXTENSIONS)}.",
        )
    data = await _read_capped(file, MAX_UPLOAD_BYTES)
    if not data:
        raise HTTPException(422, "Uploaded file is empty.")

    options = _parse_options(json_out, password, batch, review_threshold, date_order, model)
    # Writing the upload to disk is blocking — keep it off the event loop.
    job = await run_in_threadpool(store.create, filename=name, data=data, options=options)
    return JSONResponse(job.public(), status_code=202)


async def _read_capped(file: UploadFile, cap: int) -> bytes:
    """Read an upload in chunks, bailing as soon as it exceeds the cap (so an
    oversized file can't be fully buffered into memory first)."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > cap:
            raise HTTPException(413, f"File exceeds the {cap // (1024 * 1024)} MB limit.")
        chunks.append(chunk)
    return b"".join(chunks)


@app.post("/api/sample")
def create_sample_job() -> JSONResponse:
    """Generate a synthetic statement and process it — a zero-setup demo."""
    spec = importlib.util.spec_from_file_location(
        "make_demo", str(PROJECT_ROOT / "scripts" / "make_demo.py")
    )
    if spec is None or spec.loader is None:
        raise HTTPException(500, "Sample generator unavailable.")
    make_demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_demo)

    # TemporaryDirectory guarantees cleanup even if make() raises.
    with tempfile.TemporaryDirectory(prefix="bss_sample_") as tmp_dir:
        tmp_path = str(Path(tmp_dir) / "demo_statement.xlsx")
        make_demo.make(tmp_path)
        data = Path(tmp_path).read_bytes()

    job = store.create(
        filename="demo_statement.xlsx", data=data, options=JobOptions(json_out=True),
    )
    return JSONResponse(job.public(), status_code=202)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    job = store.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found (it may have expired).")
    return job.public()


@app.get("/api/jobs/{job_id}/download/{fmt}")
def download(job_id: str, fmt: str):
    job = store.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found (it may have expired).")
    if fmt == "xlsx":
        path, media = job.xlsx_path, (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    elif fmt == "json":
        path, media = job.json_path, "application/json"
    else:
        raise HTTPException(404, "Unknown format. Use 'xlsx' or 'json'.")
    if not path or not Path(path).is_file():
        raise HTTPException(404, f"No {fmt} artefact for this job.")
    return FileResponse(path, media_type=media, filename=Path(path).name)


# --------------------------------------------------------------------------- #
# Static frontend (production build). Mounted last so /api wins.
# --------------------------------------------------------------------------- #
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
else:
    @app.get("/")
    def _no_frontend() -> dict:
        return {
            "message": "Backend is running. Build the frontend (cd frontend && npm run build) "
                       "or start the Vite dev server (npm run dev).",
            "health": "/api/health",
        }
