"""Review selection rule (high-value / pattern / ref-sharing) + question wiring."""

from datetime import date
from decimal import Decimal

from src import review
from src.schemas import ParsedStatement, StatementMetadata, Transaction


def txn(srl, desc, cr_dr, amount):
    amt = Decimal(str(amount))
    return Transaction(
        srl=srl,
        txn_date=date(2026, 1, srl),
        description=desc,
        cr_dr=cr_dr,
        amount_signed=amt if cr_dr == "Cr." else -amt,
        amount_abs=amt,
        category="X",
    )


def _ps():
    txns = [
        txn(1, "IMPS/00008426/MMTA/IDFB/XX8984/No Rem", "Dr.", 50000),        # high-value
        txn(2, "CHRG/IMPS/00008426/MMTA/IDFB/XX8984/No Rem", "Dr.", "11.80"),  # ref-share
        txn(3, "UPI/00000199/CHANDARA KUMAR SHARMA", "Cr.", 500),              # not flagged
        txn(4, "IPAY/ESHP/ATOM", "Dr.", 299),                                  # pattern (ATOM)
        txn(5, "SMS_CHARGE_FOR_JUL", "Dr.", "2.07"),                           # not flagged
    ]
    return ParsedStatement(metadata=StatementMetadata(), transactions=txns)


def test_selection_rule():
    flagged = {t.srl for t in review.select(_ps())}
    assert flagged == {1, 2, 4}


class FakeClient:
    def run_tool_requests(self, model, reqs):
        items = []
        for line in reqs[0].user_text.splitlines():
            parts = line.split("\t")
            if parts and parts[0].isdigit():
                items.append({"srl": int(parts[0]), "question": "Q?"})
        return [{"items": items}]


def test_build_questions_sorted_by_amount():
    items = review.build(_ps(), FakeClient(), "model")
    assert [i.srl for i in items] == [1, 4, 2]      # 50000 > 299 > 11.80
    assert all(i.question == "Q?" for i in items)
