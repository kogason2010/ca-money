#!/usr/bin/env python3
"""Official department names for Open FI$Cal business units.

Open FI$Cal abbreviates department names to 30 characters ("State Dept Hlth
Care Services"). The Department of Finance's eBudget site publishes a
department index keyed by the same four-digit business-unit code, with full
names written index-style ("Health Care Services, State Department of"). This
script turns those into reading order ("State Department of Health Care
Services") and writes data/state/department-names.json.

The site uses an official name only where the business-unit code matches.
Business units that were renamed during the years shown keep their Open
FI$Cal name (see RENAMED), so older years aren't labeled with a name the
department didn't have yet, and a few departments better known by their
Open FI$Cal name keep it (see KEEP).

Usage:  python scripts/department_names.py            (fetch from eBudget)
        python scripts/department_names.py FILE.json  (use a saved index)
Only the Python standard library is used. Failures leave the old file alone.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "state" / "department-names.json"
API = "https://ebudget.ca.gov/api/budget/e/{year}/org/deptIndex"
PAGE = "https://ebudget.ca.gov/budget/e/{year}/DepartmentIndex"
USER_AGENT = "ca-money-pipeline (+https://github.com/kogason2010/ca-money)"

# Business units whose current official name is a later rename, so the
# current name would be wrong for earlier years. Their Open FI$Cal name is
# kept and the current name is shown as "now called ...".
RENAMED = {
    "0515": "Business, Consumer Services and Housing Agency split in 2025",
    "0650": "Office of Planning and Research renamed in 2024",
    "0974": "Pollution Control Financing Authority renamed",
    "4560": "Mental Health Services Oversight and Accountability Commission renamed",
}

# Business units better known by their Open FI$Cal name than by their legal
# name. The legal name is shown as "official name ..." instead.
KEEP = {
    "4250": "Known publicly as First 5 California",
    "8780": "Known publicly as the Little Hoover Commission",
}


def reading_order(index_name: str) -> str:
    """'Aging, California Department of' -> 'California Department of Aging'.

    Only the last comma is considered, and only when what follows it starts
    with a capital letter or 'the' (so 'State-Local Realignment, 1991' stays).
    """
    name = index_name.strip()
    if "," not in name:
        return name
    head, tail = name.rsplit(",", 1)
    tail = tail.strip()
    if re.match(r"^(the\b|[A-Z])", tail):
        return f"{tail} {head.strip()}"
    return name


def fetch_index() -> tuple[list[dict], str]:
    """The newest enacted-budget department index that eBudget serves."""
    this_year = datetime.now(timezone.utc).year
    for begin in (this_year, this_year - 1, this_year - 2):
        year = f"{begin}-{(begin + 1) % 100:02d}"
        try:
            req = urllib.request.Request(API.format(year=year), headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, list) and len(data) > 100:
                return data, year
        except Exception as exc:
            print(f"  eBudget {year}: {exc}", file=sys.stderr)
    raise RuntimeError("no department index available")


def build(index: list[dict], year: str) -> dict:
    names, raw = {}, {}
    for d in index:
        code, name = str(d.get("orgCd") or "").strip(), str(d.get("webIndexName") or "").strip()
        if re.fullmatch(r"\d{4}", code) and name:
            raw[code] = name
            names[code] = reading_order(name)
    return {
        "source": f"California Department of Finance, eBudget department index ({year} Enacted Budget)",
        "url": PAGE.format(year=year),
        "retrieved": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "renamed": RENAMED,
        "keep": KEEP,
        "names": dict(sorted(names.items())),
        "indexNames": dict(sorted(raw.items())),
    }


def unchanged(doc: dict, path: Path = OUT) -> bool:
    """True if the saved file has the same names (only the retrieval date would change)."""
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
            index = json.loads(Path(argv[0]).read_text())
            if isinstance(index, dict):  # {code: name} as saved from the site
                index = [{"orgCd": k, "webIndexName": v} for k, v in index.items()]
            year = argv[1] if len(argv) > 1 else "2026-27"
        else:
            index, year = fetch_index()
        doc = build(index, year)
        if len(doc["names"]) < 100:
            raise RuntimeError(f"only {len(doc['names'])} names")
        if unchanged(doc):
            print(f"department names: unchanged ({len(doc['names'])})", file=sys.stderr)
            return
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
        print(f"department names: {len(doc['names'])} from {doc['source']}", file=sys.stderr)
    except Exception as exc:
        print(f"warning: department names not refreshed: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
