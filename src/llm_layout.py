"""LLM fallback for unrecognized Excel layouts (one small, cheap call).

Only fires when the deterministic header detection / column mapping in
excel_extract is not confident. Returns a header row index + column→role map,
after which excel_extract re-parses deterministically.
"""

from __future__ import annotations

import logging

from src.llm_client import LLMClient, ToolRequest, load_prompt
from src.schemas import MAP_COLUMNS_TOOL

log = logging.getLogger(__name__)

_VALID_ROLES = {
    "srl", "txn_date", "value_date", "description", "cheque_no", "cr_dr",
    "amount", "debit", "credit", "balance", "remarks",
}


def map_columns(
    client: LLMClient, model: str, rows: list[list[str]], n_rows: int = 30
) -> tuple[int, dict[str, int]] | None:
    tsv = "\n".join(
        "\t".join(str(c) for c in row[:15]) for row in rows[:n_rows]
    )
    req = ToolRequest(
        custom_id="map_columns",
        system=load_prompt("map_columns"),
        user_text=(
            "First rows of the spreadsheet as TSV (row and column indices are "
            f"0-based):\n\n{tsv}"
        ),
        tool=MAP_COLUMNS_TOOL,
        max_tokens=1024,
    )
    result = client.run_tool_requests(model, [req])[0]
    if not result:
        return None
    try:
        header_idx = int(result["header_row_index"])
    except (KeyError, TypeError, ValueError):
        return None
    roles: dict[str, int] = {}
    for role, idx in (result.get("column_roles") or {}).items():
        if role in _VALID_ROLES:
            try:
                roles[role] = int(idx)
            except (TypeError, ValueError):
                continue
    if "txn_date" not in roles or not ("amount" in roles or ("debit" in roles and "credit" in roles)):
        log.warning("LLM mapping missing required roles: %s", sorted(roles))
        return None
    return header_idx, roles
