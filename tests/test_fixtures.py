"""If real statements are dropped into tests/fixtures/, exercise intake on them
without spending tokens (Excel extraction is deterministic; PDFs are only
checked for a valid text layer here)."""

import glob
import os

import pytest

from src import excel_extract, ingest

FIXTURE_DIR = os.path.dirname(__file__) + "/fixtures"
_FIXTURES = sorted(
    glob.glob(os.path.join(FIXTURE_DIR, "*.xls"))
    + glob.glob(os.path.join(FIXTURE_DIR, "*.xlsx"))
    + glob.glob(os.path.join(FIXTURE_DIR, "*.pdf"))
)


@pytest.mark.parametrize("fixture", _FIXTURES)
def test_fixture_intake(fixture):
    source = ingest.load(fixture)
    if source.kind == "excel":
        txns, meta = excel_extract.extract(source, client=None)
        assert txns, f"no transactions parsed from {fixture}"
    # PDF intake passing the text-layer check is sufficient here (extraction
    # needs the LLM and is covered by the mocked pipeline test).
