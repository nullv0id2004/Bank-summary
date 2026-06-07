"""Routing, scanned-PDF rejection, bank/account discovery, log masking."""

import pytest

from src import ingest


def test_scanned_pdf_rejected(tmp_path):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)  # valid PDF, zero text
    path = tmp_path / "scanned.pdf"
    with open(path, "wb") as f:
        writer.write(f)
    with pytest.raises(ingest.ScannedPDFError):
        ingest.load(str(path))


def test_unsupported_extension(tmp_path):
    p = tmp_path / "x.txt"
    p.write_text("hello")
    with pytest.raises(ingest.IngestError):
        ingest.load(str(p))


def test_mask_for_log_keeps_last_four():
    masked = ingest.mask_for_log("Account 1234567890123456 ref 8426")
    assert "1234567890123456" not in masked
    assert "3456" in masked


def test_bank_and_account_discovery():
    assert ingest._bank_from("IDBI BANK SUMMARY") == "IDBI Bank"
    assert ingest._bank_from("nothing here") is None
    acct, holder = ingest._account_from("Account Id 1234567890: MAMTA SHARMA")
    assert acct == "1234567890"
    assert holder == "MAMTA SHARMA"
