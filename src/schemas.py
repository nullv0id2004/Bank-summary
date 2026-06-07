"""Canonical schema + forced-tool input schemas.

Both front-ends (deterministic Excel adapter, LLM PDF adapter) produce the SAME
canonical schema, so every stage after extraction is shared and format-agnostic.
Money is always ``Decimal`` — never float.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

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
    account_no: str | None = None            # full in workbook; masked in logs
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


# --------------------------------------------------------------------------- #
# Forced-tool input schemas
# --------------------------------------------------------------------------- #

EXTRACT_TRANSACTIONS_TOOL = {
    "name": "extract_transactions",
    "description": (
        "Return every transaction row from the supplied bank-statement text, "
        "normalized. Use ONLY this tool to return data."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "transactions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "srl": {"type": ["integer", "null"]},
                        "txn_date": {"type": "string", "description": "ISO YYYY-MM-DD"},
                        "value_date": {"type": ["string", "null"], "description": "ISO YYYY-MM-DD"},
                        "description": {"type": "string"},
                        "cheque_no": {"type": ["string", "null"]},
                        "cr_dr": {"type": "string", "enum": ["Cr.", "Dr."],
                                  "description": "Cr. for inflow/credit, Dr. for outflow/debit"},
                        "amount": {"type": "number",
                                   "description": "Positive magnitude (direction is in cr_dr)"},
                        "balance": {"type": ["number", "null"],
                                    "description": "Running balance if shown"},
                    },
                    "required": ["txn_date", "description", "cr_dr", "amount"],
                },
            }
        },
        "required": ["transactions"],
    },
}

EXTRACT_METADATA_TOOL = {
    "name": "extract_metadata",
    "description": (
        "Return statement-level metadata for this bank statement. Use ONLY this "
        "tool. Use null for any field genuinely absent."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "bank_name": {"type": ["string", "null"]},
            "account_holder": {"type": ["string", "null"]},
            "account_no": {"type": ["string", "null"]},
            "currency": {"type": "string", "description": "ISO 4217, default INR"},
            "opening_balance": {"type": ["number", "null"]},
            "closing_balance": {"type": ["number", "null"]},
        },
        "required": ["currency"],
    },
}

MAP_COLUMNS_TOOL = {
    "name": "map_columns",
    "description": (
        "Identify the header row and map spreadsheet columns to canonical roles. "
        "Use ONLY this tool. Column indices are 0-based."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "header_row_index": {"type": "integer", "description": "0-based row index of the header"},
            "column_roles": {
                "type": "object",
                "description": (
                    "Map of role -> 0-based column index. Roles: srl, txn_date, "
                    "value_date, description, cheque_no, cr_dr, amount, debit, "
                    "credit, balance, remarks. Include only roles that exist."
                ),
                "additionalProperties": {"type": "integer"},
            },
        },
        "required": ["header_row_index", "column_roles"],
    },
}

CATEGORIZE_TOOL = {
    "name": "categorize",
    "description": (
        "Assign one specific accounting-style category label to each transaction "
        "description. Use ONLY this tool to return data."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "assignments": {
                "type": "object",
                "description": "Map of transaction description -> category label.",
                "additionalProperties": {"type": "string"},
            }
        },
        "required": ["assignments"],
    },
}

REVIEW_QUESTIONS_TOOL = {
    "name": "review_questions",
    "description": (
        "Write one short clarification question per flagged transaction. Use ONLY "
        "this tool to return data."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "srl": {"type": "integer"},
                        "question": {"type": "string"},
                    },
                    "required": ["srl", "question"],
                },
            }
        },
        "required": ["items"],
    },
}
