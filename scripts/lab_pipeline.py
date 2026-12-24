#!/usr/bin/env python3
"""Analytical chemistry pipeline: what California state departments pay
analytical-instrument and laboratory companies, by company and purchase type.

Source: Open FI$Cal's monthly *vendor* transaction files, the subset of state
spending transactions that carry a vendor name (one CSV per month). Each row
has the paying department, the vendor name as it appears on the payee record,
the account (what kind of expense it is) and the amount.

How it works
  * Vendor names are matched to companies with the curated patterns in
    lab_companies.py. Names vary ("THERMO ELECTRON N AMER LLC", "THERMO
    SCIENTIFIC PORTABLE"), and many unrelated payees contain the same words
    ("WATERSHED", "SIX SIGMA"), so every pattern is anchored and reviewed,
    and the exact vendor names matched are published with the data.
  * The purchase type comes from the account: capital equipment, minor
    equipment, supplies and consumables, maintenance and repair, contracted
    services, and so on (see PURCHASE_TYPES).
  * The vendor files don't say which instrument was bought (HPLC, GC,
    LC-MS...). That only appears in purchase-order line items, which aren't
    published in bulk, so "product line" here means company and purchase type.
  * Each row is counted in its own fiscal year (fiscal_year_begin), and
    amounts are added up exactly in thousandths of a dollar, stored in cents.

Subcommands
  survey  Every vendor name with its total, plus account and department detail
          for names that look like lab companies (to curate lab_companies.py).
  build   Write data/lab/fy*.json and data/lab/index.json. Skips the download
          when no vendor file changed since the last run (unless --full).

Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
from http.client import HTTPException
import json
import re
import shutil
import tempfile
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_pipeline import BLOB, _http_date, check_monthly_files, fy_label, head, log, now_iso, period_month, request  # noqa: E402
import lab_companies as lc  # noqa: E402

FILE_URL = BLOB + "MonthlyVendorTransactionFiles/Vendor_FY{yy:02d}P{pp:02d}.csv"
SOURCE_PAGE = "https://open.fiscal.ca.gov/monthly_vendor_transaction.html"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "lab"
SCHEMA = 2
FIRST_FILE_YEAR = 2016

csv.field_size_limit(1 << 24)

NEEDED = ["business_unit", "agency_name", "department_name", "fiscal_year_begin", "accounting_period",
          "vendor_name", "account", "account_type", "account_category", "account_sub_category",
          "account_description", "monetary_amount"]


# --------------------------------------------------------------- purchase types
# Ordered rules on the account code (State Administrative Manual chart of
# accounts as used in FI$Cal). The first match wins.
PURCHASE_TYPES = [
    ("equipment", "Instruments and equipment", "Capital equipment purchases (accounts 5362… and 5360550), such as instruments over the capitalization threshold."),
    ("minor_equipment", "Minor equipment", "Equipment below the capitalization threshold (accounts 5368…)."),
    ("supplies", "Supplies and consumables", "Chemicals, laboratory supplies and other goods (accounts 5390100, 5301400, 5390880, 5324150 and other supply accounts)."),
    ("service", "Maintenance, repair and support", "Maintenance and repair, including service contracts (equipment and IT hardware maintenance accounts)."),
    ("contract", "Contracted services", "Professional and other services (accounts 5340…, 5301800, 5324200 and 5390890). For a laboratory this is mostly testing; for an instrument maker it often includes service contracts."),
    ("program", "Program payments", "Payments charged to a program's local assistance account (5440000), such as public health programs."),
    ("software", "Software and IT services", "Software purchases, software maintenance and other IT services (including accounts 5362510, 5368930 and 5346340)."),
    ("other", "Other", "Any other account, such as training, grants, freight, late-payment penalties and accounting adjustments. Can be negative."),
]
TYPE_KEYS = [t[0] for t in PURCHASE_TYPES]


# Accounts whose family or name would put them in the wrong category.
ACCOUNT_TYPES = {
    "5362510": "software", "5368930": "software", "5346340": "software",   # software inside equipment and maintenance families
    "5346320": "service",                                                  # hardware maintenance
    "5360550": "equipment",                                                # capital "Equipment"
    "5368990": "other",                                                    # intangible assets aren't equipment
    "5301400": "supplies", "5324150": "supplies", "5390100": "supplies",   # goods
    "5390450": "supplies", "5390880": "supplies", "5346700": "supplies",
    "5301800": "contract", "5324200": "contract", "5390890": "contract",   # services
    "5440000": "program",
}


def purchase_type(account: str, category: str = "", description: str = "") -> str:
    a = account.strip()
    d = f"{category} {description}".lower()
    if a in ACCOUNT_TYPES:
        return ACCOUNT_TYPES[a]
    if a.startswith("5362"):
        return "equipment"
    if a.startswith("5368"):
        return "minor_equipment"
    if "maint" in d or "repair" in d:
        return "service"
    if a.startswith("5346"):
        return "software"
    if a.startswith("5340"):
        return "contract"
    if "suppl" in d or "chemica" in d:
        return "supplies"
    return "other"


# ---------------------------------------------------------------- reading
def to_milli(text: str) -> int:
    text = text.strip()
    return int(round(float(text) * 1000)) if text else 0


def header_index(header: list[str]) -> dict:
    h = [x.strip().lower() for x in header]
    missing = [c for c in NEEDED if c not in h]
    if missing:
        raise ValueError(f"missing columns {missing}; header was {h}")
    return {c: h.index(c) for c in NEEDED}


def rows_of(lines):
    reader = csv.reader(lines)
    ix = header_index(next(reader))
    width = max(ix.values()) + 1
    for r in reader:
        if len(r) >= width:
            yield ix, r


def discover_files(probe=head) -> list[dict]:
    """Every monthly vendor file that exists, found by probing its predictable name."""
    last_year = datetime.now(timezone.utc).year
    candidates = [(y, p) for y in range(FIRST_FILE_YEAR, last_year + 2) for p in range(1, 13)]

    def check(yp):
        y, p = yp
        url = FILE_URL.format(yy=y % 100, pp=p)
        info = probe(url)
        return None if info is None else {"file": url.rsplit("/", 1)[1], "fileYear": y, "period": p, "url": url, **info}

    with ThreadPoolExecutor(max_workers=8) as pool:
        found = [f for f in pool.map(check, candidates) if f]
    return sorted(found, key=lambda f: (f["fileYear"], f["period"]))


def stream(f: dict, handle_rows, attempts: int = 3):
    # Both handlers update shared totals. Finish and validate the download
    # before passing any rows to a handler so retries cannot replay payments.
    with tempfile.TemporaryFile() as downloaded:
        for attempt in range(1, attempts + 1):
            downloaded.seek(0)
            downloaded.truncate()
            try:
                with request(f["url"]) as resp:
                    shutil.copyfileobj(resp, downloaded, length=1024 * 1024)
                if f.get("size") and downloaded.tell() != f["size"]:
                    raise OSError(f"unexpected size for {f['file']}")
                break
            except (OSError, HTTPException) as exc:
                log(f"  {f['file']}: download attempt {attempt} failed: {exc}")
                if attempt == attempts:
                    raise
                time.sleep(15 * attempt)
        downloaded.seek(0)
        with io.TextIOWrapper(downloaded, encoding="utf-8-sig", newline="") as source:
            n = handle_rows(rows_of(source))
        log(f"  {f['file']}: {n:,} rows")
        return n


# ----------------------------------------------------------------- survey
SURVEY_HINT = re.compile(lc.SURVEY_HINT, re.I)


def cmd_survey(args):
    files = discover_files()
    log(f"{len(files)} vendor files")
    vendors = defaultdict(lambda: [0, 0, set()])   # name -> [milli, rows, fiscal years]
    detail = defaultdict(int)                      # (name, account, desc, category, subcat, dept) -> milli
    for f in files:
        def handle(rows):
            n = 0
            for ix, r in rows:
                n += 1
                name = r[ix["vendor_name"]].strip().upper()
                amt = to_milli(r[ix["monetary_amount"]])
                v = vendors[name]
                v[0] += amt; v[1] += 1; v[2].add(r[ix["fiscal_year_begin"]])
                if SURVEY_HINT.search(name):
                    detail[(name, r[ix["account"]], r[ix["account_description"]], r[ix["account_category"]],
                            r[ix["account_sub_category"]], r[ix["department_name"]])] += amt
            return n
        stream(f, handle)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with gzip.open(out / "vendors.tsv.gz", "wt", encoding="utf-8") as fh:
        for name, (m, n, ys) in sorted(vendors.items(), key=lambda kv: -abs(kv[1][0])):
            fh.write(f"{name}\t{m / 1000:.2f}\t{n}\t{','.join(sorted(ys))}\n")
    with gzip.open(out / "lab-detail.tsv.gz", "wt", encoding="utf-8") as fh:
        for k, m in sorted(detail.items(), key=lambda kv: -abs(kv[1])):
            fh.write("\t".join(k) + f"\t{m / 1000:.2f}\n")
    (out / "files.json").write_text(json.dumps(files, indent=1))
    log(f"survey: {len(vendors):,} vendor names, {len(detail):,} detail rows")


# ------------------------------------------------------------------ build
def new_year():
    return {"flows": defaultdict(int), "vendors": defaultdict(int), "accounts": defaultdict(int),
            "depts": {}, "rows": 0, "repeated": defaultdict(lambda: [0, 0])}


def aggregate(rows, years: dict, matcher, counts: dict, left_out: dict | None = None, seen: dict | None = None,
              source: str = "") -> int:
    """Add the rows paid to listed companies into years[fiscal year].

    left_out collects what was paid to payees that are deliberately not counted,
    as (label, payee, fiscal year) -> thousandths of a dollar. seen holds a
    fingerprint of every counted row, to report rows that repeat an earlier one
    in every column. They are still counted: two identical lines can be two
    units on one invoice, and the files don't say which are which. A line that
    repeats one in a different monthly file (source) is counted separately,
    because that would point to the same line being published twice.
    """
    n = 0
    for ix, r in rows:
        n += 1
        company = matcher(r[ix["vendor_name"]])
        if not company:
            label = matcher.excluded(r[ix["vendor_name"]]) if left_out is not None else None
            if label:
                try:
                    left_out[(label, r[ix["vendor_name"]].strip().upper(), int(r[ix["fiscal_year_begin"]]))] += to_milli(r[ix["monetary_amount"]])
                except ValueError:
                    pass
            continue
        try:
            fy = int(r[ix["fiscal_year_begin"]])
            amt = to_milli(r[ix["monetary_amount"]])
        except ValueError:
            counts["skipped"] += 1
            continue
        b = years.get(fy)
        if b is None:
            b = years[fy] = new_year()
        bu = r[ix["business_unit"]].strip()
        acct = r[ix["account"]].strip()
        ptype = purchase_type(acct, r[ix["account_category"]], r[ix["account_description"]])
        b["flows"][(bu, company, ptype)] += amt
        b["vendors"][(company, r[ix["vendor_name"]].strip().upper())] += amt
        b["accounts"][(company, acct, r[ix["account_description"]].strip(), ptype)] += amt
        b["depts"][bu] = (r[ix["department_name"]].strip(), r[ix["agency_name"]].strip())
        b["rows"] += 1
        counts["matched"] += 1
        if seen is not None:
            mark = hashlib.blake2b("\x1f".join(r).encode(), digest_size=16).digest()
            if mark in seen:
                counts["repeatedRows"] += 1
                counts["repeatedMilli"] += amt
                b["repeated"][company][0] += 1
                b["repeated"][company][1] += amt
                counts["repeatedAcrossFiles"] += seen[mark] != source
            seen.setdefault(mark, source)
    counts["rows"] += n
    return n


def cents(milli: int) -> int:
    """Thousandths of a dollar to cents, rounding halves away from zero."""
    return (milli + 5) // 10 if milli >= 0 else -((-milli + 5) // 10)


def build_year(fy: int, b: dict, file_periods: set[int]) -> dict:
    companies = sorted({k[1] for k in b["flows"]}, key=lambda c: lc.ORDER.get(c, 999))
    cidx = {c: i for i, c in enumerate(companies)}
    bus = sorted(b["depts"])
    didx = {bu: i for i, bu in enumerate(bus)}
    flows = sorted(([didx[bu], cidx[c], TYPE_KEYS.index(t), cents(v)] for (bu, c, t), v in b["flows"].items() if cents(v)),
                   key=lambda x: (x[0], x[1], x[2]))
    vendors = sorted(([cidx[c], name, cents(v)] for (c, name), v in b["vendors"].items()), key=lambda x: (x[0], -abs(x[2])))
    accounts = sorted(([cidx[c], acct, desc, TYPE_KEYS.index(t), cents(v)] for (c, acct, desc, t), v in b["accounts"].items() if cents(v)),
                      key=lambda x: (x[0], -abs(x[4])))
    periods = sorted(file_periods)
    complete = periods == list(range(1, 13))
    return {
        "schema": SCHEMA, "unit": "cents", "fiscalYear": fy_label(fy), "beginYear": fy,
        "periods": periods, "complete": complete,
        "through": period_month(fy, periods[-1]) if periods else None,
        "generatedAt": now_iso(),
        "companies": [[c, lc.COMPANIES[c]["segment"]] for c in companies],
        "departments": [[bu, *b["depts"][bu]] for bu in bus],
        "flows": flows, "vendors": vendors, "accounts": accounts,
        # [company, lines, cents]: lines identical to an earlier one in every column (included in the totals)
        "repeated": sorted([cidx[c], n, cents(v)] for c, (n, v) in b["repeated"].items()),
        "totals": {"cents": sum(f[3] for f in flows), "rows": b["rows"]},
    }


def left_out_list(left_out: dict, file_years: set[int]) -> list[dict]:
    """Payees that were considered and not counted, with what each year paid them."""
    groups = []
    for label, why, _ in lc.EXCLUDED:
        by_year, payees = defaultdict(int), set()
        for (name, payee, fy), milli in left_out.items():
            if name == label and fy in file_years:
                by_year[fy] += milli
                payees.add(payee)
        if payees:
            groups.append({"label": label, "why": why, "payees": sorted(payees),
                           "cents": {fy_label(fy): cents(by_year[fy]) for fy in sorted(by_year)}})
    return groups


def plan_changed(files: list[dict], index: dict) -> bool:
    current = {f["file"]: [f["lastModified"], f["size"]] for f in files}
    return (index.get("schema") != SCHEMA or index.get("companiesVersion") != lc.VERSION
            or current != (index.get("sourceFiles") or {}))


def write_json(path: Path, doc: dict, **kw) -> bool:
    try:
        old = json.loads(path.read_text())
    except (OSError, ValueError):
        old = None
    strip = lambda d: {k: v for k, v in d.items() if k != "generatedAt"}
    if old is not None and strip(old) == strip(json.loads(json.dumps(doc))):
        return False
    path.write_text(json.dumps(doc, ensure_ascii=False, **kw))
    return True


def cmd_build(args):
    files = discover_files()
    if not files:
        sys.exit("no vendor files found")
    index_path = DATA_DIR / "index.json"
    try:
        index = json.loads(index_path.read_text())
    except (OSError, ValueError):
        index = {}
    check_monthly_files(files, index.get("sourceFiles", {}))
    if not args.full and not plan_changed(files, index):
        log(f"lab: {len(files)} vendor files unchanged; nothing to do")
        return
    log(f"lab: reading {len(files)} vendor files")
    matcher = lc.Matcher()
    years: dict[int, dict] = {}
    counts = {"rows": 0, "matched": 0, "skipped": 0, "repeatedRows": 0, "repeatedAcrossFiles": 0, "repeatedMilli": 0}
    left_out: dict = defaultdict(int)
    seen: dict = {}
    for f in files:
        stream(f, lambda rows: aggregate(rows, years, matcher, counts, left_out, seen, f["file"]))
    counts["repeatedCents"] = cents(counts.pop("repeatedMilli"))
    # Only file years that Open FI$Cal publishes files for (rows dated outside them are rare corrections).
    file_years = {f["fileYear"] for f in files}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    entries = []
    for fy in sorted(years):
        if fy not in file_years:
            log(f"  note: {years[fy]['rows']} rows dated fiscal year {fy} are outside the files' years; left out")
            continue
        doc = build_year(fy, years[fy], {f["period"] for f in files if f["fileYear"] == fy})
        name = f"fy{doc['fiscalYear']}.json"
        write_json(DATA_DIR / name, doc, separators=(",", ":"))
        entries.append({"fiscalYear": doc["fiscalYear"], "beginYear": fy, "file": name, "complete": doc["complete"],
                        "through": doc["through"], "cents": doc["totals"]["cents"],
                        "companies": len(doc["companies"]), "departments": len(doc["departments"])})
    entries.sort(key=lambda e: -e["beginYear"])
    complete = [e for e in entries if e["complete"]]
    out = {
        "schema": SCHEMA, "companiesVersion": lc.VERSION, "generatedAt": now_iso(),
        "default": (complete[0] if complete else entries[0])["fiscalYear"],
        "source": {"name": "Open FI$Cal monthly vendor transaction files", "url": SOURCE_PAGE,
                   "filesUpdated": max((f["lastModified"] for f in files), key=_http_date)},
        "segments": lc.SEGMENTS,
        # only companies with payments in some year (the list in lab_companies.py is longer)
        "companyInfo": {c: {k: v for k, v in info.items() if k != "patterns"} for c, info in lc.COMPANIES.items()
                        if any(c == k[1] for b in years.values() for k in b["flows"])},
        "purchaseTypes": [list(t) for t in PURCHASE_TYPES],
        "leftOut": left_out_list(left_out, file_years),
        "stats": counts,
        "sourceFiles": {f["file"]: [f["lastModified"], f["size"]] for f in files},
        "years": entries,
    }
    write_json(index_path, out, indent=1)
    for old in DATA_DIR.glob("fy*.json"):
        if old.name not in {e["file"] for e in entries}:
            old.unlink()
    log(f"lab: {counts['matched']:,} of {counts['rows']:,} rows matched {len(lc.COMPANIES)} companies; {len(entries)} years")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("survey")
    s.add_argument("--out", default="out/survey")
    s.set_defaults(func=cmd_survey)
    b = sub.add_parser("build")
    b.add_argument("--full", action="store_true", help="read every file even if none changed")
    b.set_defaults(func=cmd_build)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
