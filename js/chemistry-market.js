import { countyMap } from "./facility-map.js";
import { loadSourceCheck, caution, overall } from "./source-check.js";

let check = null;

const el = (tag, text) => {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  return item;
};
const byId = id => document.getElementById(id);
const minus = text => String(text).replace("-", "−");
const percent = n => minus((n * 100).toFixed(1)) + "%";
const unique = values => [...new Set(values)].sort();
const addOptions = (id, values) => values.forEach(v => byId(id).add(new Option(v, v)));
function header(table, labels) {
  const row = table.createTHead().insertRow();
  for (const label of labels) { const th = el("th", label); th.scope = "col"; row.append(th); }
}
function link(label, url) {
  const a = el("a", label);
  a.href = url;
  return a;
}
const growth = ([prior, current]) => prior ? percent(current / prior - 1) : "—";
function showFiling(company) {
  const { currency, segment, groups, external = segment } = company;
  const millions = byId("unit").value === "millions";
  // Keep each table to the precision its source gives (¥190.5B beside ¥203.0B, not ¥203B).
  const places = values => Math.max(0, ...values.map(v => (String(millions ? v : v / 1000).split(".")[1] || "").length));
  const money = (amount, digits = places([amount])) => (amount < 0 ? "−" : "") + (currency === "JPY" ? "¥" : "$") +
    Math.abs(millions ? amount : amount / 1000).toLocaleString("en-US",
      { minimumFractionDigits: Math.min(3, digits), maximumFractionDigits: 3 }) +
    (millions ? "M" : "B");
  const host = byId("filing");
  const summary = el("div");
  summary.className = "totals";
  function total(label, values, detail) {
    const item = el("div");
    item.append(el("span", label), el("strong", money(values[1], places(values))),
      el("span", money(values[0], places(values)) + " prior year · " + growth(values) + " growth"));
    if (detail) item.append(el("span", detail));
    summary.append(item);
  }
  total("Worldwide company revenue", company.company);
  if (segment[1] !== company.company[1] || company.external) {
    const companyShare = percent(external[1] / company.company[1]) + " of company revenue";
    total(company.scope, segment, company.external ? "" : companyShare);
    if (company.external) total("Segment sales to external customers", external, companyShare);
  }
  host.replaceChildren(el("h3", company.name + " · " + company.ticker),
    el("p", "Fiscal year ended " + company.period + " · " + currency + " · Worldwide"),
    summary, el("p", company.insight));
  for (const group of groups) {
    const companyWide = group.basis === "company";
    const basis = companyWide ? company.company : segment;
    const wrap = el("div"), table = el("table");
    wrap.className = "scroll"; wrap.append(table);
    table.append(el("caption", group.name));
    header(table, ["Business or region", company.prior, company.period, "YoY growth",
      "Share of " + money(basis[1]), "Mix change"]);
    const body = table.createTBody(), digits = places(group.rows.flatMap(([, a, b]) => [a, b]));
    for (const [name, prior, current] of group.rows) {
      const tr = body.insertRow(), th = el("th", name);
      th.scope = "row"; tr.append(th);
      const share = basis[1] ? current / basis[1] : null;
      const change = share !== null && basis[0] ? Math.round(1000 * (share - prior / basis[0])) / 10 : null;
      const delta = change === null ? "—" : (change > 0 ? "+" : "") + minus((change || 0).toFixed(1)) + " pp";
      for (const text of [money(prior, digits), money(current, digits), growth([prior, current]), share === null ? "—" : percent(share), delta]) {
        const td = tr.insertCell(); td.className = "num"; td.textContent = text;
        td.dataset.label = table.tHead.rows[0].cells[td.cellIndex].textContent;
      }
      if (share !== null) {
        const track = el("span"), bar = el("span");
        track.className = "mix"; track.setAttribute("aria-hidden","true");
        bar.style.width = percent(share); track.append(bar); tr.cells[4].append(track);
      }
    }
    host.append(wrap);
    if (group.note) host.append(el("p", group.note));
  }
  const sources = el("p"); sources.id = "sources";
  for (const [label, url] of company.sources) sources.append(link(label, url));
  host.append(sources);
  const labels = [["Total"], [company.scope], ...groups.flatMap(g => g.rows)].map(r => r[0]);
  const keys = unique(labels.flatMap(label => [company.prior, company.period].map(year => [company.name, label, year].join(" | "))));
  const verified = overall(check, keys, "figure", "figures");
  if (verified) host.append(el("p", verified));
}
const normalize = value => value.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]/g, "");
const facilityCount = rows => new Set(rows.map(r => r.id)).size;
const quantity = (n, one, many) => n + " " + (n === 1 ? one : many);

function modelRecords(sites) {
  // A single front end can use one vendor's pumps and another's autosampler.
  // Never infer a component from another instrument listed by the same lab.
  return sites.flatMap((site, id) => site.models.map(([supplier, tech, model, source, report]) => {
    const coupled = tech === "LC-MS";
    const lc = coupled && supplier.LC ? [supplier.LC].flat() : [];
    const ms = coupled && supplier.MS ? [supplier.MS] : [];
    const vendors = coupled ? unique([...lc, ...ms]) : [supplier];
    const front = lc.join(" + ") || "Unspecified";
    const detector = ms[0] || "Unspecified";
    const label = !coupled ? supplier : front === detector ? front + " (LC and MS)"
      : front + " (LC) · " + detector + " (MS)";
    return {
      key: [site.campus, site.lab, tech, model].join(" | "),
      id, campus: site.campus, lab: site.lab, county: site.county, vendors, LC: lc, MS: ms,
      front, detector, label, tech, model, url: source || site.url,
      basis: report?.type || "Listing only", years: report?.years || [], note: report?.note || "",
      search: [site.campus, site.lab, site.county, new URL(site.url).hostname.split(".").at(-2),
        ...vendors, tech, model, ...(report?.years || []).map(String)].map(normalize)
    };
  })).sort((a, b) => a.campus.localeCompare(b.campus) || a.lab.localeCompare(b.lab) || a.model.localeCompare(b.model));
}

function exportModels(rows) {
  const lines = [["Campus", "Facility", "County", "Technique", "Model", "Listed brands",
    "LC suppliers in LC-MS", "MS supplier in LC-MS", "Source", "Campus evidence", "Purchase or acquisition years", "Evidence note"]];
  for (const r of rows) {
    lines.push([r.campus, r.lab, r.county, r.tech, r.model, r.vendors.join(" | "),
      r.LC.join(" | "), r.MS.join(" | "), r.url, r.basis, r.years.join(" | "), r.note]);
  }
  const quote = value => '"' + value.replaceAll('"', '""') + '"';
  const csv = lines.map(line => line.map(quote).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], {type:"text/csv;charset=utf-8"}));
  const a = link("Download", url);
  a.download = "california-instrument-listings.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function countyList(rows, selected, select) {
  const counts = new Map();
  for (const name of unique(rows.map(r => r.county))) {
    const matches = rows.filter(r => r.county === name);
    counts.set(name, { facilities: facilityCount(matches), listings: matches.length });
  }
  const ranked = [...counts].sort(([a, x], [b, y]) => y.facilities - x.facilities || a.localeCompare(b));
  const body = byId("county-list").tBodies[0];
  body.replaceChildren();
  if (!ranked.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = 3;
    cell.textContent = "No counties match these filters.";
  }
  for (const [name, {facilities, listings}] of ranked) {
    const tr = body.insertRow(), th = el("th"), button = el("button", name);
    button.type = "button";
    button.setAttribute("aria-pressed", String(name === selected));
    button.onclick = () => {
      select(name);
      [...body.querySelectorAll("button")].find(b => b.textContent === name)?.focus({preventScroll: true});
    };
    th.scope = "row";
    th.append(button);
    tr.append(th);
    const bar = tr.insertCell();
    bar.style.setProperty("--fraction", percent(facilities / ranked[0][1].facilities));
    bar.textContent = facilities;
    tr.insertCell().textContent = listings;
  }
  return counts;
}

function comparison(rows, axis, selected, part, pick) {
  const geo = byId("geo"), paired = axis === "pair";
  const title = paired ? "LC and MS supplier combinations" : "Supplier comparison";
  byId("matrix-title").textContent = title;
  geo.setAttribute("aria-label", title + " by distinct facility");
  geo.replaceChildren();
  if (!rows.length) {
    byId("matrix-note").textContent = "No listings match. Try a different county or reset the filters.";
    return;
  }
  byId("matrix-note").textContent = (paired
    ? "Each cell counts facilities by LC supplier (row) and MS supplier (column). Unspecified means the lab did not name that supplier."
    : "Each cell counts distinct facilities. A facility can appear under more than one supplier.") +
    " Select a count for model names and sources. A dash means no matching listing.";
  const rowKey = paired ? "front" : axis;
  const columns = r => paired ? [r.detector] : selected ? [selected] : part ? r[part] : r.vendors;
  const groups = unique(rows.map(r => r[rowKey]));
  const suppliers = unique(rows.flatMap(columns));
  // Put the most widely listed suppliers first, especially on a narrow screen.
  const reach = new Map(suppliers.map(v => [v, facilityCount(rows.filter(r => columns(r).includes(v)))]));
  suppliers.sort((a,b) => reach.get(b) - reach.get(a));
  header(geo, [paired ? "LC ↓ / MS →" : axis === "county" ? "County" : "Technique", ...suppliers]);
  const body = geo.createTBody();
  for (const group of groups) {
    const matches = rows.filter(r => r[rowKey] === group);
    const tr = body.insertRow(), th = el("th", group);
    th.scope = "row";
    tr.append(th);
    for (const supplier of suppliers) {
      const count = facilityCount(matches.filter(r => columns(r).includes(supplier)));
      const td = tr.insertCell();
      if (!count) { td.textContent = "—"; continue; }
      const button = el("button", count);
      button.type = "button";
      button.style.setProperty("--tint", "hsl(171 45% " + Math.max(55, 96 - count * 9) + "%)");
      const label = paired ? group + " LC, " + supplier + " MS" : group + ", " + supplier;
      button.setAttribute("aria-label", label + ", listed facilities: " + count);
      button.onclick = () => pick(group, supplier);
      td.append(button);
    }
  }
}

function evidence(rows) {
  const models = byId("models");
  models.replaceChildren();
  byId("export-models").disabled = !rows.length;
  byId("export-models").onclick = () => exportModels(rows);
  if (!rows.length) return;
  header(models, ["Campus and lab", "County", "Vendor", "Technique", "Model and source", "Campus evidence"]);
  const listings = models.createTBody();
  for (const r of rows) {
    const tr = listings.insertRow();
    for (const v of [r.campus + " · " + r.lab, r.county, r.label, r.tech]) tr.insertCell().textContent = v;
    const source = tr.insertCell();
    source.append(link(r.model, r.url));
    const warning = caution(check, r.key, "Model");
    if (warning) source.append(el("br"), el("small", warning));
    const result = tr.insertCell();
    result.textContent = [r.basis, ...r.years].join(" · ");
    if (r.note) result.append(el("br"), el("small", r.note));
  }
}

function setupFacilities(sites) {
  const records = modelRecords(sites);
  for (const field of ["tech", "county"]) addOptions(field, unique(records.map(r => r[field])));
  addOptions("vendor", unique(records.flatMap(r => r.vendors)));
  const county = byId("county"), axis = byId("axis"), tech = byId("tech");
  const component = byId("component"), vendor = byId("vendor"), query = byId("query");
  const clearPair = byId("clear-pair"), basis = byId("evidence-filter");
  let pair = null;
  function selectCounty(name) {
    county.value = county.value === name ? "" : name;
    draw();
  }
  const map = countyMap(new Set(sites.map(s => s.county)), selectCounty);

  function draw() {
    const terms = query.value.split(/\s+/).map(normalize).filter(Boolean);
    const coupled = tech.value === "LC-MS";
    byId("component-control").hidden = !coupled;
    if (!coupled) component.value = "";
    const part = component.value;
    clearPair.hidden = !pair;
    if (pair) clearPair.textContent = "Clear pairing · " + pair.lc + " LC × " + pair.ms + " MS";
    const candidates = records.filter(r => (!tech.value || tech.value === r.tech)
      && (!basis.value || r.basis === basis.value)
      && (!pair || (r.front === pair.lc && r.detector === pair.ms))
      && terms.every(q => r.search.some(field => field.includes(q))));
    const inCounty = r => !county.value || county.value === r.county;
    const omitted = part && !vendor.value ? candidates.filter(r => inCounty(r) && !r[part].length).length : 0;
    const statewide = candidates.filter(r => {
      const brands = part ? r[part] : r.vendors;
      return vendor.value ? brands.includes(vendor.value) : brands.length;
    });
    const rows = statewide.filter(inCounty);
    const counties = new Set(rows.map(r => r.county)).size;
    byId("count").textContent = quantity(rows.length, "model listing", "model listings") + " across " +
      quantity(facilityCount(rows), "facility", "facilities") + " in " + quantity(counties, "county", "counties") + "." +
      " " + rows.filter(r => r.basis === "Purchase reported").length + " with a reported purchase." +
      (omitted ? " Excluded " + omitted + " with no named " + part + " supplier." : "");
    byId("source-check").textContent = overall(check, rows.map(r => r.key), "listing", "listings");
    map(countyList(statewide, county.value, selectCounty), county.value);
    comparison(rows, axis.value, vendor.value, part, (group, supplier) => {
      if (axis.value === "pair") pair = {lc: group, ms: supplier};
      else {
        vendor.value = supplier;
        byId(axis.value).value = group;
      }
      draw();
      byId("evidence-title").focus({preventScroll: true});
      byId("evidence-title").scrollIntoView({block: "start"});
    });
    evidence(rows);
  }

  axis.onchange = () => {
    pair = null;
    if (axis.value === "pair") tech.value = "LC-MS";
    draw();
  };
  tech.onchange = () => {
    pair = null;
    if (axis.value === "pair" && tech.value !== "LC-MS") axis.value = "county";
    draw();
  };
  vendor.onchange = component.onchange = basis.onchange = () => { pair = null; draw(); };
  county.onchange = draw;
  query.oninput = draw;
  clearPair.onclick = () => { pair = null; draw(); axis.focus(); };
  byId("reset").onclick = () => {
    for (const field of [tech, vendor, county, query, component, basis]) field.value = "";
    axis.value = "county";
    pair = null;
    draw();
  };
  draw();
  if (location.hash === "#facilities") byId("facilities").scrollIntoView();
}
try {
  const [response, sourceCheck] = await Promise.all([fetch("data/lab/market-research.json"), loadSourceCheck()]);
  check = sourceCheck;
  if (!response.ok) throw Error(response.status);
  const {companies, facilities} = await response.json();
  addOptions("issuer", companies.map(c => c.name));
  byId("issuer").onchange = byId("unit").onchange = () => showFiling(companies.find(c => c.name === byId("issuer").value));
  showFiling(companies[0]); setupFacilities(facilities);
} catch { byId("error").textContent = "The market research data could not be loaded. Reload to try again."; }
