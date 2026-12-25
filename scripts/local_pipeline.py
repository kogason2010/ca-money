#!/usr/bin/env python3
"""City and county pipeline: State Controller "By the Numbers" -> small JSON files.

Every California city and county files an annual Financial Transactions Report
with the State Controller's Office (SCO), which publishes it on
bythenumbers.sco.ca.gov. This script asks that site's open-data API for each
year's spending lines (already summed on the server), groups them into
everyday service areas (police, fire, parks...) and writes one file per year.

Subcommands
  all     Cities, counties and city map points (what the GitHub Action runs).
  cities  Only city files.
  counties Only county files.
  geo     Refresh data/geo/city-points.json from CDTFA city boundaries.

Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import population_check  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "local"
GEO_DIR = ROOT / "data" / "geo"
SODA = "https://bythenumbers.sco.ca.gov/resource/{id}.json"
VIEW = "https://bythenumbers.sco.ca.gov/api/views/{id}.json"
USER_AGENT = "ca-money-pipeline (+https://github.com/kogason2010/ca-money)"
YEARS_TO_KEEP = 10

CITY_POINTS_LAYER = ("https://services6.arcgis.com/snwvZ3EmaoXJiugR/arcgis/rest/services/"
                     "City_and_County_Boundary_Line_Changes/FeatureServer/0/query")
# SCO entity name -> CDTFA boundary name, where the two spell a city differently.
CITY_ALIASES = {
    "Amador": "Amador City",
    "California City": "California",
    "El Paso De Robles": "Paso Robles",
    "La Canada Flintridge": "La Cañada Flintridge",
    "Mt. Shasta": "Mount Shasta",
    "San Buenaventura": "Ventura",
}

# --------------------------------------------------------------- groupings
# Each service area lists the SCO report lines it adds up. Lines are matched on
# the "Subcategory 2" text with the "_Current Expenditures" suffix removed; any
# line not listed falls back to its section (Subcategory 1) default.
CITY_GROUPS = [
    ("police", "Police", ["Police"]),
    ("fire", "Fire & emergency medical", ["Fire", "Emergency Medical Services"]),
    ("safety_other", "Other public safety", []),
    ("streets", "Streets, trees & lighting",
     ["Streets/Highways/Storm Drains", "Streets -Trees/Landscaping", "Street Lighting"]),
    ("transit", "Transit, parking, airports & ports", []),
    ("parks", "Parks, recreation & culture", []),
    ("libraries", "Libraries", ["Libraries"]),
    ("community", "Community development & housing", []),
    ("sanitation", "Sewers & solid waste", ["Sewers", "Solid Waste"]),
    ("health", "Health & social services", []),
    ("admin", "General government", []),
    ("other", "Utilities & other", []),
]
CITY_SECTION_DEFAULT = {
    "Public Safety": "safety_other",
    "Transportation": "transit",
    "Culture and Leisure": "parks",
    "Community Development": "community",
    "Health": "health",
    "General Government": "admin",
    "Public Utilities": "other",
    "Other Expenditures": "other",
}
CITY_CATEGORIES = [
    "General Government and Public Safety",
    "Transportation and Community Development",
    "Health and Culture and Leisure",
    "Public Utilities and Other Expenditures",
]

COUNTY_GROUPS = [
    ("sheriff", "Police protection", ["Police Protection"]),
    ("corrections", "Detention & correction", ["Detention and Correction"]),
    ("courts", "Judicial", ["Judicial"]),
    ("fire", "Fire protection", ["Fire Protection"]),
    ("safety_other", "Other public protection", []),
    ("health", "Health & sanitation", ["Health", "Sanitation"]),
    ("roads", "Roads & public ways", ["Public Ways and Facilities"]),
    ("assistance", "Public assistance", []),
    ("recreation", "Education, recreation & culture", []),
    ("admin", "General government", []),
]
COUNTY_SECTION_DEFAULT = {  # keyed by Category for counties
    "Public Protection": "safety_other",
    "Public Ways and Facilities, Health, and Sanitation": "health",
    "Public Assistance": "assistance",
    "Education and Recreation and Cultural Services": "recreation",
    "General Government": "admin",
}
COUNTY_CATEGORIES = list(COUNTY_SECTION_DEFAULT)
CAPITAL_CATEGORY = "Debt Service and Capital Outlay"

# The State Controller's own per-capita datasets (total expenditures per
# entity), used to check that the report lines add up to its published totals.
PER_CAPITA = {"cities": "ykhf-vfsr", "counties": "miui-wb29"}

DATASETS = {
    "cities": {"id": "ju3w-4gxp", "value": "value", "name_extra": ["county"],
               "categories": CITY_CATEGORIES, "groups": CITY_GROUPS,
               "title": "City Financial Transactions Report — Expenditures"},
    "counties": {"id": "uctr-c2j8", "value": "values", "name_extra": ["area_in_sq_miles"],
                 "categories": COUNTY_CATEGORIES, "groups": COUNTY_GROUPS,
                 "title": "County Financial Transactions Report — Expenditures"},
}


def log(*args):
    print(*args, file=sys.stderr, flush=True)


def get_json(url: str, params: dict | None = None, attempts: int = 4):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                       "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            log(f"  request failed (attempt {attempt}): {exc}")
            if attempt == attempts:
                raise
            time.sleep(10 * attempt)


def fy_label_from_end(end_year: int) -> str:
    """SCO labels fiscal years by the year they end: 2025 -> '2024-25'."""
    return f"{end_year - 1}-{end_year % 100:02d}"


def line_name(subcategory_2: str) -> str:
    return subcategory_2.replace("_Current Expenditures", "").strip()


def bucket_for(kind: str, category: str, sub1: str, line: str) -> str | None:
    """Which service area a report line belongs to (None = not counted)."""
    if category == CAPITAL_CATEGORY:
        return {"Capital Outlay": "capital", "Debt Service": "debt"}.get(sub1)
    groups = DATASETS[kind]["groups"]
    if kind == "cities":
        if category not in CITY_CATEGORIES:
            return None
        for key, _label, lines in groups:
            if line in lines:
                return key
        return CITY_SECTION_DEFAULT.get(sub1, "other")
    if category not in COUNTY_CATEGORIES:
        return None
    for key, _label, lines in groups:
        if sub1 in lines:
            return key
    return COUNTY_SECTION_DEFAULT[category]


def to_number(text) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


# ------------------------------------------------------------ fetch + shape
def fetch_year(kind: str, end_year: int) -> list[dict]:
    ds = DATASETS[kind]
    cats = ds["categories"] + [CAPITAL_CATEGORY]
    cat_list = ",".join("'" + c.replace("'", "''") + "'" for c in cats)
    group_cols = ["entity_name", "estimated_population", *ds["name_extra"],
                  "category", "subcategory_1", "subcategory_2"]
    rows, offset, page = [], 0, 50000
    while True:
        batch = get_json(SODA.format(id=ds["id"]), {
            "$select": ",".join(group_cols) + f",sum({ds['value']}) as v",
            "$where": f"fiscal_year={end_year} AND category in({cat_list}) AND {ds['value']} != 0",
            "$group": ",".join(group_cols),
            "$order": ",".join(group_cols),
            "$limit": page,
            "$offset": offset,
        })
        rows.extend(batch)
        if len(batch) < page:
            return rows
        offset += page


def shape_year(kind: str, end_year: int, rows: list[dict]) -> dict:
    ds = DATASETS[kind]
    keys = [g[0] for g in ds["groups"]]
    k_ix = {k: i for i, k in enumerate(keys)}
    entities: dict[str, dict] = {}
    line_names: dict[str, int] = {}
    unknown = defaultdict(float)
    for r in rows:
        name = (r.get("entity_name") or "").strip()
        if not name:
            continue
        e = entities.setdefault(name, {
            "name": name, "county": (r.get("county") or "").strip(),
            "pop": 0, "area": to_number(r.get("area_in_sq_miles")),
            "v": [0.0] * len(keys), "capital": 0.0, "debt": 0.0, "lines": defaultdict(float),
        })
        e["pop"] = max(e["pop"], int(to_number(r.get("estimated_population"))))
        cat, sub1 = r.get("category", ""), r.get("subcategory_1", "")
        line = line_name(r.get("subcategory_2", ""))
        value = to_number(r.get("v"))
        b = bucket_for(kind, cat, sub1, line)
        if b is None:
            unknown[cat] += value
            continue
        if b in ("capital", "debt"):
            e[b] += value
            continue
        e["v"][k_ix[b]] += value
        # Cities: Subcategory 2 names the service line. Counties: it names the
        # fund type (General, Special Revenue...), so lines are summed by function.
        label = line if kind == "cities" else sub1
        li = line_names.setdefault(f"{b}|{label}", len(line_names))
        e["lines"][li] += value
    if unknown:
        log(f"  note: ignored categories {dict(unknown)}")

    lines_out = [k.split("|", 1) for k, _ in sorted(line_names.items(), key=lambda kv: kv[1])]
    out_entities = []
    for e in sorted(entities.values(), key=lambda e: e["name"]):
        row = [e["name"], e["county"] if kind == "cities" else round(e["area"]), e["pop"],
               [round(x) for x in e["v"]], round(e["capital"]), round(e["debt"]),
               [[li, round(v)] for li, v in sorted(e["lines"].items()) if round(v)]]
        out_entities.append(row)
    return {
        "schema": 1,
        "kind": kind,
        "fiscalYear": fy_label_from_end(end_year),
        "sourceYear": end_year,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "groups": keys,
        "lines": lines_out,  # [groupKey, report line]
        "columns": ["name", "county" if kind == "cities" else "areaSqMi", "population",
                    "groupValues", "capitalOutlay", "debtService", "lineValues"],
        "entities": out_entities,
    }


def dataset_meta(kind: str) -> dict:
    ds = DATASETS[kind]
    meta = get_json(VIEW.format(id=ds["id"]))
    updated = meta.get("rowsUpdatedAt")
    return {
        "name": meta.get("name") or ds["title"],
        "description": meta.get("description", ""),
        "publisher": "California State Controller's Office — By the Numbers",
        "url": f"https://bythenumbers.sco.ca.gov/d/{ds['id']}",
        "updatedAt": datetime.fromtimestamp(updated, timezone.utc).strftime("%Y-%m-%d") if updated else None,
    }


def fix_population_swaps(docs: dict[str, dict]) -> list[dict]:
    """Undo populations that the source swapped between two places in a year.

    Known case: in five State Controller reports (2017-18, 2020-21 to
    2023-24) Mountain View carries Mt. Shasta's population and vice versa,
    giving Mountain View ~$70,000 per resident and Mt. Shasta ~$80. The State
    Controller's own per-capita dataset shows the same swap.

    A swap is undone only when all of these hold for two places in one year:
      * one place's spending per resident is over 10x the statewide median
        and the other's under a tenth of it;
      * with the two populations exchanged, both land within 5x of the median;
      * each exchanged population is within 25% of that place's own
        population in another year that isn't suspect.
    Returns the corrections made (also stored in each year's file).
    Swaps between places of similar size are found by population_check.fix_swaps,
    which compares with the Department of Finance's estimates.
    """
    def per_res(e, pop):
        return sum(e[3]) / pop if pop > 0 else None

    suspect: dict[str, set] = {}
    medians: dict[str, float] = {}
    for fy, doc in docs.items():
        vals = sorted(v for e in doc["entities"] if (v := per_res(e, e[2])))
        m = vals[len(vals) // 2] if vals else 0
        medians[fy] = m
        suspect[fy] = {e[0] for e in doc["entities"] if m and (v := per_res(e, e[2])) and (v > 10 * m or v < m / 10)}
    clean_pops: dict[str, list[int]] = defaultdict(list)
    for fy, doc in docs.items():
        for e in doc["entities"]:
            if e[2] > 0 and e[0] not in suspect[fy]:
                clean_pops[e[0]].append(e[2])

    def consistent(name, pop):
        return any(abs(pop / p - 1) <= 0.25 for p in clean_pops.get(name, []))

    corrections = []
    for fy, doc in sorted(docs.items()):
        m = medians[fy]
        odd = [e for e in doc["entities"] if e[0] in suspect[fy]]
        high = [e for e in odd if per_res(e, e[2]) > 10 * m]
        low = [e for e in odd if per_res(e, e[2]) < m / 10]
        used = set()
        for a in high:
            for b in low:
                if a[0] in used or b[0] in used:
                    continue
                pa, pb = per_res(a, b[2]), per_res(b, a[2])
                if (pa and pb and m / 5 <= pa <= 5 * m and m / 5 <= pb <= 5 * m
                        and consistent(a[0], b[2]) and consistent(b[0], a[2])):
                    corrections.append({"fiscalYear": fy, "entity": a[0], "swappedWith": b[0],
                                        "reportedPopulation": a[2], "usedPopulation": b[2]})
                    corrections.append({"fiscalYear": fy, "entity": b[0], "swappedWith": a[0],
                                        "reportedPopulation": b[2], "usedPopulation": a[2]})
                    a[2], b[2] = b[2], a[2]
                    used.update((a[0], b[0]))
        doc["corrections"] = [c for c in corrections if c["fiscalYear"] == fy]
    for c in corrections:
        log(f"  population fix {c['fiscalYear']}: {c['entity']} reported {c['reportedPopulation']:,},"
            f" using {c['usedPopulation']:,} (swapped with {c['swappedWith']})")
    return corrections


def reconcile_totals(kind: str, end_years: list[int], limit: int = 3) -> list[dict]:
    """Check that every report line, summed per entity, equals the State
    Controller's published total expenditures. A mismatch would mean
    subtotal rows (double counting) or missing lines."""
    ds = DATASETS[kind]
    checks = []
    for y in sorted(end_years, reverse=True)[:limit]:
        try:
            published = get_json(SODA.format(id=PER_CAPITA[kind]), {
                "$select": "entity_name,total_expenditures", "$where": f"fiscal_year={y}", "$limit": 2000})
            if not published:
                continue
            ours = get_json(SODA.format(id=ds["id"]), {
                "$select": f"entity_name,sum({ds['value']}) as v", "$where": f"fiscal_year={y}",
                "$group": "entity_name", "$limit": 2000})
            def amounts(records, field):
                totals = {}
                for record in records:
                    name = record["entity_name"].strip()
                    if name in totals:
                        raise ValueError(f"duplicate total for {name}")
                    try:
                        value = Decimal(str(record.get(field)))
                    except InvalidOperation:
                        value = None
                    totals[name] = value if value is not None and value.is_finite() else None
                return totals

            reported = amounts(published, "total_expenditures")
            calculated = amounts(ours, "v")
            names = reported.keys() | calculated.keys()
            bad = sorted(name for name in names if reported.get(name) is None
                         or calculated.get(name) != reported[name])
            matched = len(names) - len(bad)
            check = {"fiscalYear": fy_label_from_end(y), "entities": len(names),
                     "matched": matched, "mismatched": bad[:20]}
            # How far apart the two datasets are, so the page can say how much it matters.
            gaps = [(abs(calculated[n] - reported[n]) / abs(reported[n]) * 100, n) for n in bad
                    if calculated.get(n) is not None and reported.get(n)]
            if gaps:
                percent, name = max(gaps)
                check["largestGap"] = {"name": name, "percent": round(float(percent), 2 if percent < 1 else 1)}
            checks.append(check)
            log(f"  check {kind} {fy_label_from_end(y)}: {matched} of {len(names)} match")
        except Exception as exc:
            log(f"  check {kind} {y}: could not run ({exc})")
    return checks


def run_kind(kind: str) -> dict:
    ds = DATASETS[kind]
    latest = get_json(SODA.format(id=ds["id"]), {"$select": "max(fiscal_year) as y"})[0]["y"]
    latest = int(float(latest))
    years = list(range(latest - YEARS_TO_KEEP + 1, latest + 1))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    docs: dict[str, dict] = {}
    reference = None  # report layout of the newest year
    for y in sorted(years, reverse=True):
        rows = fetch_year(kind, y)
        doc = shape_year(kind, y, rows)
        layout = {(r.get("category"), r.get("subcategory_1")) for r in rows}
        reference = reference or layout
        overlap = len(layout & reference) / max(1, len(layout | reference))
        with_services = sum(1 for e in doc["entities"] if any(e[3]))
        minimum = 400 if kind == "cities" else 50
        if with_services < minimum or overlap < 0.85:
            # The State Controller changed the report layout over the years.
            # Skip years that don't match the current layout instead of
            # publishing numbers that only cover part of the spending.
            missing = sorted(f"{c} / {s1}" for c, s1 in reference - layout)[:12]
            log(f"{kind} {fy_label_from_end(y)}: skipped ({with_services} entities with service lines,"
                f" layout overlap {overlap:.0%}; missing sections: {missing})")
            continue
        docs[doc["fiscalYear"]] = doc
        log(f"{kind} {doc['fiscalYear']}: {len(rows):,} lines, {len(doc['entities'])} entities,"
            f" layout overlap {overlap:.0%}")
    if not docs:
        raise RuntimeError(f"{kind}: no usable years — not updating")
    corrections = fix_population_swaps(docs)
    dof = population_check.load_estimates()
    pop_check = None
    if dof:
        corrections += population_check.fix_swaps(docs, dof, kind)
        pop_check = population_check.check(docs, dof, kind)
    for fy, doc in docs.items():
        path = DATA_DIR / f"{kind}-{fy}.json"
        write_json(path, doc, separators=(",", ":"))
    # drop files that fell out of the window
    for old in DATA_DIR.glob(f"{kind}-*.json"):
        if old.stem.split("-", 1)[1] not in docs:
            old.unlink()
    return {
        "years": sorted(docs, reverse=True),
        "groups": [{"key": k, "label": label, "lines": lines} for k, label, lines in ds["groups"]],
        "source": dataset_meta(kind),
        "corrections": corrections,
        "checks": reconcile_totals(kind, [int(fy[:4]) + 1 for fy in docs]),
        "populationCheck": pop_check,
    }


def cmd_populations(fetch: bool = True):
    """Re-check the saved city and county files against DOF's estimates (no State Controller download)."""
    dof = population_check.load_estimates(fetch)
    if not dof:
        sys.exit("no DOF estimates available")
    index = json.loads((DATA_DIR / "index.json").read_text())
    for kind in ("cities", "counties"):
        docs = {}
        for path in sorted(DATA_DIR.glob(f"{kind}-*.json")):
            doc = json.loads(path.read_text())
            docs[doc["fiscalYear"]] = doc
        added = population_check.fix_swaps(docs, dof, kind)
        for fy, doc in docs.items():
            write_json(DATA_DIR / f"{kind}-{fy}.json", doc, separators=(",", ":"))
        part = index[kind]
        part["corrections"] = part.get("corrections", []) + added
        part["populationCheck"] = population_check.check(docs, dof, kind)
    write_index({"cities": index["cities"], "counties": index["counties"]})


def write_json(path: Path, doc: dict, **dump_kw) -> bool:
    """Write doc unless the file already holds the same data apart from
    generatedAt, so a monthly run with no new numbers commits nothing."""
    try:
        old = json.loads(path.read_text())
    except (OSError, ValueError):
        old = None
    strip = lambda d: {k: v for k, v in d.items() if k != "generatedAt"}
    if old is not None and strip(old) == strip(json.loads(json.dumps(doc))):
        return False
    path.write_text(json.dumps(doc, ensure_ascii=False, **dump_kw))
    return True


def write_index(parts: dict):
    path = DATA_DIR / "index.json"
    index = json.loads(path.read_text()) if path.exists() else {"schema": 1}
    index.update(parts)
    index["generatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_json(path, index, indent=1)


# ---------------------------------------------------------------------- geo
def cmd_geo(city_names: list[str] | None = None):
    """City centroids for the map, from CDTFA's city boundary layer.

    Points are keyed by the State Controller's spelling of each city, matched
    case-insensitively (CDTFA writes "Carmel-by-the-Sea", SCO
    "Carmel-By-The-Sea") plus the alias list for genuinely different names.
    """
    try:
        data = get_json(CITY_POINTS_LAYER, {
            "where": "CITY <> 'Unincorporated'", "outFields": "COUNTY,CITY,Shape__Area",
            "returnGeometry": "false", "returnCentroid": "true", "outSR": "4326",
            "resultRecordCount": "2000", "f": "json"})
        best = {}
        for f in data["features"]:
            a, c = f["attributes"], f.get("centroid") or {}
            key = a["CITY"]
            if "x" in c and (key not in best or best[key][0] < a["Shape__Area"]):
                best[key] = (a["Shape__Area"], round(c["x"], 4), round(c["y"], 4),
                             a["COUNTY"].replace(" County", ""))
        reverse = {v.lower(): k for k, v in CITY_ALIASES.items()}
        sco = {n.lower(): n for n in (city_names or [])}
        points, unmatched = {}, []
        for name, (_a, lon, lat, county) in sorted(best.items()):
            key = reverse.get(name.lower()) or sco.get(name.lower()) or name
            if city_names and key not in sco.values():
                unmatched.append(name)
            points[key] = [lon, lat, county]
        if len(points) < 450:
            raise RuntimeError(f"only {len(points)} city points")
        if city_names:
            missing = sorted(set(city_names) - set(points))
            if missing or unmatched:
                log(f"  city points: no match for SCO {missing}; CDTFA-only {unmatched}")
        GEO_DIR.mkdir(parents=True, exist_ok=True)
        (GEO_DIR / "city-points.json").write_text(json.dumps({
            "source": "California Department of Tax and Fee Administration — city boundaries (centroids)",
            "url": CITY_POINTS_LAYER.rsplit("/query", 1)[0],
            "points": points}, ensure_ascii=False, separators=(",", ":")))
        log(f"city points: {len(points)}")
    except Exception as exc:  # the map keeps the previous points file
        log(f"warning: city points not refreshed: {exc}")


def latest_city_names() -> list[str]:
    try:
        idx = json.loads((DATA_DIR / "index.json").read_text())
        fy = idx["cities"]["years"][0]
        return [e[0] for e in json.loads((DATA_DIR / f"cities-{fy}.json").read_text())["entities"]]
    except Exception:
        return []


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["all", "cities", "counties", "geo", "populations"])
    p.add_argument("--offline", action="store_true", help="populations: use the saved DOF estimates")
    args = p.parse_args(argv)
    parts = {}
    if args.what in ("all", "cities"):
        parts["cities"] = run_kind("cities")
    if args.what in ("all", "counties"):
        parts["counties"] = run_kind("counties")
    if parts:
        write_index(parts)
    if args.what in ("all", "geo"):
        cmd_geo(latest_city_names())
    if args.what == "populations":
        cmd_populations(fetch=not args.offline)


if __name__ == "__main__":
    main()
