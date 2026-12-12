"""Build a historical instrument procurement snapshot from the DGS 2012–15 CSV."""
import argparse
import csv
import json
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lab_companies import Matcher

VENDORS = ("Shimadzu", "Agilent Technologies", "Thermo Fisher Scientific", "Waters", "PerkinElmer", "Bruker")
# Use supplier-specific model patterns only in that supplier's records.
MODELS = {
    "Shimadzu": {
        "LC": r"\b(?:Nexera(?![\s-]+(?:UC|IC)\b)|Prominence|i-Series|LC[- ]?(?:10|20|30|40|20[3-6]0)[A-Z]*)\b",
        "SFC": r"\bNexera[\s-]+UC\b", "IC": r"\b(?:Nexera[\s-]+IC|HIC[- ]?(?:ESP|NS))\b",
        "LC-MS": r"\bLCMS[- ]?\d{4}[A-Z]*\b",
        "GC": r"\b(?:Nexis|GC[- ]?(?:2010|2014|2030))\b",
        "GC-MS": r"\bGCMS[- ]?(?:QP|TQ)[- ]?\d+",
        "TOC": r"\bTOC[- ]?[LV](?:[A-Z]+)?\b",
        "ICP-MS": r"\bICPMS[- ]?\d+", "ICP-OES": r"\bICPE[- ]?\d+",
        "UV-Vis": r"\bUV[- ]?(?:1[6789]|2[4679]|3[67])\d{2}",
        "FTIR": r"\b(?:IRTracer|IRSpirit|IRAffinity|FTIR[- ]?8\d{3})",
        "Atomic absorption": r"\bAA[- ]?(?:6|7)\d{3}",
        "XRF": r"\bEDX[- ]?[78]\d{2,3}",
    },
    "Agilent Technologies": {"LC": r"\b(?:Infinity(?:Lab)?|(?:1100|1200|1260|1290) Series)\b",
        "GC": r"\b(?:6890|7890|8890)[AB]?\b", "GC-MS": r"\b597[3579][A-Z]?\s*(?:MSD|mass selective detector)\b"},
    "Thermo Fisher Scientific": {"IC": r"\b(?:Dionex\s+)?(?:ICS[- ]?\d{3,4}|Integrion)\b",
        "LC": r"\b(?:Vanquish|UltiMate\s*3000)\b", "GC": r"\bTRACE\s+(?:GC|1[36]\d{2})\b",
        "ICP-MS": r"\biCAP\s+(?:Q|RQ|TQ)\b",
        "FTIR": r"\b(?:Nicolet[\s-]+6700|Tru[\s-]*Defender)\b",
        "Raman": r"\bFirst[\s-]*Defender[\s-]+RMX?\b"},
    "Waters": {"LC": r"\b(?:ACQUITY|Alliance\s+(?:HPLC|2695|e2695))\b"},
    "PerkinElmer": {"ICP-MS": r"\b(?:NexION|ELAN\s+(?:DRC|[69]\d{3}))\b",
        "ICP-OES": r"\b(?:Optima\s+\d{4}|Avio\s+\d{3})\b"},
    "Bruker": {"FTIR": r"\b(?:INVENIO|TENSOR\s+(?:27|37))\b", "XRF": r"\bS[128]\s+(?:TITAN|PUMA|TIGER)\b"},
}


def coupled_ms(short, separation):
    # Require a direct pairing. "Ion chromatograph and mass spectrometer"
    # may describe two instruments, whereas "IC-MS/MS" identifies one technique.
    sep = r"[-\s/\u2010-\u2014]"
    compact = rf"{short}{sep}*MS(?:\s*/\s*MS)?"
    full = rf"{separation}\s+chromatograph(?:y)?{sep}+(?:tandem{sep}+)?mass\s+spectromet(?:ers?|ry)"
    return rf"\b(?:{compact}|{full})\b"


TECHNIQUES = {
    "LC-MS": coupled_ms(r"(?:LC|HPLC|UHPLC|UPLC)", "liquid"),
    "GC-MS": coupled_ms("GC", "gas"),
    "IC-MS": coupled_ms("IC", "ion"),
    "MALDI-TOF": r"\bMALDI[- /]?TOF(?:[- /]?TOF)?(?:[- /]?MS)?\b(?:\s+(?:system\s+)?\(?mass spectromet(?:er|ry)\b\)?)?",
    "Mass spectrometry (other/unspecified)": r"\bmass spectromet(?:er|ry)\b",
    "Electrophoresis": r"\belectrophoresis\b",
    "ICP-MS": r"\bICP[- /\u2010-\u2014]*MS\b", "ICP-OES": r"\bICP[- /]*(?:OES|AES)\b",
    "SFC": r"\b(?:supercritical fluid chromatography|SFC system)\b",
    "IC": r"\bion chromatograph(?:y|s|ic)?\b", "TOC": r"\b(?:TOC|total organic carbon)\b",
    "LC": r"\b(?:HPLC|UHPLC|UPLC|liquid chromatograph(?:y|s|ic)?)\b",
    "GC": r"\b(?:GC|gas chromatograph(?:y|s|ic)?)\b",
    "FTIR": r"\bFT[- ]?IR\b", "UV-Vis": r"\bUV[- /]?VIS(?:IBLE)?\b",
    "Raman": r"\bRaman\s+(?:spectrometers?|spectroscopy|microscopes?)\b",
    "XRF": r"\b(?:XRF|X-ray fluorescence)\b", "Atomic absorption": r"\batomic absorption\b",
}
MIXED, UNKNOWN = "Multiple families", "Unclassified"

def classify(vendor, description):
    families = set()
    remaining = description
    for family, pattern in TECHNIQUES.items():
        if re.search(pattern, remaining, re.I):
            families.add(family)
            remaining = re.sub(pattern, " ", remaining, flags=re.I)
    explicit = families.copy()
    for family, pattern in MODELS[vendor].items():
        if re.search(pattern, description, re.I):
            families.add(family)
    # Model names can identify both parts of one coupled system. Preserve two
    # separately named techniques (e.g. "HPLC and LC-MS") after phrase matching.
    for coupled, base in (("GC-MS", "GC"), ("LC-MS", "LC"), ("IC-MS", "IC")):
        if coupled in families and not {coupled, base} <= explicit:
            families.discard(base)
    if len(families) == 1:
        return families.pop()
    return MIXED if families else UNKNOWN

def price_cents(raw):
    value = raw.strip().replace("$", "").replace(",", "")
    if value.startswith("(") and value.endswith(")"):
        value = "-" + value[1:-1]
    try:
        cents = Decimal(value) * 100
        return int(cents) if cents.is_finite() and cents == cents.to_integral_value() else None
    except InvalidOperation:
        return None

def build(rows):
    match = Matcher()
    required = {"Supplier Name", "Item Name", "Item Description", "Total Price", "Department Name", "Purchase Order Number", "Fiscal Year"}
    if missing := required - set(rows.fieldnames or []):
        raise ValueError(f"Missing CSV columns: {sorted(missing)}")
    cells = defaultdict(lambda: {"lines": 0, "cents": 0, "unpriced": 0, "example": None})
    explicit_examples = set()
    scanned = 0
    for row in rows:
        scanned += 1
        vendor = match(row["Supplier Name"] or "")
        if vendor not in VENDORS:
            continue
        description = " ".join(dict.fromkeys(s.strip() for s in (row["Item Name"] or "", row["Item Description"] or "") if s.strip()))
        family = classify(vendor, description)
        key = vendor, family, row["Fiscal Year"], row["Department Name"]
        cell = cells[key]
        cell["lines"] += 1
        cents = price_cents(row["Total Price"] or "")
        if cents is None:
            cell["unpriced"] += 1
        else:
            cell["cents"] += cents
        # Prefer an example that actually names the technique over a model-only match.
        if description and key not in explicit_examples:
            explicit = family in TECHNIQUES and re.search(TECHNIQUES[family], description[:200], re.I)
            if explicit or not cell["example"]:
                cell["example"] = [row["Purchase Order Number"], description[:200]]
            if explicit:
                explicit_examples.add(key)
    if not cells:
        raise ValueError("No selected suppliers found")
    return {"scanned": scanned, "vendors": VENDORS, "families": [*TECHNIQUES, MIXED, UNKNOWN],
            "cells": [[*key, val] for key, val in sorted(cells.items())]}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    csv.field_size_limit(4 * 1024 * 1024)
    with args.csv.open(encoding="utf-8-sig", errors="replace", newline="") as source:
        data = build(csv.DictReader(source))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Scanned {data['scanned']} rows and retained {sum(c[-1]['lines'] for c in data['cells'])} supplier lines.")
