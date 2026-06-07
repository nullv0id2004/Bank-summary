# Bank Statement Summarizer — Build Specification (v2)

> **For the implementing agent (Claude Code):** This is a complete, executable build spec. Build it end to end. Where it gives concrete code, that's the intended design; where it gives prose, implement faithfully to the described behavior and signatures. **Verify current Anthropic model IDs, the Message Batches API, and prompt-caching syntax against the live docs** (`https://docs.claude.com/en/api/overview`, `https://docs.claude.com/en/docs/build-with-claude/prompt-caching`) before writing API code — these drift. The target output format is defined by a real sample (an IDBI workbook); a reference description of both the sample **input** and the sample **output** is in §3. After scaffolding, ask the user to drop statements from a few different banks (Excel *and* PDF) into `tests/fixtures/` so the multi-format paths get exercised.

---

## 1. Goal

A command-line tool that ingests one bank statement — **Excel (`.xls`/`.xlsx`) or digital PDF, from any bank** — and produces a **3-sheet Excel workbook** matching the reference format:

1. **Transactions** — every transaction in a normalized table, with an LLM-assigned Category, plus Total Credits / Total Debits / Net Movement.
2. **Category Summary** — credits and debits rolled up by category with counts and % of total, plus net summary and opening/closing balances.
3. **Review with Client** — high-value or ambiguous transactions flagged with an AI-written clarification question and an empty "Client Response" column (a CA-style follow-up sheet).

An optional JSON export of the canonical data is also produced.

This is an **India / INR** tool: ₹, `Cr.`/`Dr.` direction, `DD/MM/YYYY` dates, Indian lakh number grouping (`4,80,000.00`), and Indian transaction semantics (UPI / IMPS / NEFT / cheque / LPG subsidy / Nagar Nigam & Jal Nigam taxes / CBDT). Design for that locale.

## 2. Design principles (these drive every decision)

- **The cheapest token is the one never sent.** All totals, category rollups, percentages, and balances are computed deterministically (and rendered as live Excel formulas). The LLM is used only for what's genuinely fuzzy.
- **Excel input needs no LLM to extract.** A spreadsheet is already structured — parse it with pandas/openpyxl. Only PDF input uses an LLM to extract transactions. Both front-ends produce the **same canonical schema**, so everything after extraction is shared.
- **Two fuzzy jobs only:** (a) assigning the rich, client-specific categories, and (b) writing the per-item clarification questions for the review sheet.
- **Normalize early, validate independently of format.** Reconcile against the running balance so correctness doesn't depend on layout or bank.
- **Match the sample exactly.** The output workbook's sheet names, columns, sections, and conventions mirror the reference (§3.2). The reference's conventions override generic styling defaults.
- **Cheapest model that clears the bar:** Haiku by default; escalate to Sonnet only on a PDF reconciliation failure.

## 3. Reference input & output (verified against the real sample)

### 3.1 Reference INPUT — IDBI net-banking Excel export
- One sheet named `OpTransactionHistoryUX5_XLS`. **Two leading empty columns**; data starts further right.
- **Preamble rows 1–5** (not transactions): `Account Statement for <acct>`, `Account Id <acct>: <NAME>`, `Search Criteria`, `Transaction Date From : 01/04/2025 to : 14/05/2025`. ⚠ The "Transaction Date From … to …" line is **unreliable** — in the sample it says "to 14/05/2025" but the data runs to 28/03/2026. **Derive the period from the actual transactions, never from this line.**
- **Header row** (detect it; don't hard-code its position): `Srl | Txn Date | Value Date | Description | Cheque No | CR/DR | CCY | Amount (INR) | Balance (INR)`.
- **Amount is a single column** with a **separate `CR/DR` direction column** (`Cr.` / `Dr.`) — the sign comes from `CR/DR`, not a minus sign.
- **Dates are `DD/MM/YYYY`**, stored as strings; `Txn Date` includes a time (`28/03/2026 06:25:31`), `Value Date` is date-only.
- **Amounts are strings with Indian lakh grouping**: `4,80,000.00`, `5,385.60`. Strip commas → `Decimal`.
- An optional **trailing remarks column** carries hand-notes (`C.K. Sharma`, `IT PAYMENT`) — capture it into `remarks` when present.
- The statement is sorted **newest-first**; running balance is the post-transaction balance. Sorting ascending by (date, time) makes it reconcile cleanly.

This is one *known pattern*; the generic Excel adapter (§6.2) detects the header and maps columns so other banks' layouts work too.

### 3.2 Reference OUTPUT — the workbook to reproduce
Three sheets, in this order. Reproduce headers, sections, and layout closely.

**Sheet `Transactions`:**
- Row 1: title `IDBI Bank — Account Statement Analysis` (use the detected bank name).
- Row 2: `Account Holder:` · NAME · (gap) · `Account No:` · account number.
- Row 3: `Period:` · `DD/MM/YYYY to DD/MM/YYYY` · (gap) · `Total Transactions:` · count.
- Row 5 header: `Srl | Txn Date | Value Date | Description | Cheque No | Cr/Dr | Amount (₹) | Balance (₹) | Category | Remarks`.
- Rows 6…N: the transactions.
- Then: `Total Credits:` , `Total Debits:` , `Net Movement:` (right-aligned, in the Amount column).

**Sheet `Category Summary`:**
- Title + subtitle (`NAME — A/c <acct> (Bank)`).
- Section `INCOME / RECEIPTS (CREDITS)` → header `Category | No. of Txns | Total Amount (₹) | % of Total Credits` → one row per credit category (sorted by amount desc) → `TOTAL CREDITS`.
- Section `EXPENSES / PAYMENTS (DEBITS)` → same columns (`% of Total Debits`) → `TOTAL DEBITS`.
- `NET SUMMARY`: Total Credits / Total Debits / Net Movement.
- `Opening Balance (<date>)` / `Closing Balance (<date>)`.

**Sheet `Review with Client`:**
- Title + note ("These transactions require clarification from the client for proper accounting treatment.").
- Header: `# | Date | Description | Cr/Dr | Amount (₹) | Current Category | Question / Clarification Needed | Client Response`.
- Rows sorted by amount desc; `Client Response` left blank.

> **Privacy note (deliberate):** the reference workbook shows the **full** account number and holder name (it's the client's own statement, prepared for their accountant), so the *output workbook* is **not** masked — match the sample. Masking still applies to **logs**: never log the full account number or raw statement text at INFO level.

## 4. Assumptions (adjust if wrong)

- Language/stack: **Python 3.11+**.
- Inputs: **Excel (`.xls`/`.xlsx`) and digital PDF**. Scanned/image-only PDFs are out of scope — detect and reject with a clear error (no OCR).
- Locale: **India / INR** (see §1). A non-INR statement should still parse, but don't sum across currencies.
- One account per file (multi-account handling noted in §12).
- Primary deliverable is the `.xlsx` workbook; JSON export is secondary/optional.

## 5. Tech stack & dependencies

`requirements.txt`:

```
anthropic>=0.40.0
pandas>=2.2.0
openpyxl>=3.1.0          # read .xlsx, and WRITE the output workbook
xlrd>=2.0.1              # read legacy .xls (xlrd 2.x is .xls-only — exactly what we need)
pdfplumber>=0.11.0       # PDF text extraction
pypdf>=4.0.0             # PDF metadata / password handling
pydantic>=2.6.0
typer>=0.12.0
rich>=13.7.0
python-dotenv>=1.0.0
tenacity>=8.2.0
```

Notes:
- **`.xls` reading:** `pd.read_excel(path, engine="xlrd")`. If `xlrd` ever fails on a particular file, fall back to a LibreOffice conversion (`soffice --headless --convert-to xlsx`) then read the result. (LibreOffice is also used by the formula-recalc step below.)
- **Formula recalculation:** the output workbook uses Excel formulas (§6.8), which openpyxl writes but does not evaluate. After writing, run the xlsx skill's recalc script to evaluate and verify zero errors:
  ```bash
  python /mnt/skills/public/xlsx/scripts/recalc.py output.xlsx
  ```
  (It returns JSON; `status` must be `success` with `total_errors: 0`. Vendor a copy of `recalc.py` and `scripts/office/soffice.py` into the repo so the tool is self-contained.)
- No other system packages required for the digital-PDF / Excel paths.

## 6. Pipeline

```
file ─▶ ingest ─▶ extract ──────────────┐
        (route)   excel adapter (pandas) │
                  └ or pdf adapter (LLM) ├─▶ normalize ─▶ validate ─▶ aggregate ─▶ categorize ─▶ review ─▶ render
                                          │  (canonical)   (reconcile) (numbers)    (LLM)        (LLM)     (xlsx+json)
        scanned PDF ─▶ reject (clear error)
```

Stages 4–8 (normalize → render) are identical regardless of input format.

### 6.1 `ingest.py` — route by type
- Dispatch on extension: `.xls`/`.xlsx` → Excel adapter; `.pdf` → PDF adapter; else → clear error.
- For PDF, verify a text layer exists (avg chars/page ≥ `TEXT_LAYER_MIN_CHARS`); if not, raise "This looks like a scanned PDF; only digital PDFs are supported."
- Extract account holder + account number from the preamble/first page via regex (e.g. `Account Id\s+(\d+)\s*:\s*(.+)`), and a `bank_hint` (from filename and/or preamble text). Output a small `SourceDoc` describing what was found.

### 6.2 `excel_extract.py` — deterministic, format-agnostic (the main path for this user)
Goal: turn *any* bank's Excel export into canonical transactions with **no LLM** in the common case.

1. **Load.** `.xlsx` via openpyxl/pandas; `.xls` via `pd.read_excel(engine="xlrd")`. If multiple sheets, pick the one whose cells contain the most transaction-table tokens.
2. **Detect the header row.** Scan the first ~25 rows; score each by how many normalized cells match a token set: `{date, txn date, value date, transaction date, description, particulars, narration, cheque, chq, cr/dr, dr/cr, type, withdrawal, deposit, debit, credit, amount, balance}`. Highest-scoring row is the header; rows above it are preamble (discard).
3. **Map columns to canonical roles** by fuzzy-matching header text. Support **both** amount layouts:
   - (a) **single amount column + a direction column** (`CR/DR`, `Type`, `Dr/Cr`) → magnitude + sign from the direction.
   - (b) **separate debit/credit columns** (`Withdrawal`/`Deposit`, `Debit`/`Credit`) → exactly one is populated per row; sign accordingly.
4. **Parse each data row** (keep only rows where a date and an amount both parse):
   - **Date:** `pd.to_datetime(value, dayfirst=True, errors="coerce")`. **Always day-first.** Keep the time on `txn_datetime` for ordering; store date-only for display. (This is the fix for the sample's bug where `04/03/2026` = 4 March was misread as 3 April.)
   - **Amount:** strip `₹`, `INR`, spaces, and **commas** (Indian grouping), then `Decimal`. `4,80,000.00` → `480000.00`.
   - **Direction → signed amount:** `Cr.`/`CR`/`C`/credit-column → positive; `Dr.`/`DR`/`D`/debit-column → negative. Store both `amount_signed` (for math) and the positive magnitude + `cr_dr` string (for display, to match the sample).
   - **Cheque No** and any **trailing remarks** column → optional fields.
5. **Confidence check / LLM fallback.** If the header isn't found, a required role is unmapped, or too many rows fail to parse, call `llm_layout.map_columns(first_30_rows_as_tsv)` → returns `{header_row_index, column_roles}` via a forced tool; then re-parse deterministically with that mapping. This is one small, cheap call and only fires on unrecognized layouts.
6. **Reference adapter.** Ship the IDBI pattern from §3.1 as the first known layout (sheet name, two leading empty columns, single amount + `CR/DR`, `DD/MM/YYYY HH:MM:SS`, lakh-formatted amounts, optional remarks). The generic detector should already handle it; this just documents the canonical example.

Output: canonical transactions + `StatementMetadata`.

### 6.3 `pdf_extract.py` — LLM extraction (digital PDF only)
- `pdfplumber` per-page text (page-segmented). Strip obvious non-transaction boilerplate.
- **Metadata call** (first ~2 pages) → `StatementMetadata`.
- **Transaction extraction**, chunked by `EXTRACTION_PAGE_CHUNK_SIZE` pages (chunk because the bottleneck is *output* tokens — a long statement's JSON can exceed the model's max output). Forced-tool structured output per chunk; concatenate. Same canonical schema, same sign convention (Cr./Dr.), same day-first dates as the Excel path.
- Default model Haiku; the extraction prompt is the same disciplined, format-agnostic, India-aware prompt described in §8.

### 6.4 `normalize.py`
- Merge extractor output into `ParsedStatement`. Sort ascending by `(txn_datetime, srl)`. Trim trailing whitespace on descriptions. Ensure `Decimal` types throughout.

### 6.5 `validate.py` — reconciliation (bank-agnostic correctness)
- **Opening balance** = `first_row.balance − first_row.amount_signed` (the balance *before* the first transaction). **Do not** use the first row's post-transaction balance as the opening balance — that's the off-by-one bug in the sample (it made Net Movement and closing−opening disagree by ₹17.88).
- **Closing balance** = `last_row.balance`.
- **Reconcile:** `abs(opening + Σ amount_signed − closing) ≤ RECON_TOLERANCE`.
- **Per-row running-balance check** (where balance is present): `balance[i] ≈ balance[i-1] + amount_signed[i]`; collect any breaks (they indicate a parse error or a missing transaction) into `warnings`.
- **Dedupe** exact duplicate rows (same date, description, amount, balance).
- **No-balance statements** (some credit cards): skip the running-balance checks; reconcile via statement opening/closing fields if available, else mark `reconciled=None` and warn.
- On a **PDF** reconciliation failure: re-extract the affected chunks with the escalation model, then re-check; if still failing, set `reconciled=False` and surface a prominent warning. (Excel parse failures are deterministic — fix the adapter rather than retrying.)
- `Decimal` everywhere; never floats.

### 6.6 `aggregate.py` — numbers, computed in code (and cross-checked against the formulas)
Pure functions over validated transactions: total credits, total debits, net movement, counts; per-category credit totals and debit totals with counts and % of section total; opening/closing balances. These computed values feed the **JSON** export and serve as the **test oracle** for the Excel formulas in §6.8 (the two must agree).

### 6.7 `categorize.py` — fuzzy job #1 (LLM decides categories fresh each run)
Per the chosen design, the model assigns categories **each run with no persisted mapping and no fixed taxonomy** — it produces specific, accounting-style labels like the sample (`UPI Receipts – C.K. Sharma (Family)`, `Investment Receipts – Nuvama Wealth`, `Self Cheque Withdrawal`, `Bank Charges – SMS`, `LPG Subsidy (Govt.)`).
- **Dedupe descriptions within the run** (this is the only token optimization, and it's free correctness too — identical descriptions get identical labels). Send each unique description with light context (`cr_dr`, amount magnitude band, whether a cheque number is present) to the model in one call (a few if very large) using a forced tool that returns `{description → category_label}`.
- The prompt (see §8) instructs the model to: name recognizable entities (people, investment firms, government bodies); distinguish receipts vs payments; identify rails (UPI/IMPS/NEFT), charges, interest, subsidies, and taxes; keep labels consistent across identical/similar descriptions; and **not** restrict itself to a fixed list.
- Apply labels back to all transactions.
- (Because labels are inferred fresh, they may vary slightly run-to-run — that's accepted. A future option to pin labels by passing a prior run's mapping is a one-line extension, but is **not** in scope now.)

### 6.8 `review.py` — fuzzy job #2 (flagging + clarification questions)
- **Select candidates** by rule (`REVIEW_VALUE_THRESHOLD`, default ₹10,000): include a transaction if its magnitude ≥ threshold **OR** its description/category matches ambiguity patterns — payment gateways (`ATOM`, `BILLDESK`, `PAYU`, `RAZORPAY`, `CCAVENUE`), self/own transfers (IMPS/NEFT/UPI to own name), cash deposits, third-party cheque receipts (`ACHECS`/cheque), tax payments (`CBDT`, `NAGAR NIGAM`, property/water tax), and self cheque withdrawals.
  - *Optional refinement:* also flag small bank charges that share an IMPS/NEFT reference number with an already-flagged large transfer (the sample flags the ₹11.80 and ₹17.70 IMPS charges for this reason).
- For each candidate, the LLM writes a short, specific **clarification question** in the sample's style ("Large self-cheque withdrawal — purpose needs clarification"; "Payment via ATOM gateway — confirm if investment or purchase"). Batch all questions into one call (forced tool → list of `{srl, question}`).
- Output sorted by amount desc; `Client Response` blank.

### 6.9 `render_xlsx.py` — produce the workbook (openpyxl)
Build the three sheets per §3.2. Conventions:
- **Font:** Arial throughout. Bold titles, bold section/table headers with a light fill, freeze panes below each table header, sensible column widths, wrap text on the long "Question/Clarification" column.
- **Dates:** write **real date cells** with number format `DD/MM/YYYY` (correct *and* Excel-native — do not write US-style and do not write text).
- **Amounts/balances:** number format `#,##0.00`. (Optional authentic Indian lakh grouping via a custom format string; standard grouping is fine.)
- **Use live Excel formulas, not hardcoded values,** for everything derived (per the xlsx skill). The `Transactions` sheet holds the data (positive `Amount (₹)` magnitude + `Cr/Dr` text + `Category`); the totals and the entire `Category Summary` reference it:
  - `Total Credits` = `SUMIF(CrDr_range,"Cr.",Amount_range)`; `Total Debits` = `SUMIF(CrDr_range,"Dr.",Amount_range)`; `Net Movement` = credits − debits.
  - Category rows: `SUMIFS(Amount, Category, <cat>, CrDr, "Cr."/"Dr.")` and `COUNTIFS(...)`; `%` = category total / section total wrapped in `IFERROR(...,0)` to guarantee zero `#DIV/0!`.
  - The distinct category lists (split into credit-side and debit-side, sorted by computed total desc) come from `categorize.py`; the tool writes one row per category with the formulas above.
- After writing, run `recalc.py`; require `total_errors: 0`. The recomputed formula results must match `aggregate.py`'s Python values (a test).
- If `validate` produced warnings (e.g. an unreconciled balance), add a clearly-styled note near the top of `Category Summary` rather than failing silently.

Filename: `<AccountHolder>_<period>_summary.xlsx` (sanitized) in the output dir. Also emit `<…>.json` (canonical `ParsedStatement` + computed summary) when `--json` is set.

## 7. Canonical schema (`schemas.py`)

```python
from decimal import Decimal
from datetime import datetime, date
from pydantic import BaseModel, Field

class Transaction(BaseModel):
    srl: int | None = None
    txn_datetime: datetime | None = None     # full timestamp for ordering
    txn_date: date                           # for display (DD/MM/YYYY)
    value_date: date | None = None
    description: str
    cheque_no: str | None = None
    cr_dr: str                               # "Cr." | "Dr." (display)
    amount_signed: Decimal                   # +inflow / -outflow (math)
    amount_abs: Decimal                      # positive magnitude (display)
    balance: Decimal | None = None
    category: str | None = None              # filled by categorize.py
    remarks: str | None = None

class StatementMetadata(BaseModel):
    bank_name: str | None = None
    account_holder: str | None = None
    account_no: str | None = None            # full, shown in workbook; masked in logs
    currency: str = "INR"
    period_start: date | None = None         # derived from transactions
    period_end: date | None = None
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None

class ParsedStatement(BaseModel):
    metadata: StatementMetadata
    transactions: list[Transaction]
    reconciled: bool | None = None
    warnings: list[str] = Field(default_factory=list)
```

Tool schemas (forced-tool structured output): `extract_transactions` (list of `{srl, txn_date, value_date, description, cheque_no, cr_dr, amount, balance}` — PDF path); `map_columns` (`{header_row_index, column_roles}` — Excel fallback); `categorize` (`{assignments: {description: label}}`); `review_questions` (`{items: [{srl, question}]}`).

## 8. Prompts (`prompts/`)

**`extract_transactions.txt`** (PDF path, system — mark cacheable): the §-prior format-agnostic extractor, India-aware — `amount` signed (outflow negative); recognize `Cr.`/`Dr.`; dates `DD/MM/YYYY` (day-first); ignore preamble/headers/footers/marketing; return only via the tool.

**`categorize.txt`** (system — mark cacheable): "Assign each transaction a specific, accounting-style category label for an Indian bank statement (INR). Produce labels in the style of a chartered accountant's working papers — name recognizable parties (individuals, investment firms like Nuvama/Angel One, government bodies), distinguish **receipts** from **payments**, identify rails (UPI/IMPS/NEFT), and call out charges, interest, subsidies (e.g. LPG subsidy), and taxes (income tax/CBDT, property tax/Nagar Nigam, water tax/Jal Nigam). Use the same label for identical or clearly-equivalent descriptions. Do not restrict yourself to a fixed list. Return only through the tool."

**`review_questions.txt`** (system — mark cacheable): "For each flagged transaction, write one short, specific question a CA would ask the client to clarify accounting treatment (purpose, payee, or nature of receipt). Be concrete and concise, in the style: 'Payment via ATOM gateway — confirm if investment or purchase.' Return only through the tool."

## 9. Anthropic client (`llm_client.py`)
Centralize the cost levers (verify syntax against current docs):
- **Models** from config: `DEFAULT_MODEL` (Haiku), `ESCALATION_MODEL` (Sonnet). Confirm current IDs via the docs/models page.
- **Prompt caching:** pass the static system prompts/tool defs as cacheable blocks (`"cache_control": {"type": "ephemeral"}`).
- **Batch mode** (`--batch`): submit categorization/PDF-extraction requests via the Message Batches API; collect by `custom_id`. For bulk runs where latency doesn't matter.
- **Retries:** `tenacity` (exponential backoff on rate-limit/5xx).
- **Cost logging:** read `usage` (input/output/cache tokens), multiply by configured rates, log a per-run estimate.

Reference pricing to seed `config.py` (per million tokens — **confirm against current docs**): Haiku ≈ $1.00 / $5.00; Sonnet ≈ $3.00 / $15.00; Batch −50%; cached input ≈ −90%; output is 5× input.

## 10. Config (`config.py`)

```python
DEFAULT_MODEL = "..."        # current Haiku ID — verify via docs
ESCALATION_MODEL = "..."     # current Sonnet ID — verify via docs

CURRENCY_SYMBOL = "₹"
FONT = "Arial"
DATE_ORDER = "dayfirst"                  # India default; override per bank if needed
TEXT_LAYER_MIN_CHARS = 100               # PDF: below this avg/page -> reject as scanned
EXTRACTION_PAGE_CHUNK_SIZE = 8           # PDF extraction chunking (output-token bound)
RECON_TOLERANCE = "0.05"                 # Decimal
REVIEW_VALUE_THRESHOLD = "10000"         # Decimal; flag txns at/above this

HEADER_TOKENS = ["date","txn date","value date","transaction date","description",
                 "particulars","narration","cheque","chq","cr/dr","dr/cr","type",
                 "withdrawal","deposit","debit","credit","amount","balance"]
AMBIGUITY_PATTERNS = ["ATOM","BILLDESK","PAYU","RAZORPAY","CCAVENUE","CASH RECEIPT",
                      "CASH DEPOSIT","ACHECS","CBDT","NAGAR NIGAM","JAL NIGAM",
                      "IMPS","NEFT"]   # combined with value + self-transfer heuristics

PRICING = {"haiku": {"input":1.00,"output":5.00}, "sonnet": {"input":3.00,"output":15.00}}
```

## 11. CLI (`main.py`, Typer)

```
python main.py summarize STATEMENT.{xls,xlsx,pdf} [options]

Options:
  --out DIR              Output directory (default: ./output)
  --json                 Also write the canonical JSON
  --password TEXT        Password for protected PDFs
  --batch                Use the Batch API (cheaper, not real-time)
  --review-threshold N   Override the review value threshold (₹)
  --date-order TEXT      dayfirst (default) | monthfirst, for banks that use MM/DD
  --model TEXT           Override the default model

python main.py summarize-dir FOLDER/ --batch    # bulk-process a folder
```

Input format is auto-detected by extension.

## 12. Edge cases to handle (and test)

- **Different bank Excel layouts** — separate debit/credit (or withdrawal/deposit) columns, different header text, different sheet names, varying preamble; header auto-detection + column mapping + LLM fallback cover these.
- **Different bank PDFs** — handled by the LLM extractor.
- **Legacy `.xls`** — `xlrd` engine; LibreOffice conversion fallback.
- **Date order** — default day-first (India); if >12 appears in the day position consistently, the file may be MM/DD — honor `--date-order` and warn on ambiguity.
- **Indian number formatting** — lakh grouping (`4,80,000.00`); strip commas before `Decimal`.
- **Multi-currency** — capture currency; never sum across currencies.
- **Multiple accounts in one file** — detect and either split per account or scope to one; document the behavior chosen.
- **Credit-card statements** — often no running balance; skip the running-balance check and reconcile via statement totals.
- **Descriptions with trailing spaces; newest-first ordering; an unreconciled balance** → flag in `warnings` and surface a note in the workbook.
- **Scanned PDF** — rejected at ingest with a clear error (no OCR).

## 13. Testing

Fixtures: the IDBI `.xls`; at least one **other** bank's Excel with **separate debit/credit columns**; one **digital PDF**; one **credit-card** statement. Mock the LLM in CI (record/replay) so tests don't spend tokens.

- `test_excel_extract.py`: header detection + column mapping on both amount layouts; **day-first dates** (`04/03/2026` → 4 March, not 3 April); **Indian number parse** (`4,80,000.00` → `480000`); direction → sign.
- `test_validate.py`: opening balance computed *before* the first txn; reconciliation passes on clean fixtures and **fails (with warning)** on a corrupted one; per-row balance break detection; dedupe.
- `test_aggregate.py`: totals, category rollups, % — hand-checked with `Decimal`.
- `test_categorize.py`: identical descriptions get identical labels; the LLM is called once (mock asserts call count) over deduped uniques.
- `test_review.py`: the selection rule picks the expected high-value/ambiguous rows; questions populated.
- `test_render.py`: reload the produced `.xlsx`, assert the three sheet names and key cells; run `recalc.py` and assert `total_errors == 0`; assert formula results equal `aggregate.py`'s values.

## 14. Definition of done

- [ ] From the IDBI `.xls`, produces a 3-sheet workbook matching the reference (§3.2), with **dates correct (day-first)** and **reconciled** totals.
- [ ] Works on a **digital PDF** (different bank) → the same workbook structure.
- [ ] Works on a **different bank's Excel** with separate debit/credit columns (header auto-detected; no code change).
- [ ] A **scanned PDF** is rejected at ingest with a clear error.
- [ ] `Category Summary` and the totals use **live `SUMIFS`/`COUNTIFS` formulas**, and `recalc.py` reports **zero** formula errors; formula results match the Python aggregates.
- [ ] **`Review with Client`** is populated with AI-written clarification questions, sorted by amount desc, with an empty `Client Response` column.
- [ ] Categories are **AI-assigned each run** (no fixed list), in the sample's accounting style.
- [ ] Output workbook shows full account/holder (matches sample); **logs** mask the account number and never print raw statement text at INFO.
- [ ] Per-run **cost is logged** from real token usage; caching active; `--batch` works.
- [ ] Tests (incl. multi-bank Excel, PDF, credit-card) pass with the LLM mocked.
- [ ] README documents setup, usage, the cost model, the Excel-and-digital-PDF scope, and the India/INR assumptions.

## 15. Cost expectation

- **Excel input** (this user's main case): extraction is free (pandas), so the only spend is one categorization call over **deduped** descriptions plus one review-questions call — a few thousand tokens on Haiku, i.e. well under a cent per statement.
- **PDF input**: adds the chunked extraction calls (a few thousand input+output tokens per page-group on Haiku). Still cents, not dollars.
- Sending page images to a large model would cost ~40–50× more and be less accurate on dense tables — which is why Excel is parsed directly and PDFs are read as text.
