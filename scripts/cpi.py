#!/usr/bin/env python3
"""California consumer prices by state fiscal year, for the inflation-adjusted charts.

Reads the Department of Finance's workbook of CPI-U fiscal-year averages
(CPI-All-Item-FY.xlsx; California is a population-weighted average of the
BLS local-area indexes) and writes data/cpi.json with the California column.

Usage:  python scripts/cpi.py            (download from the Department of Finance)
        python scripts/cpi.py FILE.xlsx  (use a saved copy)
Only the Python standard library is used. Failures leave the old file alone.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xlsx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "cpi.json"
URL = "https://dof.ca.gov/media/docs/forecasting/economics/economic-indicators/inflation/CPI-All-Item-FY.xlsx"
PAGE = "https://dof.ca.gov/Forecasting/Economics/economic-indicators/inflation/"
USER_AGENT = "ca-money-pipeline (+https://github.com/kogason2010/ca-money)"
FIRST_YEAR = 2010


def read_sheet(data: bytes) -> list[list[str]]:
    return xlsx.read_sheet(data, 0)


col_index, col_name = xlsx.col_index, xlsx.col_name


def parse(rows: list[list[str]]) -> dict:
    header_at = next(i for i, r in enumerate(rows) if r and r[0].strip().lower() == "fiscal year")
    header = [h.strip().upper() for h in rows[header_at]]
    ca = header.index("CALIFORNIA")  # the index column, not "CALIFORNIA % CHANGE"
    values, forecasts, updated = {}, [], ""
    for r in rows[header_at + 1:]:
        label = (r[0] if r else "").strip()
        m = re.fullmatch(r"(\d{4})-(\d{2})", label)
        if m and len(r) > ca:
            try:
                v = float(r[ca])
            except ValueError:
                continue
            if int(m.group(1)) >= FIRST_YEAR:
                values[label] = round(v, 3)
        elif re.match(r"\d{4}-\d{2}\s*f/", label):
            forecasts.append(label[:7])  # forecasts are never used to adjust amounts
        elif label.lower().startswith("updated:"):
            updated = label.split(":", 1)[1].strip().rstrip(".")
    if len(values) < 10:
        raise ValueError(f"only {len(values)} California fiscal-year values found")
    return {"california": dict(sorted(values.items())), "forecastYears": forecasts, "workbookUpdated": updated}


def build(data: bytes, file_updated: str = "") -> dict:
    parsed = parse(read_sheet(data))
    return {
        "source": "California Department of Finance, California Consumer Price Index (CPI-U), state fiscal-year averages",
        "url": PAGE,
        "file": URL,
        "fileUpdated": file_updated,
        "base": "1982-84 = 100",
        "retrieved": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        **parsed,
    }


def unchanged(doc: dict, path: Path = OUT) -> bool:
    try:
        old = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    strip = lambda d: {k: v for k, v in d.items() if k != "retrieved"}
    return strip(old) == strip(doc)


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    try:
        if argv:
            data, updated = Path(argv[0]).read_bytes(), (argv[1] if len(argv) > 1 else "")
        else:
            req = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data, updated = resp.read(), resp.headers.get("Last-Modified", "")
        doc = build(data, updated)
        if unchanged(doc):
            print(f"cpi: unchanged ({len(doc['california'])} years)", file=sys.stderr)
            return
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
        print(f"cpi: {len(doc['california'])} years, latest {max(doc['california'])}", file=sys.stderr)
    except Exception as exc:
        print(f"warning: CPI not refreshed: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
