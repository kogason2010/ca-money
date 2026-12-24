// Results of the monthly check that each source still says what these pages say
// (scripts/check_sources.py). Optional: without the file, nothing is shown.
export async function loadSourceCheck() {
  try {
    const response = await fetch("data/lab/source-check.json");
    return response.ok ? await response.json() : null;
  } catch { return null; }
}

const day = iso => new Date(iso + "T00:00:00Z").toLocaleDateString("en-US",
  { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

/** One sentence about a single claim, or "" when it wasn't checked. */
export function describe(check, key, thing) {
  const r = check?.results?.[key];
  if (!r) return "";
  const last = r.lastFound ? " Last confirmed " + day(r.lastFound) + "." : "";
  switch (r.status) {
    case "found": return thing + " found in the source on " + day(check.checkedAt) + ".";
    case "page": return thing + " found in the source on " + day(check.checkedAt) + ", but not on the linked page (" + r.note + ").";
    case "reviewed": return "Source read separately on " + day(r.reviewed) + ". It can't be checked automatically.";
    case "missing": return thing + " not found in the source on " + day(check.checkedAt) + ". The page may have changed." + last;
    default: return "The source didn't open automatically on " + day(check.checkedAt) + "." + last;
  }
}

/** Only what a reader should know before relying on a claim. */
export const caution = (check, key, thing) =>
  ["missing", "unreachable", "page"].includes(check?.results?.[key]?.status) ? describe(check, key, thing) : "";

/** Totals for one kind of claim, for example every campus listing. */
export function overall(check, keys, one, many) {
  const results = keys.map(k => check?.results?.[k]).filter(Boolean);
  if (!results.length) return "";
  const n = status => results.filter(r => r.status === status).length;
  const parts = [(n("found") + n("page")) + " of " + results.length + " " + (results.length === 1 ? one : many)
    + " found in the linked sources"];
  if (n("reviewed")) parts.push(n("reviewed") + " read separately because the site blocks automated checks");
  if (n("missing")) parts.push(n("missing") + " not found");
  if (n("unreachable")) parts.push(n("unreachable") + " in sources that didn't open");
  return "Source check, " + day(check.checkedAt) + ": " + parts.join(", ") + ".";
}
