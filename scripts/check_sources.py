#!/usr/bin/env python3
"""Open every source cited on the analytical chemistry research pages and check
that it still says what the site says.

  python scripts/check_sources.py            # update data/lab/source-check.json
  python scripts/check_sources.py --report   # print the results, write nothing

What is checked
  listing   each campus instrument: its maker and model on the page it cites
  figure    each company revenue figure: the number in one of the company's filings
  purchase  each local order or award: the supplier and amount in the cited document
            (with the page number, when the citation gives one)
  product   the models a maker names for one product line, on that maker's cited pages
  link      each supporting document of a local record opens

Results
  found        everything looked for is in the source
  page         a purchase is in the document, but not on the cited page
  missing      the source opened, but something looked for isn't in it
  reviewed     the source blocks automated requests, and a person or assistant
               read it by other means on the date in data/lab/source-reviews.json
  unreachable  the source couldn't be opened or read automatically

A result says whether the words are there. It can't show that the page describes
a working instrument, so a person still has to read the source before a listing
is added, changed or removed. Nothing is removed automatically.

Standard library, plus pdftotext (poppler-utils) for PDF files.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

LAB = Path(__file__).resolve().parent.parent / "data" / "lab"
OUT = LAB / "source-check.json"
AGENT = "ca-money source check (https://github.com/kogason2010/ca-money)"
MAX_BYTES = 250 * 1024 * 1024
STATUSES = ("found", "page", "reviewed", "missing", "unreachable")
REVIEWS = LAB / "source-reviews.json"

# Other names a source may use for a maker.
ALIASES = {
    "Thermo Fisher": ["Thermo", "Dionex", "Finnigan"],
    "HP": ["HP", "Hewlett", "Agilent"],
    "Agilent": ["Agilent", "Hewlett", "HP", "Varian"],
    "Applied Biosystems": ["Applied Biosystems", "ABI", "AB Sciex", "ABSciex", "Sciex"],
    "SCIEX": ["Sciex", "ABSciex", "AB Sciex", "Applied Biosystems"],
    "PerkinElmer": ["PerkinElmer", "Perkin Elmer", "Perkin-Elmer"],
    "Bio-Rad": ["Bio-Rad", "BioRad", "Bio Rad"],
    "Beckman Coulter": ["Beckman"], "Edinburgh Instruments": ["Edinburgh"],
    "GE": ["GE", "AKTA", "ÄKTA", "Cytiva", "Amersham"], "HORIBA": ["Horiba", "Jobin"],
    "Teledyne": ["Teledyne", "Isco", "CombiFlash"], "Micromass": ["Micromass", "Waters", "Quattro", "LCT"],
    "Varian": ["Varian", "Agilent", "Bruker"], "Evosep": ["Evosep"],
}
# Words in our descriptions that name a kind of instrument or detector, not a model.
GENERIC = set("""with and for the of in a an analytical preparative semi gradient binary quaternary system series model listed as
analyzer autosampler detector detection detectors sampler headspace pumps pump triple quadrupole single ion trap handheld powder
thin film diffractometer crystal rates probes probe optional imaging mass spectrometer spectrometry nitrogen analysis total carbon
flame graphite furnace reversed phase chiral columns funding small molecules soil diode array multiwavelength fluorescence
conductivity direct chemical ionization split source electrospray medium pressure desorption thermal purge odor port accurate
quad with new uv vis uv-vis pda dad fid ei ci ri esi apci atr lc ms hplc uplc uhplc gc gc-ms lc-ms lc-ms/ms gc-ms/ms gc-ms/fid tof tof/tof
nc tn chns etd fraction collector mhz max and platform solid-state solid hcn quality
qtof esi-qtof nanolc-ms msd msd-n maldi maldi-tof ms/ms semi-preparative accurate-mass elsd ft-raman ftir""".split())


# ------------------------------------------------------------------ matching
def plain(text: str) -> str:
    """Without accents or trademark signs, so ÄKTA is AKTA and "Orbitrap™ Astral" is "Orbitrap Astral"."""
    text = re.sub("[™®℠©]", " ", text)
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def flexible(term: str) -> re.Pattern:
    """Match a name however it is spaced, hyphenated or ordered.

    "LC-2030" finds "LC 2030" and "2030 LC", "FlashSmart" finds "Flash Smart", and
    "GCMS-QP2010" finds "QP2010", which identifies the model without the prefix.
    """
    def spaced(text):
        runs = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|\+", plain(text))
        return r"(?<![^\W_])" + r"[\W_]{0,3}".join(map(re.escape, runs)) + r"(?!\d)"

    ways = [spaced(term)]
    first, dash, rest = term.partition("-")
    if dash and re.search(r"\d", rest):
        ways.append(spaced(f"{rest} {first}"))
        if re.search(r"[A-Za-z]", rest) and re.search(r"\d{4}", rest):
            ways.append(spaced(rest))
    return re.compile("|".join(ways), re.I)


def model_terms(model: str) -> list[str]:
    """The model names and numbers in our description that a source should contain."""
    terms, previous = [], ""
    for word in re.sub(r"\([^)]*\)", " ", model).split():
        word = word.strip(",.;")
        named = word.lower() not in GENERIC and (re.search(r"\d", word) or word != word.lower())
        if named and len(word) < 3:                  # "Cary 60", "autoflex II": a short word means little by itself
            if previous:
                if terms and terms[-1] == previous:
                    terms.pop()
                terms.append(f"{previous} {word}")
        elif named:
            terms.append(word)
        previous = word if word.lower() not in GENERIC else ""
    return list(dict.fromkeys(terms))


def money_terms(cents: int) -> list[str]:
    dollars, rest = divmod(cents, 100)
    return [f"{dollars:,}.{rest:02d}"] if rest else [f"{dollars:,}"]


def figure_terms(millions: Decimal, currency: str) -> list[str]:
    """How a filing may print an amount we store in millions."""
    out = {f"{millions:,}"}
    if millions != millions.to_integral_value():
        out.add(f"{int(millions * 1000):,}")          # filed in thousands
    if currency == "JPY":
        out.add(f"{millions / 1000:,.1f}")            # billions of yen
    return sorted(out)


def has_number(text: str, term: str) -> bool:
    return re.search(r"(?<![\d.,])" + re.escape(term) + r"(?![\d]|[.,]\d)", text) is not None


def has_amount(text: str, term: str) -> bool:
    """Like has_number, but whole dollars may be printed with .00."""
    return has_number(text, term) or ("." not in term and has_number(text, term + ".00"))


# ------------------------------------------------------------------- claims
def makers(vendor) -> list[str]:
    values = vendor.values() if isinstance(vendor, dict) else [vendor]
    return list(dict.fromkeys(v for value in values for v in (value if isinstance(value, list) else [value])))


def claims() -> list[dict]:
    market = json.loads((LAB / "market-research.json").read_text(encoding="utf-8"), parse_float=Decimal)
    local = json.loads((LAB / "local-procurement.json").read_text(encoding="utf-8"))
    out = []
    for site in market["facilities"]:
        for vendor, technique, model, *extra in site["models"]:
            out.append({"kind": "listing", "key": f"{site['campus']} | {site['lab']} | {technique} | {model}",
                        "urls": [extra[0] if extra and extra[0] else site["url"]],
                        "makers": makers(vendor), "models": model_terms(model),
                        "listedAs": re.findall(r"listed as (\w+)", model)})
    for company in market["companies"]:
        urls = [url for _, url in company["sources"]]
        rows = [["Total", *company["company"]], [company["scope"], *company["segment"]]]
        rows += [row for group in company["groups"] for row in group["rows"]]
        for label, *values in rows:
            for period, value in zip(("prior", "period"), values):
                out.append({"kind": "figure", "key": f"{company['name']} | {label} | {company[period]}", "urls": urls,
                            "figure": figure_terms(Decimal(value), company["currency"])})
    for r in local["records"]:
        amounts = [cents for _, cents in r.get("lines", [])] or ([r["amountCents"]] if r["amountCents"] else [])
        out.append({"kind": "purchase", "key": f"{r['buyer']} | {r['date']} | {r['ref']}", "makers": [r["vendor"]],
                    "urls": [r["source"], *([r["context"]] if "context" in r and r.get("lines") else [])],
                    "amounts": [money_terms(c)[0] for c in amounts]})
        extra = [r.get("context"), r.get("locationSource"), r.get("followUp", {}).get("source")]
        extra.append(local["sites"][r["site"]].get("citySource") if r.get("site") else None)
        for url in dict.fromkeys(u.split("#")[0] for u in extra if u):
            out.append({"kind": "link", "key": url, "urls": [url]})
    products = json.loads((LAB / "product-lines.json").read_text(encoding="utf-8"))["companies"]
    for company, maker in products.items():
        for technique, models in maker["lines"].items():
            for model, source in models:
                out.append({"kind": "product", "key": f"{company} | {technique} | {model}", "urls": [maker["sources"][source - 1]["url"]],
                            "models": [re.sub(r" (Series|series|family)$", "", model)]})
    seen = Counter(c["key"] for c in out)
    # A figure can appear in two groups of the same company; one check is enough.
    unique = {c["key"]: c for c in out}
    assert all(n == 1 or unique[k]["kind"] in ("figure", "link") for k, n in seen.items()), "duplicate claim"
    return list(unique.values())


def check(claim: dict, pages_of) -> dict:
    """pages_of(url) -> (list of page texts, problem or None)"""
    docs, problems = [], []
    for url in claim["urls"]:
        pages, problem = pages_of(url.split("#")[0])
        if problem:
            problems.append(problem)
        else:
            docs.append((url, pages))
    if not docs:
        return {"status": "unreachable", "note": problems[0]}
    text = re.sub(r"\s+", " ", plain("\n".join(p for _, pages in docs for p in pages)))
    missing = [m for m in claim.get("makers", []) if not any(flexible(a).search(text) for a in ALIASES.get(m, [m]))]
    absent = [t for t in claim.get("models", []) if not flexible(t).search(text)]
    # "ExionLC (LC listed as ExcionLC)": the page's own spelling stands in for the one we corrected.
    if len(absent) > sum(bool(flexible(a).search(text)) for a in claim.get("listedAs", [])):
        missing += absent
    if "figure" in claim and not any(has_number(text, t) for t in claim["figure"]):
        missing.append(claim["figure"][0])
    missing += [a for a in claim.get("amounts", []) if not has_amount(text, a)]
    if missing:
        # Without every source, something absent may be in the one that didn't open.
        return {"status": "unreachable" if problems else "missing", "note": "; ".join([f"not found: {', '.join(missing)} in {len(text):,} characters", *problems])}
    if claim["kind"] == "purchase" and claim.get("amounts"):
        cited = [(url, pages, re.search(r"#page=(\d+)", url)) for url, pages in docs]
        on_page = [a for url, pages, n in cited if n for a in claim["amounts"]
                   if int(n[1]) <= len(pages) and has_amount(pages[int(n[1]) - 1], a)]
        if any(n for _, _, n in cited) and not on_page:
            where = sorted({i + 1 for _, pages, _ in cited for i, p in enumerate(pages) for a in claim["amounts"] if has_amount(p, a)})
            return {"status": "page", "note": f"amount is on page {', '.join(map(str, where[:6]))}"}
    return {"status": "found"}


def reviewed(claim: dict, result: dict, reviews: dict) -> dict:
    """Use the dated manual reading of a page that automated requests can't open."""
    if result["status"] != "unreachable":
        return result
    for url in claim["urls"]:
        review = reviews.get(url.split("#")[0])
        if review and claim["key"] not in review.get("except", []):
            return {"status": "reviewed", "note": result["note"], "reviewed": review["date"]}
    return result


# ----------------------------------------------------------------- fetching
def to_pages(body: bytes, content_type: str, url: str) -> list[str]:
    if body[:1024].lstrip().startswith(b"%PDF"):
        if not shutil.which("pdftotext"):
            raise ValueError("pdftotext isn't installed")
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(body)
            f.flush()
            done = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=300)
        pages = done.stdout.decode("utf-8", "replace").split("\f")
        if len("".join(pages).strip()) < 200:
            raise ValueError("the PDF has no readable text")
        return pages
    if "html" not in content_type and "text" not in content_type and "xml" not in content_type:
        raise ValueError(f"unexpected file type {content_type or 'unknown'}")
    charset = re.search(r"charset=([\w-]+)", content_type)
    text = body.decode(charset[1] if charset else "utf-8", "replace")
    guarded = re.search(r"_Incapsula_Resource|captcha-delivery\.com|/cdn-cgi/challenge-platform|<title>Just a moment", text, re.I)
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(?s)<!--.*?-->", " ", text)
    text = re.sub(r"""(?is)<img\b[^>]*?\balt=(["'])(.*?)\1[^>]*>""", r" \2 ", text)   # captions can name the instrument
    text = html.unescape(re.sub(r"</?(?:sup|sub|span|b|i|em|strong|a|font)\b[^>]*>", "", text, flags=re.I))
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))
    # Normal pages carry the same scripts, so only a nearly empty page counts as a bot check.
    if guarded and len(text.strip()) < 1500:
        raise ValueError("the site asked for a check that only a browser can pass")
    if len(text.strip()) < 200:
        raise ValueError("the page has no readable text without a browser")
    return [text]


def fetch(url: str, attempts: int = 2) -> tuple[list[str], str | None]:
    problem = ""
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,application/pdf,*/*"})
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = resp.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    return [], "the file is too large"
                return to_pages(body, resp.headers.get("Content-Type", ""), url), None
        except urllib.error.HTTPError as exc:
            problem = f"HTTP {exc.code}"
            if exc.code in (401, 403, 404, 410):
                break
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            problem = str(getattr(exc, "reason", exc))[:120]
        time.sleep(3 * (attempt + 1))
    return [], problem


def fetch_all(urls: list[str]) -> dict:
    by_host = defaultdict(list)
    for url in urls:
        by_host[urlsplit(url).hostname].append(url)

    def visit(group):                       # one request at a time to each site
        out = {}
        for i, url in enumerate(group):
            if i:
                time.sleep(1)
            out[url] = fetch(url)
        return out

    results = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for part in pool.map(visit, by_host.values()):
            results.update(part)
    return results


# ------------------------------------------------------------------- output
def summarize(items: list[dict], results: dict, today: str, previous: dict) -> dict:
    before = previous.get("results", {})
    out = {}
    for claim in items:
        r = {"kind": claim["kind"], **results[claim["key"]]}
        last = today if r["status"] in ("found", "page") else r.get("reviewed") or before.get(claim["key"], {}).get("lastFound")
        if last:
            r["lastFound"] = last
        out[claim["key"]] = r
    counts = {kind: {s: sum(r["kind"] == kind and r["status"] == s for r in out.values()) for s in STATUSES}
              for kind in ("listing", "figure", "purchase", "product", "link")}
    return {"schema": 1, "checkedAt": today, "counts": counts, "results": out}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="print the results without writing the file")
    args = ap.parse_args(argv)
    items = claims()
    urls = list(dict.fromkeys(u.split("#")[0] for c in items for u in c["urls"]))
    print(f"{len(items)} claims, {len(urls)} sources", file=sys.stderr)
    pages = fetch_all(urls)
    try:
        reviews = json.loads(REVIEWS.read_text(encoding="utf-8"))["pages"]
    except (OSError, ValueError):
        reviews = {}
    results = {c["key"]: reviewed(c, check(c, pages.__getitem__), reviews) for c in items}
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    doc = summarize(items, results, datetime.now(timezone.utc).strftime("%Y-%m-%d"), previous)
    for kind, counts in doc["counts"].items():
        print(f"{kind}: " + ", ".join(f"{n} {s}" for s, n in counts.items()))
    for claim in items:
        r = results[claim["key"]]
        if r["status"] not in ("found", "reviewed"):
            print(f"  {r['status']}: {claim['key']} ({r['note']}) {claim['urls'][0]}")
    if all(p for _, p in pages.values()):
        sys.exit("no source could be opened; keeping the previous results")
    if not args.report:
        OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
