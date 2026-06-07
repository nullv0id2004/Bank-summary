# Test fixtures

Drop a few **real** sample statements here to exercise the multi-format paths end
to end (they are git-ignored — never commit real financial documents):

- the **IDBI `.xls`** net-banking export (the reference input)
- at least one **other bank's Excel** with **separate debit/credit columns**
- one **digital PDF** statement
- one **credit-card** statement

`tests/test_fixtures.py` auto-discovers any `*.xls` / `*.xlsx` / `*.pdf` here and
runs intake against them (Excel extraction is deterministic and fully checked;
PDFs are checked for a valid text layer). The full pipeline with the LLM mocked is
covered by `tests/test_pipeline.py`. The deterministic unit tests need no fixtures.
