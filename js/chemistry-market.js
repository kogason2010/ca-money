const el = (tag, text) => {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  return item;
};
const byId = id => document.getElementById(id);
const percent = n => (n * 100).toFixed(1) + "%";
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
  const money = amount => (currency === "JPY" ? "¥" : "$") +
    (millions ? amount : amount / 1000).toLocaleString("en-US", { maximumFractionDigits: 3 }) +
    (millions ? "M" : "B");
  const host = byId("filing");
  const summary = el("div");
  summary.className = "totals";
  function total(label, values, detail) {
    const item = el("div");
    item.append(el("span", label), el("strong", money(values[1])),
      el("span", money(values[0]) + " prior year · " + growth(values) + " growth"));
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
    const body = table.createTBody();
    for (const [name, prior, current] of group.rows) {
      const tr = body.insertRow(), th = el("th", name);
      th.scope = "row"; tr.append(th);
      const share = basis[1] ? current / basis[1] : null;
      const change = share !== null && basis[0] ? Math.round(1000 * (share - prior / basis[0])) / 10 : null;
      const delta = change === null ? "—" : (change > 0 ? "+" : "") + change.toFixed(1) + " pp";
      for (const text of [money(prior), money(current), growth([prior, current]), share === null ? "—" : percent(share), delta]) {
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
}
const normalize = value => value.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]/g, "");
function setupFacilities(sites) {
  // The LC and MS may come from different suppliers. Keep one record per listed system.
  const records = sites.flatMap((site, id) => site.models.map(([supplier, tech, model, source]) => {
    const components = tech === "LC-MS" ? supplier : null;
    const vendors = components ? unique(Object.values(components)) : [supplier];
    let label = supplier;
    if (components) {
      label = components.LC === components.MS ? components.MS + " (LC and MS)"
        : ["LC", "MS"].map(part => (components[part] || "Unspecified") + " (" + part + ")").join(" · ");
    }
    return {
      id, campus: site.campus, lab: site.lab, county: site.county, vendors, components, label, tech, model,
      url: source || site.url, search: [site.campus, site.lab, site.county, ...vendors, tech, model].map(normalize)
    };
  }));
  for (const field of ["tech", "county"]) addOptions(field, unique(records.map(r => r[field])));
  addOptions("vendor", unique(records.flatMap(r => r.vendors)));
  function draw() {
    const terms = byId("query").value.split(/\s+/).map(normalize).filter(Boolean);
    const axis = byId("axis").value;
    const selected = byId("vendor").value;
    const coupled = byId("tech").value === "LC-MS";
    byId("component-control").hidden = !coupled;
    if (!coupled) byId("component").value = "";
    const part = byId("component").value;
    // Missing component vendors stay unknown. They cannot earn credit for the other part.
    function suppliers(record) {
      return part ? [record.components?.[part]].filter(Boolean) : record.vendors;
    }
    const rows = records.filter(r => ["tech", "county"].every(k => !byId(k).value || byId(k).value === r[k])
      && terms.every(q => r.search.some(field => field.includes(q))));
    const omitted = rows.filter(r => !suppliers(r).length).length;
    const counted = rows.filter(r => selected ? suppliers(r).includes(selected) : suppliers(r).length);
    const n = new Set(counted.map(r => r.id)).size;
    const counties = unique(counted.map(r => r.county)).length;
    byId("count").textContent = counted.length + (counted.length === 1 ? " model listing" : " model listings") +
      " across " + n + (n === 1 ? " facility" : " facilities") + " in " + counties + (counties === 1 ? " county." : " counties.") +
      (omitted ? " Excluded " + omitted + " with no named " + part + " supplier." : "");
    const geo = byId("geo"), models = byId("models");
    geo.replaceChildren(); models.replaceChildren();
    if (!counted.length) return;
    const vendors = selected ? [selected] : unique(counted.flatMap(suppliers));
    header(geo, [axis === "county" ? "County" : "Technique", ...vendors]); const body = geo.createTBody();
    for (const value of unique(counted.map(r => r[axis]))) {
      const tr = body.insertRow(), th = el("th", value); th.scope = "row"; tr.append(th);
      for (const vendor of vendors) {
        const count = new Set(counted.filter(r => suppliers(r).includes(vendor) && r[axis] === value).map(r => r.id)).size;
        const td = tr.insertCell();
        if (!count) { td.textContent = "—"; continue; }
        const button = el("button", count);
        button.type = "button";
        button.style.setProperty("--tint", "hsl(171 40% " + Math.max(55, 94 - count * 12) + "%)");
        button.setAttribute("aria-label", value + ", " + vendor + ", listed facilities: " + count);
        button.onclick = () => { byId("vendor").value = vendor; byId(axis).value = value; draw(); byId("vendor").focus(); };
        td.append(button);
      }
    }
    header(models, ["Campus and lab", "County", "Vendor", "Technique", "Model and source"]); const listings = models.createTBody();
    for (const r of counted.sort((a,b) => a.campus.localeCompare(b.campus) || a.model.localeCompare(b.model))) {
      const tr = listings.insertRow();
      for (const v of [r.campus + " · " + r.lab, r.county, r.label, r.tech]) tr.insertCell().textContent = v;
      tr.insertCell().append(link(r.model, r.url));
    }
  }
  for (const field of ["tech","component","vendor","county","axis"]) byId(field).onchange = draw;
  byId("query").oninput = draw;
  byId("reset").onclick = () => { for (const field of ["tech","vendor","county","query"]) byId(field).value = ""; draw(); };
  draw();
}
try {
  const response = await fetch("data/lab/market-research.json");
  if (!response.ok) throw Error(response.status);
  const {companies, facilities} = await response.json();
  addOptions("issuer", companies.map(c => c.name));
  byId("issuer").onchange = byId("unit").onchange = () => showFiling(companies.find(c => c.name === byId("issuer").value));
  showFiling(companies[0]); setupFacilities(facilities);
} catch { byId("error").textContent = "The market research data could not be loaded. Reload to try again."; }
