import { loadSourceCheck, describe } from "./source-check.js";

let check = null;
const get = id => document.getElementById(id);
const unique = values => [...new Set(values)].sort();
const selectedSystems = row => row.matchedModels?.length ?? row.systems;
const sumSystems = rows => rows.reduce((total, row) => total + selectedSystems(row), 0);
const normalize = text => text.toLowerCase().replace(/[^a-z0-9]/g, "");
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const money = cents => cents == null ? "Price unstated" : dollars.format(cents / 100);
const date = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
const numberOf = (n, singular, plural = singular + "s") => n + " " + (n === 1 ? singular : plural);

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function link(text, url) {
  const a = el("a", text);
  a.href = url;
  return a;
}
function basis(row) {
  if (row.amountCents === null) return "No stated price";
  if (row.ceiling) return "Maximum";
  return { Approval: "Approved amount", Award: "Contract value", Order: "Order total", Agreement: "Schedule subtotal" }[row.stage];
}

const unlocated = "Site unspecified";
function siteLabel(place) {
  return place ? place.city + " · " + place.name : unlocated;
}
function showRecord(row, agency, open) {
  const details = el("details", undefined, "entry");
  details.open = open;
  const summary = el("summary");
  function column(cls, label, text) {
    const col = el("span", undefined, cls);
    col.append(el("strong", label), el("small", text));
    summary.append(col);
    return col;
  }
  column("date", date.format(new Date(row.date)), row.stage);
  column("supplier", row.vendor, row.buyer);
  const description = column("description", row.title, [row.family, row.kind, numberOf(row.systems, "system")].join(" · "));
  if (row.matchedModels) {
    description.append(el("small", row.matchedModels[0] + " · " + selectedSystems(row) + " of " + row.systems + " selected"));
  }
  description.append(el("span", siteLabel(row.place) + " · " + row.locationBasis, "place"));
  column("amount", money(row.amountCents), row.amountCents === null ? row.ref : basis(row));
  const body = el("div", undefined, "breakdown");
  body.append(el("p", agency + " · " + row.ref), el("p", row.note));
  if (row.place?.address) {
    const address = row.place.address + ", " + row.place.city + ", CA.";
    body.append(el("p", [address, row.place.detail].filter(Boolean).join(" ")));
  }
  if (row.followUp) {
    const limit = row.followUp.ceilingCents;
    body.append(el("p", (limit ? "Later reported ceiling " + money(limit) + ". " : "") + row.followUp.text));
  }
  if (row.lines) {
    const list = el("dl");
    function item(label, cents, cls) {
      const line = el("div", undefined, cls);
      line.append(el("dt", label), el("dd", money(cents)));
      list.append(line);
    }
    for (const [label, cents] of row.lines) item(label, cents);
    item(basis(row), row.amountCents, "sum");
    if (row.capCents) item("Separate agreement ceiling", row.capCents);
    body.append(list);
  }
  body.append(link("Source · " + row.ref, row.source));
  if (row.context) body.append(link(row.capCents ? "Pricing schedule" : "Staff report", row.context));
  if (row.locationSource) body.append(link("Location evidence", row.locationSource));
  if (row.place?.citySource && row.place.citySource !== row.locationSource) {
    body.append(link("Lab location", row.place.citySource));
  }
  if (row.followUp) body.append(link("Additional evidence", row.followUp.source));
  const verified = describe(check, [row.buyer, row.date, row.ref].join(" | "), row.amountCents === null ? "Supplier" : "Supplier and amount");
  if (verified) body.append(el("p", verified, "source-check"));
  details.append(summary, body);
  return details;
}

function compare(rows, buyers, sites, measure, pick) {
  const table = get("matrix"), axis = get("axis").value;
  const records = measure === "records";
  const title = { buyer: "Agency", family: "Technique", site: "Lab or destination", stage: "Document stage" }[axis];
  const metric = records ? "records" : "systems named";
  table.replaceChildren();
  table.setAttribute("aria-label", title + " by supplier, " + metric);
  if (!rows.length) {
    get("legend").textContent = "No records match. Reset the filters or try another keyword.";
    return;
  }
  const vendors = unique(rows.map(r => r.vendor));
  const head = table.createTHead().insertRow();
  for (const name of [title, ...vendors]) {
    const th = el("th", name);
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  const cells = [];
  const groups = unique(rows.map(r => r[axis]));
  if (axis === "site") groups.sort((a, b) => siteLabel(sites[a]).localeCompare(siteLabel(sites[b])));
  for (const group of groups) {
    const place = axis === "site" && sites[group];
    const label = axis === "site" ? siteLabel(place) : group;
    const tr = body.insertRow(), th = el("th", place ? place.city : label);
    if (place) th.append(el("small", place.name + " · " + place.buyer));
    th.scope = "row";
    if (axis === "buyer") th.title = buyers[group];
    tr.append(th);
    for (const vendor of vendors) {
      const cell = tr.insertCell();
      const matches = rows.filter(r => r[axis] === group && r.vendor === vendor);
      if (!matches.length) { cell.textContent = "—"; continue; }
      const n = records ? matches.length : sumSystems(matches);
      const button = el("button", n, n ? "" : "zero");
      button.type = "button";
      button.setAttribute("aria-label", [label, vendor, numberOf(n, records ? "record" : "system")].join(", "));
      button.onclick = () => pick(axis, group, vendor);
      cell.append(button);
      cells.push({button, n});
    }
  }
  const max = Math.max(1, ...cells.map(c => c.n));
  for (const {button, n} of cells) {
    button.style.setProperty("--wash", "hsl(207 78% " + (96 - 30 * n / max) + "%)");
  }
  const locationHint = axis === "site" ? "Cities come from mailing addresses or agency lab records. " : "";
  get("legend").textContent = locationHint + (records
    ? "One record per supplier and action or order. One record can cover several systems."
    : "A zero marks a service or accessory record with no new systems.") +
    " A dash means no matching record. Darker cells show higher counts in this selection. Select a number to see its sources.";
}

function download(rows, buyers) {
  const decimal = n => n == null ? "" : (n / 100).toFixed(2);
  const output = [["Date", "Agency", "Reference", "Stage", "Supplier", "Technique", "Scope", "Systems named",
    "Description", "Document amount USD", "Amount basis", "Separate agreement ceiling USD", "Breakdown USD",
    "Notes", "Source", "Supporting document", "Lab or destination", "City", "Delivery address",
    "Location evidence", "Location source", "City source", "New system receipt", "Additional evidence",
    "Additional source", "Later reported ceiling USD", "System models in document", "Selected systems", "Selected model"]];
  for (const r of rows) {
    output.push([r.date, buyers[r.buyer], r.ref, r.stage, r.vendor, r.family, r.kind, r.systems, r.title,
      decimal(r.amountCents), basis(r), decimal(r.capCents),
      (r.lines || []).map(([name, cents]) => name + " " + decimal(cents)).join(" | "), r.note, r.source, r.context || "",
      r.place?.name || "", r.place?.city || "", r.place?.address || "", r.locationBasis,
      r.place ? r.locationSource || r.source : "", r.place ? r.place.citySource || r.source : "",
      r.systems ? "Unverified" : "Not applicable", r.followUp?.text || "", r.followUp?.source || "",
      decimal(r.followUp?.ceilingCents), (r.systemModels || []).join(" | "), selectedSystems(r),
      r.matchedModels?.[0] || ""]);
  }
  const quote = value => '"' + String(value).replaceAll('"', '""') + '"';
  const csv = output.map(row => row.map(quote).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], {type: "text/csv;charset=utf-8"}));
  const a = link("Download", url);
  a.download = "california-local-instruments.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function setup({buyers, sites, records}) {
  const fields = ["buyer", "family", "vendor", "kind", "year", "site", "stage", "locationBasis"];
  const rows = records.map(r => ({
    ...r, year: r.date.slice(0, 4), site: r.site || "unknown", place: sites[r.site],
    search: [r.ref, r.vendor, r.family, r.buyer, buyers[r.buyer], r.stage, r.title, r.note,
      r.locationBasis, siteLabel(sites[r.site]), sites[r.site]?.address, r.followUp?.text,
      ...(r.lines || []).map(([label]) => label)].filter(Boolean).map(normalize)
  })).sort((a,b) => b.date.localeCompare(a.date));
  for (const field of fields) {
    const values = unique(rows.map(row => row[field]));
    if (field === "year") values.reverse();
    const label = value => field === "site" ? siteLabel(sites[value]) : value;
    if (field === "site") values.sort((a, b) => label(a).localeCompare(label(b)));
    for (const value of values) get(field).add(new Option(label(value), value));
    get(field).onchange = draw;
  }
  const model = get("model");
  const stages = { Order: "on purchase orders", Agreement: "in signed agreements", Award: "in awards", Approval: "in approvals" };
  for (const name of unique(rows.flatMap(r => r.systemModels || []))) model.add(new Option(name, name));
  model.onchange = draw;
  const destination = get("destination");
  destination.checked = new URLSearchParams(location.search).get("destination") === "1";
  destination.onchange = draw;
  let measure = "systems";
  function draw() {
    const terms = get("query").value.split(/\s+/).map(normalize).filter(Boolean);
    const matches = rows.filter(r => fields.every(key => !get(key).value || get(key).value === r[key])
      && (!destination.checked || (r.systems > 0 && r.place?.address &&
        ["PO ship-to", "Contract delivery"].includes(r.locationBasis)))
      && terms.every(term => r.search.some(field => field.includes(term))));
    // Keep the original action intact. A PO can bundle several models at one price.
    const subset = model.value ? matches.flatMap(row => {
      const matchedModels = row.systemModels?.filter(name => name === model.value);
      return matchedModels?.length ? [{...row, matchedModels}] : [];
    }) : matches;
    get("scope").hidden = !model.value && !terms.length;
    get("scope").textContent = model.value
      ? "Counts include the selected model only. Prices cover the full document."
      : "Search counts whole records and includes notes on older equipment and proposals. Use System model for documented models only.";
    get("counts").textContent = [
      numberOf(sumSystems(subset), "system") + " named", numberOf(subset.length, "supplier record"),
      numberOf(unique(subset.map(r => r.buyer)).length, "agency", "agencies"),
      numberOf(sumSystems(subset.filter(r => !r.place)), "system") + " without a named site"
    ].join(" · ");
    get("stages").textContent = sumSystems(subset)
      ? Object.entries(stages).map(([stage, text]) => sumSystems(subset.filter(r => r.stage === stage)) + " " + text).join(" · ")
      : subset.length ? "Only service or accessory records match." : "";
    compare(subset, buyers, sites, measure, (axis, group, vendor) => {
      get(axis).value = group;
      get("vendor").value = vendor;
      showEvidence();
    });
    get("entries").replaceChildren(...subset.map(r => showRecord(r, buyers[r.buyer], subset.length === 1)));
    if (!subset.length) get("entries").append(el("p", "No matching records."));
    get("download").disabled = !subset.length;
    get("download").onclick = () => download(subset, buyers);
  }
  function showEvidence() {
    draw();
    get("sources").focus({preventScroll: true});
    get("evidence").scrollIntoView({block: "start"});
  }
  get("filters").onsubmit = event => event.preventDefault();
  function resetFilters() {
    destination.checked = false;
    for (const field of [...fields, "query", "model"]) get(field).value = "";
  }
  get("filters").onreset = event => {
    event.preventDefault();
    resetFilters();
    draw();
  };
  get("query").oninput = draw;
  get("axis").onchange = draw;
  for (const id of ["systems", "records"]) {
    get(id).onclick = () => {
      measure = id;
      get("systems").setAttribute("aria-pressed", String(id === "systems"));
      get("records").setAttribute("aria-pressed", String(id === "records"));
      draw();
    };
  }
  get("example").onclick = () => {
    resetFilters();
    get("query").value = "LCMS-8060";
    showEvidence();
  };
  draw();
  get("status").hidden = true;
  get("explorer").hidden = false;
}
try {
  const [response, sourceCheck] = await Promise.all([fetch("data/lab/local-procurement.json"), loadSourceCheck()]);
  check = sourceCheck;
  if (!response.ok) throw Error(response.status);
  setup(await response.json());
} catch {
  get("status").textContent = "Local records could not be loaded. Reload to try again.";
}
