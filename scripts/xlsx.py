"""Minimal .xlsx reader (standard library only): worksheets as rows of strings."""
from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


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


def sheet_names(data: bytes) -> list[str]:
    z = zipfile.ZipFile(io.BytesIO(data))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    return [s.get("name") for s in wb.iter(f"{{{NS['m']}}}sheet")]


def read_sheet(data: bytes, sheet: int | str = 0) -> list[list[str]]:
    """One worksheet (by position or name) as rows of strings, shared strings resolved."""
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    path = "xl/worksheets/sheet1.xml"
    if "xl/workbook.xml" in names:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        sheets = list(wb.iter(f"{{{NS['m']}}}sheet"))
        target = sheets[sheet] if isinstance(sheet, int) else next(s for s in sheets if s.get("name") == sheet)
        rid = target.get(f"{{{NS['r']}}}id")
        if "xl/_rels/workbook.xml.rels" in names and rid:
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for rel in rels.iter(f"{{{REL_NS}}}Relationship"):
                if rel.get("Id") == rid:
                    t = rel.get("Target").lstrip("/")
                    path = t if t.startswith("xl/") else "xl/" + t
    strings = []
    if "xl/sharedStrings.xml" in names:
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            strings.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    rows = []
    for row in ET.fromstring(z.read(path)).iter(f"{{{NS['m']}}}row"):
        cells = {}
        for c in row.findall("m:c", NS):
            col = re.match(r"[A-Z]+", c.get("r")).group(0)
            v = c.find("m:v", NS)
            val = v.text if v is not None else ""
            if c.get("t") == "s" and val:
                val = strings[int(val)]
            elif c.get("t") == "inlineStr":
                val = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
            cells[col] = val or ""
        if cells:
            width = max(col_index(k) for k in cells) + 1
            rows.append([cells.get(col_name(i), "") for i in range(width)])
    return rows
