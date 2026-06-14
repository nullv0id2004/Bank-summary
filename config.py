"""Central configuration: models, locale, thresholds, header tokens, pricing, styling.

Model IDs and pricing verified against the live Anthropic docs at build time
(Haiku 4.5 / Sonnet 4.6). Re-verify if they drift.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

# Load .env now so provider/model selection below sees it (config is imported
# before main.py's own load_dotenv runs).
load_dotenv()

# --- Provider ---------------------------------------------------------------
# "anthropic" (default) or "gemini" (Google's free tier — testing only; the free
# tier may train on inputs, so don't send real client PII to it).
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "anthropic").strip().lower()

# --- Models -----------------------------------------------------------------
DEFAULT_MODEL = "claude-haiku-4-5"      # workhorse
ESCALATION_MODEL = "claude-sonnet-4-6"  # only on a PDF reconciliation failure

# Per-job model selection (best value): the quality-sensitive fuzzy jobs run on
# Sonnet; PDF extraction (output-token-heavy) runs on cheap Haiku. On the Excel
# path the Sonnet upgrade costs ~2-3¢/statement total. A CLI --model overrides
# all of these. Extraction still auto-escalates to ESCALATION_MODEL on a PDF
# reconciliation failure.
EXTRACT_MODEL = DEFAULT_MODEL           # PDF extraction, metadata, Excel layout fallback
CATEGORIZE_MODEL = DEFAULT_MODEL        # accounting-style category labels (Haiku for cost/speed)
REVIEW_MODEL = ESCALATION_MODEL         # clarification questions

MODEL_PRICING_KEY = {
    DEFAULT_MODEL: "haiku",
    ESCALATION_MODEL: "sonnet",
}

# Gemini override: one free flash model for every job.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
if LLM_PROVIDER == "gemini":
    DEFAULT_MODEL = ESCALATION_MODEL = GEMINI_MODEL
    EXTRACT_MODEL = CATEGORIZE_MODEL = REVIEW_MODEL = GEMINI_MODEL

# --- Locale (India / INR) ---------------------------------------------------
CURRENCY = "INR"
CURRENCY_SYMBOL = "₹"
DATE_ORDER = "dayfirst"                  # India default; override per bank if needed

# --- Thresholds -------------------------------------------------------------
TEXT_LAYER_MIN_CHARS = 100              # PDF: below this avg/page -> reject as scanned
TEXT_LAYER_PROBE_PAGES = 3
EXTRACTION_PAGE_CHUNK_SIZE = 2          # PDF extraction chunking (output-token bound).
# Dense UPI statements run ~25-40 txns/page with long reference strings; at ~70 output
# tokens/row a chunk must stay well under MAX_EXTRACTION_OUTPUT_TOKENS. 2 pages keeps a
# comfortable margin so chunks rarely truncate (a truncated chunk wastes its full output
# budget). pdf_extract still splits-and-retries any chunk that truncates anyway.
METADATA_PAGES = 2                      # leading PDF pages sent for metadata
MAX_EXTRACTION_OUTPUT_TOKENS = 8000
RECON_TOLERANCE = "0.05"               # Decimal
REVIEW_VALUE_THRESHOLD = "10000"      # Decimal; flag txns at/above this (₹)

# --- Excel header detection / column mapping --------------------------------
HEADER_TOKENS = [
    "date", "txn date", "value date", "transaction date", "description",
    "particulars", "narration", "cheque", "chq", "cr/dr", "dr/cr", "type",
    "withdrawal", "deposit", "debit", "credit", "amount", "balance", "srl",
]
# How many leading rows to scan for the header.
HEADER_SCAN_ROWS = 25
# Below this header-match score, fall back to the LLM layout mapper.
HEADER_MIN_SCORE = 3

# --- Review flagging --------------------------------------------------------
AMBIGUITY_PATTERNS = [
    "ATOM", "BILLDESK", "PAYU", "RAZORPAY", "CCAVENUE", "CASH RECEIPT",
    "CASH DEPOSIT", "ACHECS", "CBDT", "NAGAR NIGAM", "JAL NIGAM",
    "IMPS", "NEFT",
]   # combined with value + self-transfer heuristics in review.py

# --- Pricing (per million tokens; verify against current docs) ---------------
PRICING = {
    "haiku":  {"input": 1.00, "output": 5.00},
    "sonnet": {"input": 3.00, "output": 15.00},
    "gemini": {"input": 0.00, "output": 0.00},   # free tier
}
CACHE_WRITE_MULTIPLIER = 1.25
CACHE_READ_MULTIPLIER = 0.10
BATCH_DISCOUNT = 0.50

# --- Output styling (workbook) ----------------------------------------------
FONT = "Arial"
HEADER_FILL = "1F4E79"      # dark blue table/section header (matches the reference)
HEADER_FONT_COLOR = "FFFFFF"
TITLE_SIZE = 14
MONEY_FORMAT = "#,##0.00"
DATE_FORMAT = "DD/MM/YYYY"
PERCENT_FORMAT = "0.0%"
