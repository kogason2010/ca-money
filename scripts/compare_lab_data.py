#!/usr/bin/env python3
"""Compare rebuilt lab payments with the published ones (used by lab-payments.yml).

  python scripts/compare_lab_data.py BEFORE_DIR AFTER_DIR

Same vendor rules, same source files: every published value must be identical.
Changed rules (companiesVersion), same source files: every payee counted before
must still be there with the same amount in every year and the same company,
and the total may only grow by the payees that were added. The differences are
printed for review.
Different source files: amounts can't be compared, so only a summary is printed.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

FIELDS = ("companies", "departments", "flows", "vendors", "accounts", "repeated", "totals")
INDEX_FIELDS = ("companyInfo", "purchaseTypes", "leftOut", "stats", "years")


def load(directory):
    directory = Path(directory)
    index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
    return index, {y["fiscalYear"]: json.loads((directory / y["file"]).read_text(encoding="utf-8")) for y in index["years"]}


def payees(years):
    """(fiscal year, payee name) -> (company, cents)"""
    return {(fy, name): (doc["companies"][c][0], cents) for fy, doc in years.items() for c, name, cents in doc["vendors"]}


def categories(index, years):
    out = defaultdict(int)
    for doc in years.values():
        for _, _, kind, cents in doc["flows"]:
            out[index["purchaseTypes"][kind][0]] += cents
    return out


def usd(cents):
    return f"${cents / 100:,.2f}"


def compare(before, after):
    """Returns (report lines, problems)."""
    (old_index, old), (new_index, new) = before, after
    lines = [f"Source totals {new_index['stats']}"]
    for fy, doc in new.items():
        was = old.get(fy, {}).get("totals", {}).get("cents", 0)
        now = doc["totals"]["cents"]
        lines.append(f"{fy}: {usd(was)} -> {usd(now)} ({len(doc['companies'])} companies)")
    repeats = sorted(((c, n, fy, doc["companies"][i][0]) for fy, doc in new.items() for i, n, c in doc.get("repeated", [])),
                     key=lambda r: -abs(r[0]))
    lines.append("Largest amounts in lines that repeat another line in every column")
    lines += [f"  {fy} {name}: {n} lines, {usd(c)}" for c, n, fy, name in repeats[:25]]
    if new_index["sourceFiles"] != old_index["sourceFiles"]:
        return lines + ["::notice::Open FI$Cal files have changed. Skipping comparison with the older snapshot."], []
    problems = []
    if new_index["companiesVersion"] == old_index["companiesVersion"]:
        if old.keys() != new.keys():
            problems.append("the fiscal years differ")
        problems += [f"{fy} {f}" for fy in old if fy in new for f in FIELDS if old[fy].get(f) != new[fy].get(f)]
        # A newer build may report more, but whatever was published before must be the same.
        problems += [f"index {f}" for f in INDEX_FIELDS if f != "stats" and old_index.get(f) != new_index.get(f)]
        problems += [f"index stats {k}" for k, v in old_index["stats"].items() if new_index["stats"].get(k) != v]
        return lines, problems

    was, now = payees(old), payees(new)
    for key, value in was.items():
        if now.get(key) != value:
            problems.append(f"{key[0]} {key[1]}: {value} became {now.get(key)}")
    added = defaultdict(int)
    for key, (company, cents) in now.items():
        if key not in was:
            added[(company, key[1])] += cents
    lines.append(f"Payees added: {len(added)}, {usd(sum(added.values()))} over all years")
    lines += [f"  + {company}: {payee} {usd(cents)}" for (company, payee), cents in sorted(added.items(), key=lambda kv: -kv[1])]
    for fy, doc in new.items():
        extra = sum(cents for (year, payee), (_, cents) in now.items() if year == fy and (year, payee) not in was)
        change = doc["totals"]["cents"] - old.get(fy, {}).get("totals", {}).get("cents", 0)
        # Flow and payee sums are rounded separately, half a cent at most each.
        slack = (len(doc["flows"]) + len(old.get(fy, {}).get("flows", [])) + len(doc["vendors"])) / 2
        if abs(change - extra) > slack:
            problems.append(f"{fy}: the total changed by {usd(change)}, but the added payees account for {usd(extra)}")
    a, b = categories(old_index, old), categories(new_index, new)
    lines.append("Expense categories, all years")
    lines += [f"  {k}: {usd(a[k])} -> {usd(b[k])}" for k in sorted(set(a) | set(b))]
    lines.append("Considered and not counted, all years")
    lines += [f"  {g['label']}: {usd(sum(g['cents'].values()))} ({', '.join(g['payees'])})" for g in new_index.get("leftOut", [])]
    return lines, problems


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    report, bad = compare(load(sys.argv[1]), load(sys.argv[2]))
    print("\n".join(report))
    if bad:
        sys.exit("Rebuilt values differ from the published snapshot:\n  " + "\n  ".join(bad))
