"""Evaluate workbook formulas with headless LibreOffice and report errors.

openpyxl writes formulas but never evaluates them. This vendored recalc step
opens the workbook in a private LibreOffice profile configured to recalculate
OOXML on load, rewrites it with computed values, and scans for any formula
errors. Self-contained — no /mnt/skills dependency.

CLI: ``python -m src.recalc output.xlsx`` -> prints JSON {status, total_errors}.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile

from openpyxl import load_workbook

log = logging.getLogger(__name__)

_ERROR_TOKENS = ("#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NULL!", "#NUM!", "#N/A", "Err:")

# Force "Always recalculate" on load for both OOXML and ODF.
_REG_XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
 <item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
 <item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


def _soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _scan_errors(path: str) -> list[str]:
    wb = load_workbook(path, data_only=True)
    errors = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and any(tok in v for tok in _ERROR_TOKENS):
                    errors.append(f"{ws.title}!{cell.coordinate}={v}")
    wb.close()
    return errors


def recalc(path: str) -> dict:
    """Recalculate ``path`` in place via LibreOffice; return a status dict."""
    soffice = _soffice()
    if not soffice:
        return {"status": "skipped", "reason": "LibreOffice not found", "total_errors": 0}

    profile = tempfile.mkdtemp(prefix="lo_profile_")
    outdir = tempfile.mkdtemp(prefix="lo_out_")
    user_dir = os.path.join(profile, "user")
    os.makedirs(user_dir, exist_ok=True)
    with open(os.path.join(user_dir, "registrymodifications.xcu"), "w", encoding="utf-8") as f:
        f.write(_REG_XCU)
    try:
        subprocess.run(
            [soffice, "--headless", "--nologo", "--nofirststartwizard",
             f"-env:UserInstallation=file://{profile}",
             "--convert-to", "xlsx", "--outdir", outdir, path],
            check=True, capture_output=True, timeout=180,
        )
        base = os.path.splitext(os.path.basename(path))[0] + ".xlsx"
        produced = os.path.join(outdir, base)
        if not os.path.exists(produced):
            return {"status": "error", "reason": "conversion produced no file", "total_errors": 1}
        errors = _scan_errors(produced)
        shutil.copyfile(produced, path)   # deliver the recalculated workbook
        return {
            "status": "success" if not errors else "error",
            "total_errors": len(errors),
            "errors": errors[:20],
        }
    except subprocess.CalledProcessError as exc:
        return {"status": "error",
                "reason": (exc.stderr or b"").decode(errors="ignore")[:200],
                "total_errors": 1}
    except subprocess.TimeoutExpired:
        return {"status": "error", "reason": "LibreOffice timed out", "total_errors": 1}
    finally:
        shutil.rmtree(profile, ignore_errors=True)
        shutil.rmtree(outdir, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(json.dumps({"status": "error", "reason": "usage: recalc.py <file.xlsx>"}))
        sys.exit(2)
    result = recalc(sys.argv[1])
    print(json.dumps(result))
    sys.exit(0 if result.get("status") in ("success", "skipped") else 1)
