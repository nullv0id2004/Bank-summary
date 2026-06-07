"""End-to-end Excel pipeline with the LLM mocked (extraction is deterministic)."""

from datetime import date

import pytest
from openpyxl import Workbook

from config import DEFAULT_MODEL
from src import pipeline


class FakeLLM:
    """Excel path uses the model only for categorize + review questions."""

    def run_tool_requests(self, model, reqs):
        out = []
        for r in reqs:
            name = r.tool["name"]
            if name == "categorize":
                descs = [l.split("\t")[0] for l in r.user_text.splitlines()[1:] if l.strip()]
                out.append({"assignments": {d: "Test Category" for d in descs}})
            elif name == "review_questions":
                items = [{"srl": int(l.split("\t")[0]), "question": "Q?"}
                         for l in r.user_text.splitlines() if l.split("\t")[0].isdigit()]
                out.append({"items": items})
            else:
                out.append(None)
        return out

    def call_tool(self, model, req):
        return None


def _write_idbi(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "OpTransactionHistoryUX5_XLS"
    ws.cell(1, 1, "Account Statement for 1234567890123456")
    ws.cell(3, 1, "Account Id 1234567890123456: TEST USER")
    header = ["Srl", "Txn Date", "Value Date", "Description", "Cheque No",
              "CR/DR", "CCY", "Amount (INR)", "Balance (INR)"]
    for i, h in enumerate(header):
        ws.cell(5, 3 + i, h)
    # Newest-first, like the real export.
    rows = [
        [1, "03/01/2026 10:00:00", "03/01/2026", "IMPS/00009999/SELF", "", "Cr.", "INR", "50,000.00", "60,800.00"],
        [2, "02/01/2026 09:00:00", "02/01/2026", "SMS CHARGE", "", "Dr.", "INR", "200.00", "10,800.00"],
        [3, "01/01/2026 08:00:00", "01/01/2026", "SALARY", "", "Cr.", "INR", "1,000.00", "11,000.00"],
    ]
    for r, data in enumerate(rows, start=6):
        for i, v in enumerate(data):
            ws.cell(r, 3 + i, v)
    wb.save(path)


def test_excel_pipeline_reconciles_and_categorizes(tmp_path):
    p = tmp_path / "idbi.xlsx"
    _write_idbi(str(p))
    ps, summary, review_items = pipeline.process(str(p), client=FakeLLM(), model=DEFAULT_MODEL)

    assert ps.reconciled is True
    assert len(ps.transactions) == 3
    # Ascending order + day-first dates.
    assert ps.transactions[0].txn_date == date(2026, 1, 1)
    assert ps.metadata.period_start == date(2026, 1, 1)
    assert all(t.category == "Test Category" for t in ps.transactions)
    # The ₹50,000 transfer is flagged for review.
    assert any(i.amount_abs == ps.transactions[-1].amount_abs for i in review_items)
    assert summary.total_credits == ps.metadata.closing_balance - ps.metadata.opening_balance + summary.total_debits
