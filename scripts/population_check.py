"""Check the populations in the State Controller's reports against the
Department of Finance's official estimates, and undo swapped populations.

Per-resident amounts divide spending by the population each city or county
put in its Financial Transactions Report. Those populations should follow the
Department of Finance (DOF) estimates, which California law makes the
official ones. This module compares them with DOF's E-4 estimates for
January 1 of the year the fiscal year ends (the closest match: for 2020-21 to
2024-25, 97-98% of cities are within 3%).

Two places that carry each other's population in a report are put back when
both are more than 10% away from their own DOF estimate and each is within 3%
of the other's. (Found this way: Imperial and Imperial Beach in 2018-19,
2020-21 and 2022-23.) Other differences over 10% are listed, not changed,
for 2020-21 on. Earlier years aren't listed: DOF revised its 2011-2020
estimates to the 2020 Census, so a report filed with the estimate available at
the time can differ from today's figure by more than that (in 2017-18 to
2019-20 only 54-59% of cities are within 3%, against 98% from 2020-21 on).

The estimates are downloaded from DOF and cached in data/local/dof-population.json;
if DOF can't be reached, the cache is used. Only the standard library is used.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xlsx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "local" / "dof-population.json"
USER_AGENT = "ca-money-pipeline (+https://github.com/kogason2010/ca-money)"
SOURCES = [
    ("https://dof.ca.gov/media/docs/forecasting/Demographics/estimates/e-4-population-estimates-for-cities-counties-and-the-state-2021-2026-with-2020-census-benchmark/E-4_2026_InternetVersion.xlsx",
     "E-4 Population Estimates for Cities, Counties, and the State, 2021-2026, with 2020 Census Benchmark"),
    ("https://dof.ca.gov/media/docs/forecasting/Demographics/estimates/e-4-population-estimates-for-cities-counties-and-the-state-2011-2020-with-2010-and-2020-census-benchmark/E-4_2010-2020-Internet-Version.xlsx",
     "E-4 Population Estimates for Cities, Counties, and the State, 2011-2020, with 2010 and 2020 Census Benchmarks"),
]
PAGE = "https://dof.ca.gov/forecasting/demographics/estimates/"
FIRST_YEAR = 2015
FAR = 0.10      # a population this far from DOF's estimate is listed
CURRENT_SERIES = 2021  # estimates from January 2021 on are the current series; earlier ones were revised to the 2020 Census
CLOSE = 0.03    # ...and treated as another place's population when this close to it

# State Controller spelling -> DOF spelling, after normalizing (lowercase, letters and digits)
ALIASES = {"mt shasta": "mount shasta", "angels": "angels city"}
SKIP_ROWS = re.compile(r"total|balance of|incorporated|^california$|phone|released|information|source|^state", re.I)


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return ALIASES.get(s, s)


def parse_e4(data: bytes) -> dict:
    """{'city': {name: {year: pop}}, 'county': {...}} from one E-4 workbook (January 1 columns only)."""
    out = {"city": {}, "county": {}}
    names = xlsx.sheet_names(data)
    for kind, wanted in (("city", "Table 2"), ("county", "Table 1")):
        sheet = next(n for n in names if n.startswith(wanted))
        rows = xlsx.read_sheet(data, sheet)
        hi = next(i for i, r in enumerate(rows) if r and re.fullmatch(r"(STATE/)?COUNTY(/CITY)?", r[0].strip().upper()))
        cols = {j: int(h.strip().split("/")[-1]) for j, h in enumerate(rows[hi]) if re.fullmatch(r"1/1/\d{4}", h.strip())}
        for r in rows[hi + 1:]:
            name = (r[0] if r else "").strip()
            if not name or SKIP_ROWS.search(name) or (kind == "city" and name.endswith(" County")):
                continue
            vals = {}
            for j, year in cols.items():
                cell = r[j].strip() if j < len(r) else ""
                if re.fullmatch(r"\d+(\.0+)?", cell) and year >= FIRST_YEAR:
                    vals[year] = int(float(cell))
            if vals:
                # "El Paso De Robles (Paso Robles)": file it under both names
                for n in {name, re.sub(r"\s*\(.*?\)", "", name), *re.findall(r"\((.*?)\)", name)}:
                    out[kind].setdefault(norm(n), {}).update(vals)
    return out


def combine(parts: list[tuple[bytes, str, str, str]]) -> dict:
    """Merge E-4 workbooks [(data, title, url, last-modified)], newest first, into the cache format."""
    merged = {"city": {}, "county": {}}
    files = []
    for data, title, url, modified in parts:
        part = parse_e4(data)
        for kind in merged:
            for n, years in part[kind].items():
                for y, v in years.items():          # the newer file wins where years overlap
                    merged[kind].setdefault(n, {}).setdefault(str(y), v)
        files.append({"title": title, "url": url, "lastModified": modified})
    if len(merged["city"]) < 450 or len(merged["county"]) < 58:
        raise ValueError(f"only {len(merged['city'])} cities and {len(merged['county'])} counties")
    return {"source": "California Department of Finance, E-4 population estimates (January 1)", "page": PAGE,
            "files": files, "city": merged["city"], "county": merged["county"]}


def save(doc: dict) -> dict:
    text = json.dumps(doc, separators=(",", ":"), sort_keys=True)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    if not CACHE.exists() or CACHE.read_text() != text:
        CACHE.write_text(text)
    return json.loads(text)


def load_estimates(fetch: bool = True) -> dict | None:
    """DOF estimates, downloaded (and cached) or, if that fails, from the cache."""
    if fetch:
        try:
            parts = []
            for url, title in SOURCES:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=90) as resp:
                    parts.append((resp.read(), title, url, resp.headers.get("Last-Modified", "")))
            return save(combine(parts))
        except Exception as exc:
            print(f"warning: DOF population estimates not downloaded ({exc}); using the saved copy", file=sys.stderr)
    try:
        return json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return None


def estimate(dof: dict, kind: str, name: str, fiscal_year: str):
    """DOF's January 1 estimate for the year the fiscal year ends (e.g. 2023-24 -> January 1, 2024)."""
    table = dof["city" if kind == "cities" else "county"]
    return table.get(norm(name), {}).get(str(int(fiscal_year[:4]) + 1))


def fix_swaps(docs: dict[str, dict], dof: dict, kind: str) -> list[dict]:
    """Put back populations two places swapped in a year (see the module docstring)."""
    corrections = []
    for fy, doc in sorted(docs.items()):
        far = []
        for e in doc["entities"]:
            est = estimate(dof, kind, e[0], fy)
            if est and e[2] > 0 and abs(e[2] / est - 1) > FAR:
                far.append((e, est))
        used = set()
        for a, ea in far:
            for b, eb in far:
                if a is b or a[0] in used or b[0] in used:
                    continue
                if abs(a[2] / eb - 1) <= CLOSE and abs(b[2] / ea - 1) <= CLOSE:
                    for x, y, ex in ((a, b, ea), (b, a, eb)):
                        corrections.append({"fiscalYear": fy, "entity": x[0], "swappedWith": y[0], "reportedPopulation": x[2],
                                            "usedPopulation": y[2], "basis": "dof", "dofEstimate": ex})
                    a[2], b[2] = b[2], a[2]
                    used.update((a[0], b[0]))
        doc["corrections"] = doc.get("corrections", []) + [c for c in corrections if c["fiscalYear"] == fy]
    for c in corrections:
        print(f"  population fix {c['fiscalYear']}: {c['entity']} reported {c['reportedPopulation']:,}, using "
              f"{c['usedPopulation']:,} (swapped with {c['swappedWith']}; DOF estimate {c['dofEstimate']:,})", file=sys.stderr)
    return corrections


def check(docs: dict[str, dict], dof: dict, kind: str) -> dict:
    """How closely the populations used match DOF, by year, and the places more than 10% off."""
    years, outliers, unmatched = {}, [], set()
    for fy, doc in sorted(docs.items()):
        diffs = []
        for e in doc["entities"]:
            est = estimate(dof, kind, e[0], fy)
            if not est:
                unmatched.add(e[0])
                continue
            if e[2] <= 0:
                continue
            d = e[2] / est - 1
            diffs.append(abs(d))
            if abs(d) > FAR and int(fy[:4]) + 1 >= CURRENT_SERIES:
                outliers.append({"fiscalYear": fy, "entity": e[0], "population": e[2], "dofEstimate": est,
                                 "dofDate": f"January 1, {int(fy[:4]) + 1}"})
        n = len(diffs)
        years[fy] = {"compared": n, "within1": sum(x <= 0.01 for x in diffs), "within3": sum(x <= CLOSE for x in diffs),
                     "within10": sum(x <= FAR for x in diffs)}
    return {"source": dof.get("source"), "page": dof.get("page"), "files": dof.get("files", []),
            "rule": "January 1 estimate of the year the fiscal year ends", "far": FAR, "close": CLOSE,
            "listedFrom": f"{CURRENT_SERIES - 1}-{CURRENT_SERIES % 100:02d}",
            "years": years, "outliers": outliers, "unmatched": sorted(unmatched)}
