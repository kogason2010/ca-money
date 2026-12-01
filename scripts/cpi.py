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

import io
import json
import re
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "cpi.json"
URL = "https://dof.ca.gov/media/docs/forecasting/economics/economic-indicators/inflation/CPI-All-Item-FY.xlsx"
PAGE = "https://dof.ca.gov/Forecasting/Economics/economic-indicators/inflation/"
USER_AGENT = "ca-money-pipeline (+https://github.com/kogason2010/ca-money)"
FIRST_YEAR = 2010
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def read_sheet(data: bytes) -> list[list[str]]:
    """The first worksheet as rows of strings (shared strings resolved)."""
    z = zipfile.ZipFile(io.BytesIO(data))
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            strings.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    rows = []
    for row in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(f"{{{NS['m']}}}row"):
        cells = {}
        for c in row.findall("m:c", NS):
            col = re.match(r"[A-Z]+", c.get("r")).group(0)
            v = c.find("m:v", NS)
            val = v.text if v is not None else ""
            if c.get("t") == "s" and val:
                val = strings[int(val)]
            elif c.get("t") == "inlineStr":
                val = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
            cells[col] = val
        if cells:
            width = max(col_index(k) for k in cells) + 1
            rows.append([cells.get(col_name(i), "") for i in range(width)])
    return rows


def col_index(name: str) -> int:
    n = 0
    for ch in name:
        n = n * 26 + ord(ch) - 64
    return n - 1


def col_name(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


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
