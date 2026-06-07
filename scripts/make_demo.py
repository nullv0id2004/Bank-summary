"""Generate a synthetic IDBI-style .xlsx statement (fake data, no real PII).

Use this to test the tool — especially the Gemini free-tier backend — without
sending a real client's statement to a third-party free tier.

    python scripts/make_demo.py            # writes samples/demo_statement.xlsx
    python scripts/make_demo.py PATH.xlsx
"""

from __future__ import annotations

import os
import sys

from openpyxl import Workbook

# (txn_date, value_date, description, cheque_no, cr_dr, amount)
_ROWS = [
    ("05/04/2025 10:15:00", "05/04/2025", "OPENING NEFT FROM EMPLOYER PVT LTD", "", "Cr.", "85,000.00"),
    ("07/04/2025 11:00:00", "07/04/2025", "UPI/400111/RAHUL VERMA", "", "Cr.", "2,500.00"),
    ("09/04/2025 09:30:00", "09/04/2025", "SMS_CHARGE_FOR_JAN25_TO_MAR25", "", "Dr.", "5.90"),
    ("12/04/2025 14:20:00", "12/04/2025", "IPAY/ESHP/BILLDESK/55021/ELECTRICITY", "", "Dr.", "3,200.00"),
    ("15/04/2025 16:45:00", "15/04/2025", "ATM CASH WITHDRAWAL MG ROAD", "", "Dr.", "10,000.00"),
    ("20/04/2025 08:05:00", "20/04/2025", "IOCL LPG SUBSIDY-CREDIT", "", "Cr.", "303.00"),
    ("25/04/2025 13:10:00", "25/04/2025", "NAGAR NIGAM PROPERTY TAX", "112233", "Dr.", "8,500.00"),
    ("28/04/2025 17:30:00", "28/04/2025", "IMPS/500999/SELF/INVESTMENT ACCT", "", "Dr.", "25,000.00"),
    ("28/04/2025 17:31:00", "28/04/2025", "CHRG/IMPS/500999/SELF", "", "Dr.", "11.80"),
    ("30/04/2025 10:00:00", "30/04/2025", "Int.:01-01-2025 To 31-03-2025", "", "Cr.", "412.00"),
]


def _balances(rows):
    """Compute a consistent running balance (newest-first, like a real export)."""
    # Build oldest-first signed deltas, walk a running balance, then reverse.
    opening = 50000.0
    bal = opening
    out = []
    for d in rows:
        amt = float(d[5].replace(",", ""))
        bal += amt if d[4] == "Cr." else -amt
        out.append(round(bal, 2))
    return out


def make(path: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "OpTransactionHistoryUX5_XLS"
    ws.cell(1, 1, "Account Statement for 9876543210001234")
    ws.cell(3, 1, "Account Id 9876543210001234: DEMO CUSTOMER")
    ws.cell(4, 1, "Transaction Date From : 01/04/2025 to : 30/04/2025")
    header = ["Srl", "Txn Date", "Value Date", "Description", "Cheque No",
              "CR/DR", "CCY", "Amount (INR)", "Balance (INR)"]
    for i, h in enumerate(header):
        ws.cell(5, 3 + i, h)

    balances = _balances(_ROWS)
    # Write newest-first (reverse), to mimic a real IDBI export.
    seq = list(enumerate(_ROWS))[::-1]
    for r, (idx, d) in enumerate(seq, start=6):
        srl = len(_ROWS) - idx
        # d = (txn_date, value_date, description, cheque_no, cr_dr, amount)
        cells = [srl, d[0], d[1], d[2], d[3], d[4], "INR", d[5], f"{balances[idx]:,.2f}"]
        for i, v in enumerate(cells):
            ws.cell(r, 3 + i, v)

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    wb.save(path)
    print(f"Wrote {path}")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "samples/demo_statement.xlsx"
    make(out)
