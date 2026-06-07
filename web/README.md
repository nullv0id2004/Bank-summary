# AMSD Bank Statement Summarizer — Web frontend

A minimal web UI over the existing CLI pipeline. Upload one statement, watch the
pipeline run, then read the reconciled, category-coded result and download the same
3-sheet Excel workbook (+ JSON) the CLI produces.

- **Backend** — `web/` : a thin [FastAPI](https://fastapi.tiangolo.com/) layer that
  reuses `src/pipeline.py` unchanged. One statement is processed at a time on a
  single background worker (matching the CLI), emitting per-stage progress.
- **Frontend** — `frontend/` : React 18 + Vite + Tailwind + framer-motion. A
  warm "ledger paper" theme (Fraunces + Hanken Grotesk, tabular figures, INR lakh
  grouping), staggered entrance animations, a live pipeline stepper, and animated
  category rollups.

## Run it

### 1. Backend

```bash
# from the project root, with the venv active and .env configured
pip install -r requirements.txt
uvicorn web.app:app --reload --port 8000     # or:  RELOAD=1 python -m web
```

`.env` drives the LLM provider exactly as the CLI does. For zero-cost testing set
`LLM_PROVIDER=gemini` (synthetic data only — see the main README). The
**Try a sample** button needs no upload and no real data.

### 2. Frontend

**Development** (hot reload; the Vite dev server proxies `/api` to `:8000`):

```bash
cd frontend
npm install
npm run dev            # http://localhost:5173
```

**Production** (single process — FastAPI serves the built app at `/`):

```bash
cd frontend && npm run build      # emits frontend/dist
uvicorn web.app:app --port 8000   # open http://localhost:8000
```

## API

| Method | Path | Purpose |
|---|---|---|
| `GET`  | `/api/health` | provider, model choices, defaults, accepted extensions |
| `POST` | `/api/jobs` | multipart upload + options → `{ id, ... }` (202) |
| `POST` | `/api/sample` | generate + process a synthetic statement |
| `GET`  | `/api/jobs/{id}` | poll status / stage / result |
| `GET`  | `/api/jobs/{id}/download/{xlsx\|json}` | download an artefact |

Jobs and their temp files are in-memory and swept after an hour — this is a local,
single-user tool, not a multi-tenant service.
