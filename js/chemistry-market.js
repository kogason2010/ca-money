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
function showFiling(company) {
  const { currency, segment, groups } = company;
  const money = amount => (currency === "JPY" ? "¥" : "$") + (amount / 1000).toLocaleString("en-US", { maximumFractionDigits: 3 }) + "B";
  const host = byId("filing");
  host.replaceChildren(el("h3", company.name + " · " + company.ticker),
    el("p", "Fiscal year ended " + company.period + " · " + currency + " · Worldwide"),
    el("p", "Company revenue " + money(company.company[1]) + ", up " + percent(company.company[1] / company.company[0] - 1) + " year over year." + (segment[1] === company.company[1] ? "" : " " + company.scope + " accounted for " + money(segment[1]) + " (" + percent(segment[1] / company.company[1]) + " of company revenue).")),
    el("p", company.insight));
  for (const group of groups) {
    const wrap = el("div"), table = el("table");
    wrap.className = "scroll"; wrap.append(table);
    table.append(el("caption", group.name));
    header(table, ["Business or region", company.prior, company.period, "Year-over-year", "Share of scope"]);
    const body = table.createTBody();
    for (const [name, prior, current] of group.rows) {
      const tr = body.insertRow(); tr.append(el("th", name));
      for (const text of [money(prior), money(current), percent(current / prior - 1), percent(current / segment[1])]) {
        const td = tr.insertCell(); td.className = "num"; td.textContent = text;
      }
      const track = el("span"), bar = el("span");
      track.className = "mix"; track.setAttribute("aria-hidden","true");
      bar.style.width = percent(current / segment[1]); track.append(bar); tr.lastChild.append(track);
    }
    host.append(wrap);
    if (group.note) host.append(el("p", group.note));
  }
  const sources = el("p"); sources.id = "sources";
  for (const [label, url] of company.sources) sources.append(link(label, url));
  host.append(sources);
}
function setupFacilities(sites) {
  const records = sites.flatMap((site, id) => site.models.map(([vendor, tech, model, source]) => ({
    id, campus: site.campus, lab: site.lab, county: site.county, vendor, tech, model, url: source || site.url
  })));
  for (const field of ["tech", "vendor", "county"]) addOptions(field, unique(records.map(r => r[field])));
  function draw() {
    const query = byId("query").value.trim().toLowerCase();
    const rows = records.filter(r => ["tech", "vendor", "county"].every(k => !byId(k).value || byId(k).value === r[k])
      && [r.campus, r.lab, r.model].join(" ").toLowerCase().includes(query));
    const n = new Set(rows.map(r => r.id)).size;
    byId("count").textContent = rows.length + " model listings across " + n + (n === 1 ? " facility." : " facilities.");
    const geo = byId("geo"), models = byId("models");
    geo.replaceChildren(); models.replaceChildren();
    if (!rows.length) return;
    const vendors = unique(rows.map(r => r.vendor));
    header(geo, ["County", ...vendors]); const body = geo.createTBody();
    for (const county of unique(rows.map(r => r.county))) {
      const tr = body.insertRow(); tr.append(el("th", county));
      for (const vendor of vendors) {
        const count = new Set(rows.filter(r => r.vendor === vendor && r.county === county).map(r => r.id)).size;
        const td = tr.insertCell();
        if (!count) { td.textContent = "—"; continue; }
        const button = el("button", count);
        button.type = "button";
        button.style.setProperty("--tint", "hsl(171 40% " + Math.max(55, 94 - count * 12) + "%)");
        button.setAttribute("aria-label", county + ", " + vendor + ", listed facilities: " + count);
        button.onclick = () => { byId("vendor").value = vendor; byId("county").value = county; draw(); byId("vendor").focus(); };
        td.append(button);
      }
    }
    header(models, ["Campus and lab", "County", "Vendor", "Technique", "Model and source"]); const listings = models.createTBody();
    for (const r of rows.sort((a,b) => a.campus.localeCompare(b.campus) || a.model.localeCompare(b.model))) {
      const tr = listings.insertRow();
      for (const v of [r.campus + " · " + r.lab, r.county, r.vendor, r.tech]) tr.insertCell().textContent = v;
      tr.insertCell().append(link(r.model, r.url));
    }
  }
  for (const field of ["tech","vendor","county"]) byId(field).onchange = draw;
  byId("query").oninput = draw;
  byId("reset").onclick = () => { for (const field of ["tech","vendor","county","query"]) byId(field).value = ""; draw(); };
  draw();
}
try {
  const response = await fetch("data/lab/market-research.json");
  if (!response.ok) throw Error(response.status);
  const {companies, facilities} = await response.json();
  addOptions("issuer", companies.map(c => c.name));
  byId("issuer").onchange = () => showFiling(companies.find(c => c.name === byId("issuer").value));
  showFiling(companies[0]); setupFacilities(facilities);
} catch { byId("error").textContent = "The market research data could not be loaded. Reload to try again."; }
