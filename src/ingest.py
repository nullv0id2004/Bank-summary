"""Routing + light discovery: dispatch by file type, verify a PDF text layer,
and pull account holder / number / bank hint from the preamble.

Privacy: the *output workbook* is intentionally NOT masked (it's the client's own
statement, prepared for their accountant — matching the reference). Masking
applies only to **logs** via ``mask_for_log`` — the full account number and raw
statement text are never logged at INFO.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass

import pdfplumber
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError

from config import TEXT_LAYER_MIN_CHARS, TEXT_LAYER_PROBE_PAGES
from src import excel_extract

log = logging.getLogger(__name__)

PDF_EXTENSIONS = (".pdf",)
EXCEL_EXTENSIONS = (".xlsx", ".xlsm", ".xls")
SUPPORTED_EXTENSIONS = PDF_EXTENSIONS + EXCEL_EXTENSIONS

# token -> display name, matched against filename + preamble text.
BANK_NAMES = {
    "IDBI": "IDBI Bank", "SBI": "State Bank of India", "HDFC": "HDFC Bank",
    "ICICI": "ICICI Bank", "AXIS": "Axis Bank", "KOTAK": "Kotak Mahindra Bank",
    "PNB": "Punjab National Bank", "BARODA": "Bank of Baroda", "CANARA": "Canara Bank",
    "YES": "Yes Bank", "INDUSIND": "IndusInd Bank", "UNION": "Union Bank of India",
    "IDFC": "IDFC First Bank", "FEDERAL": "Federal Bank",
}

_ACCT_PATTERNS = [
    re.compile(r"Account\s*Id\s+(\d+)\s*:\s*([^\n]+)", re.I),
    re.compile(r"Account\s*(?:No|Number)\.?\s*[:#]?\s*(\d[\d ]{5,})", re.I),
    re.compile(r"Account\s*Statement\s*for\s+(\d+)", re.I),
]


class IngestError(Exception):
    """Actionable ingest failure."""


class ScannedPDFError(IngestError):
    """PDF has no usable text layer (scanned/image-only)."""


class EncryptedPDFError(IngestError):
    """PDF is locked and no/incorrect password was supplied."""


@dataclass
class SourceDoc:
    path: str
    kind: str                       # "excel" | "pdf"
    bank_name: str | None = None
    account_holder: str | None = None
    account_no: str | None = None
    password: str | None = None
    page_count: int | None = None


def mask_for_log(text: str) -> str:
    """Mask long digit runs for safe logging (keep last 4)."""
    if not text:
        return text
    return re.sub(r"\d{4,}", lambda m: "*" * (len(m.group()) - 4) + m.group()[-4:], text)


# The bank identifies itself in the leading header ("ICICI BANK LIMITED"); the
# transaction rows below can carry counterparty bank codes (IFSC/NEFT refs like
# "NEFT-HDFCN5...") that must not be mistaken for the statement's own bank.
BANK_HEADER_LINES = 15


def _bank_from(text: str) -> str | None:
    header = "\n".join((text or "").upper().splitlines()[:BANK_HEADER_LINES])
    for token, display in BANK_NAMES.items():
        # Word-boundary match: a token embedded in a reference code
        # ("HDFCN52025..." / "HDFC0001234") has no boundary, so it won't match.
        if re.search(rf"\b{re.escape(token)}\b", header):
            return display
    return None


def _account_from(text: str) -> tuple[str | None, str | None]:
    """Return (account_no, account_holder) from preamble/first-page text."""
    holder = None
    account_no = None
    m = _ACCT_PATTERNS[0].search(text)
    if m:
        account_no = m.group(1).strip()
        holder = re.sub(r"\s{2,}", " ", m.group(2)).strip() or None
    if account_no is None:
        for pat in _ACCT_PATTERNS[1:]:
            m = pat.search(text)
            if m:
                account_no = re.sub(r"\s+", "", m.group(1))
                break
    if holder is None:
        m = re.search(r"(?:Account\s*Holder|Name)\s*[:#]?\s*([A-Z][A-Za-z .]{2,})", text)
        if m:
            holder = m.group(1).strip()
    return account_no, holder


def load(path: str, password: str | None = None) -> SourceDoc:
    """Route the file, discover account/bank info, and validate (PDF text layer)."""
    if not os.path.exists(path):
        raise IngestError(f"File not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext in EXCEL_EXTENSIONS:
        return _load_excel(path)
    if ext in PDF_EXTENSIONS:
        return _load_pdf(path, password)
    raise IngestError(
        f"Unsupported file type '{ext}'. Supported: {', '.join(SUPPORTED_EXTENSIONS)}."
    )


def _load_excel(path: str) -> SourceDoc:
    try:
        sheet_name, rows, n_sheets = excel_extract.load_raw(path)
    except Exception as exc:
        raise IngestError(f"Could not read spreadsheet {path}: {exc}") from exc
    if not rows:
        raise IngestError(f"{path} has no data.")

    preamble = "\n".join(
        " ".join(c for c in row[:12] if c) for row in rows[:8]
    )
    account_no, holder = _account_from(preamble)
    bank = _bank_from(preamble) or _bank_from(os.path.basename(path))
    log.info("Excel intake: sheet=%s bank=%s acct=%s holder=%s",
             sheet_name, bank, mask_for_log(account_no or ""), holder)
    return SourceDoc(
        path=path, kind="excel", bank_name=bank, account_holder=holder,
        account_no=account_no, page_count=n_sheets,
    )


def _load_pdf(path: str, password: str | None) -> SourceDoc:
    reader = PdfReader(path)
    if reader.is_encrypted:
        if not password:
            raise EncryptedPDFError(f"{path} is password protected. Re-run with --password.")
        try:
            if reader.decrypt(password) == 0:
                raise EncryptedPDFError("Incorrect password for the PDF.")
        except FileNotDecryptedError as exc:
            raise EncryptedPDFError("Incorrect password for the PDF.") from exc

    page_count = len(reader.pages)
    first_text = ""
    total = 0
    probed = 0
    with pdfplumber.open(path, password=password) as pdf:
        for i, page in enumerate(pdf.pages):
            if i >= TEXT_LAYER_PROBE_PAGES:
                break
            t = page.extract_text() or ""
            if i == 0:
                first_text = t
            total += len(t.strip())
            probed += 1
    avg = total / probed if probed else 0
    if avg < TEXT_LAYER_MIN_CHARS:
        raise ScannedPDFError(
            "This looks like a scanned PDF; only digital PDFs with a text layer "
            f"are supported (~{avg:.0f} chars/page over {probed} page(s)). OCR is out of scope."
        )

    account_no, holder = _account_from(first_text)
    bank = _bank_from(first_text) or _bank_from(os.path.basename(path))
    log.info("PDF intake: %d pages, bank=%s acct=%s", page_count, bank,
             mask_for_log(account_no or ""))
    return SourceDoc(
        path=path, kind="pdf", bank_name=bank, account_holder=holder,
        account_no=account_no, password=password, page_count=page_count,
    )
