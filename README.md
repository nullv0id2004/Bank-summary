# Bank Statement Summarizer (India / INR)

A command-line tool that ingests one bank statement — **Excel (`.xls`/`.xlsx`) or
digital PDF, from any bank** — and produces a **3-sheet Excel workbook** plus an
optional JSON export:

1. **Transactions** — every transaction in a normalized table, with an LLM-assigned
   Category, plus Total Credits / Total Debits / Net Movement.
2. **Category Summary** — credits and debits rolled up by category with counts and
   % of total (as **live `SUMIFS`/`COUNTIFS` formulas**), a net summary, and
   opening/closing balances.
3. **Review with Client** — high-value or ambiguous transactions flagged with an
   AI-written clarification question and an empty "Client Response" column (a
   CA-style follow-up sheet).

It's an **India / INR** tool: ₹, `Cr.`/`Dr.` direction, `DD/MM/YYYY` day-first
dates, Indian lakh grouping (`4,80,000.00`), and Indian transaction semantics
(UPI / IMPS / NEFT / cheque / LPG subsidy / Nagar Nigam & Jal Nigam taxes / CBDT).

## Design principles

- **The cheapest token is the one never sent.** All totals, category rollups,
  percentages, and balances are computed deterministically and rendered as live
  Excel formulas. The model is used only for what's genuinely fuzzy.
- **Excel needs no LLM to extract.** A spreadsheet is already structured — it's
  parsed with pandas/openpyxl. Only PDF input uses the LLM to extract. Both
  front-ends produce the **same canonical schema**, so everything after extraction
  is shared.
- **Two fuzzy jobs only:** (a) assigning rich, accounting-style categories, and
  (b) writing the per-item clarification questions.
- **Normalize early, reconcile against the running balance** so correctness doesn't
  depend on layout or bank. Haiku by default; escalate to Sonnet only on a PDF
  reconciliation failure.

## Pipeline

```
file ─▶ ingest ─▶ extract ───────────────┐
        (route)   excel adapter (pandas)  │
                  └ or pdf adapter (LLM)   ├─▶ normalize ─▶ validate ─▶ aggregate ─▶ categorize ─▶ review ─▶ render
                                          │   (canonical)   (reconcile) (numbers)    (LLM)        (LLM)     (xlsx + json)
        scanned PDF ─▶ reject (clear error)
```

Stages after extraction are identical regardless of input format.

---

## Setup

Requires **Python 3.11+** and (for formula evaluation) **LibreOffice** (`soffice`).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then add your key:  ANTHROPIC_API_KEY=sk-ant-...
```

`.xls` is read via `xlrd`; if that fails on a given file the tool falls back to a
LibreOffice conversion automatically.

### Getting an Anthropic API key

The LLM jobs (categorization + review questions; PDF extraction) call the Anthropic
API, which is **pay-as-you-go** — there is no ongoing free tier, and a Claude.ai
Pro/Max subscription does **not** include API usage (billed separately). New
accounts usually get a small one-time trial credit; check the console for the
current amount.

1. Sign in at **console.anthropic.com**.
2. **Settings → Billing** → add a payment method / buy credits. *(Required before
   calls succeed; any trial credit is used first.)*
3. **Settings → API keys → Create Key** → copy it (shown only once). It looks like
   `sk-ant-api03-...`.
4. Put it in `.env` at the project root (git-ignored):
   ```bash
   cp .env.example .env
   # edit .env so it reads:  ANTHROPIC_API_KEY=sk-ant-api03-...
   ```
5. Verify auth without spending anything (token counting is free):
   ```bash
   python -c "from dotenv import load_dotenv; load_dotenv(); import anthropic; \
   print('OK', anthropic.Anthropic().messages.count_tokens(model='claude-haiku-4-5', \
   messages=[{'role':'user','content':'hi'}]).input_tokens)"
   ```

Cost is tiny: ~1¢/statement on `--model claude-haiku-4-5`, ~3¢ on the default
(Sonnet labels). A ~$5 balance covers hundreds of statements. Exact pricing and
trial-credit details live in the console (they change) — trust it over any number
quoted here.

### Free testing with Google Gemini (dummy data only)

For zero-cost testing you can switch the whole tool to **Google's Gemini free
tier** (no card required). ⚠️ The free tier **may train on your inputs**, so use it
only with **synthetic data** — never a real client's statement.

1. Get a free key at **aistudio.google.com** → *Get API key*.
2. In `.env`, add:
   ```
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=AIza...
   ```
   (your `ANTHROPIC_API_KEY` line can stay — it's ignored while `LLM_PROVIDER=gemini`.)
3. Generate a synthetic statement and run it:
   ```bash
   python scripts/make_demo.py                       # -> samples/demo_statement.xlsx
   python main.py summarize samples/demo_statement.xlsx --json
   ```

To go back to Claude for real statements, remove/comment the `LLM_PROVIDER` line.
The Gemini path runs every job on one free flash model (`gemini-2.5-flash`,
override with `GEMINI_MODEL`) via JSON-output mode; the Batch API and prompt
caching don't apply there.

## Usage

```bash
python main.py summarize STATEMENT.xls            # or .xlsx / .pdf
python main.py summarize STATEMENT.xlsx --json    # also write canonical JSON

# Options
#   --out DIR              output directory (default: ./output)
#   --json                 also write the canonical JSON
#   --password TEXT        password for protected PDFs
#   --batch                use the Batch API (cheaper, not real-time)
#   --review-threshold N   override the review value threshold (₹, default 10000)
#   --date-order TEXT      dayfirst (default) | monthfirst (for MM/DD banks)
#   --model TEXT           override the default model

python main.py summarize-dir FOLDER/ --batch      # bulk-process a folder
```

### Web frontend

Prefer a browser? There's a minimal web UI (FastAPI + React) that wraps this exact
pipeline — drag in a statement, watch the stages run, read the reconciled result,
and download the same workbook:

```bash
pip install -r requirements.txt          # now includes fastapi/uvicorn
cd frontend && npm install && npm run build && cd ..
uvicorn web.app:app --port 8000          # open http://localhost:8000
```

See [`web/README.md`](web/README.md) for the dev (hot-reload) setup and the API. The
**Try a sample** button runs a synthetic statement end-to-end with no upload.

Output: `output/<AccountHolder>_<period>_summary.xlsx` (+ `.json` with `--json`).
After writing, the workbook's formulas are evaluated with LibreOffice and checked
for errors; if `soffice` isn't installed the file is still written (formulas
evaluate when first opened in Excel/LibreOffice, via `fullCalcOnLoad`).

### Supported inputs

| Format | Notes |
|---|---|
| **Excel** (`.xls`/`.xlsx`/`.xlsm`) | Header auto-detected; single amount+`CR/DR` or separate debit/credit columns; lakh-grouped amounts; day-first dates. The main path — no LLM to extract. |
| **Digital PDF** (text layer) | LLM extraction, chunked by page group. Password-protected via `--password`. |
| ~~Scanned / image-only PDF~~ | **Rejected at ingest** with a clear error — OCR is out of scope. |

---

## Correctness (and two bugs from the reference that are fixed)

- **Reconciliation** is the bank-agnostic check: `opening + Σ(signed amounts) ≈ closing`,
  plus a per-row running-balance consistency check. It works for any layout because
  the extractor produces a consistent `Cr.`/`Dr.` sign convention.
- **Day-first dates.** `04/03/2026` is parsed as **4 March 2026**, not 3 April —
  fixing the misread in the reference sample. Dates are written as real Excel date
  cells formatted `DD/MM/YYYY`.
- **Opening balance is the balance *before* the first transaction**
  (`first.balance − first.amount_signed`), not the first row's post-transaction
  balance — fixing the reference's ₹17.88 off-by-one.
- **Ordering.** The source is oriented oldest-first and stable-sorted by date,
  preserving the bank's native intra-day posting order (timestamps don't reliably
  reflect it), so the running balance reconciles cleanly.
- The period is **derived from the actual transactions**, never the unreliable
  "Transaction Date From … To …" preamble line.

If a statement doesn't reconcile (or has no balances), a clearly-styled note is
written near the top of `Category Summary` rather than failing silently.

## Cost model

- **Excel input** (the main case): extraction is free (pandas); the only spend is
  one categorization call over **deduped** descriptions plus one review-questions
  call — a few thousand tokens on Haiku, well under a cent per statement.
- **PDF input**: adds the chunked extraction calls. Still cents, not dollars.

**Per-job model selection** (best value, the default): the quality-sensitive fuzzy
jobs — **categorization and review questions — run on Sonnet 4.6**; **PDF
extraction runs on Haiku 4.5** (it's output-token-heavy, where Haiku's cheaper
output matters), and still auto-escalates to Sonnet only on a reconciliation
failure. On the Excel path the Sonnet upgrade costs ~2–3¢/statement total. Pass
`--model claude-haiku-4-5` to force everything cheap, or `--model claude-sonnet-4-6`
to force everything to Sonnet. Configure the defaults in [`config.py`](config.py)
(`EXTRACT_MODEL` / `CATEGORIZE_MODEL` / `REVIEW_MODEL`).

Other levers, on by default: prompt caching (static system prompts/tool defs), the
Batch API (`--batch`, −50% for bulk), and description dedup before categorizing.
Every run logs an estimated cost from real token usage. Model IDs / pricing
(Haiku 4.5 / Sonnet 4.6) were verified against the live Anthropic docs at build time.

## Privacy posture

The reference workbook deliberately shows the **full** account number and holder
name — it's the client's own statement, prepared for their accountant — so the
**output workbook is not masked**, to match the sample. Masking applies to **logs**:
account numbers are masked (`mask_for_log`) and raw statement text is never logged
at INFO. `.env` and `tests/fixtures/*` are git-ignored — never commit real statements.

---

## Project layout

```
config.py            models, INR locale, thresholds, header tokens, pricing, styling
main.py              Typer CLI
src/
  ingest.py          route by type, verify PDF text layer, discover account/bank, log masking
  excel_extract.py   deterministic adapter: header detect, column map, day-first, lakh parse
  llm_layout.py      LLM fallback (map_columns) for unrecognized Excel layouts
  pdf_extract.py     LLM extraction for digital PDFs (metadata + chunked transactions)
  normalize.py       oldest-first ordering, period derivation, Srl renumber
  validate.py        reconciliation, opening/closing, per-row balance checks, dedupe
  aggregate.py       totals + per-category credit/debit rollups with % (the formula oracle)
  categorize.py      fuzzy job #1 — fresh accounting-style labels, no fixed list, no cache
  review.py          fuzzy job #2 — flag high-value/ambiguous rows + clarification questions
  render_xlsx.py     write the 3-sheet workbook with live SUMIFS/COUNTIFS formulas
  recalc.py          evaluate formulas via headless LibreOffice; report errors (self-contained)
  pipeline.py        end-to-end orchestration (LLM client injectable)
  schemas.py         canonical schema + forced-tool input schemas
  llm_client.py      Anthropic wrapper: caching, batch, retries, cost logging
prompts/             extract_transactions, extract_metadata, map_columns, categorize, review_questions
tests/               excel_extract, validate, aggregate, categorize, review, render, pipeline, ingest
```

## Testing

```bash
pip install pytest
pytest -q
```

The LLM is mocked throughout, so the suite never spends tokens. Coverage includes:
both Excel amount layouts, day-first parsing, Indian number parsing, the
opening-before-first-txn rule, reconciliation pass/fail + per-row breaks, fresh
categorization (single call over deduped descriptions), the review selection rule
(including IMPS-charge ref-sharing), and a full render → **LibreOffice recalc →
assert zero formula errors and that formula results equal the Python aggregates**
(the recalc test auto-skips if `soffice` is absent).

Drop real statements from a few different banks (Excel **and** PDF, plus a
credit-card) into `tests/fixtures/` to exercise the multi-format paths against
genuine layouts — see [`tests/fixtures/README.md`](tests/fixtures/README.md).
