"""Fresh categorization: dedupe descriptions, single call, consistent labels."""

from datetime import date
from decimal import Decimal

from src import categorize
from src.schemas import Transaction


def txn(desc, amount=-5):
    amt = Decimal(str(abs(amount)))
    return Transaction(
        txn_date=date(2026, 1, 1),
        description=desc,
        cr_dr="Cr." if amount > 0 else "Dr.",
        amount_signed=Decimal(str(amount)),
        amount_abs=amt,
    )


class FakeClient:
    def __init__(self):
        self.calls = 0

    def run_tool_requests(self, model, reqs):
        self.calls += 1
        descs = [line.split("\t")[0]
                 for line in reqs[0].user_text.splitlines()[1:] if line.strip()]
        return [{"assignments": {d: f"Cat:{d}" for d in descs}}]


def test_dedup_descriptions_single_call_consistent_labels():
    client = FakeClient()
    txns = [txn("UPI X"), txn("UPI X"), txn("SMS CHARGE")]
    mapping = categorize.categorize(txns, client, "model")
    assert client.calls == 1                       # 2 uniques, one call
    assert mapping["UPI X"] == "Cat:UPI X"
    # Identical descriptions get identical labels.
    upi = [t.category for t in txns if t.description == "UPI X"]
    assert upi == ["Cat:UPI X", "Cat:UPI X"]
    assert txns[2].category == "Cat:SMS CHARGE"


def test_missing_assignment_falls_back():
    class Empty:
        calls = 0
        def run_tool_requests(self, model, reqs):
            return [{"assignments": {}}]
    txns = [txn("MYSTERY")]
    categorize.categorize(txns, Empty(), "model")
    assert txns[0].category == "Uncategorized"
