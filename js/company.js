// One company across every analytical chemistry source on the site, alone or beside another.
import { $, el, money, moneyWords, dash, pct, loadJSON, readHash, writeHash, cssVar, officialName } from "./util.js";
import { lineChart, chartTable, downloadCSV } from "./charts.js";
import { loadSourceCheck, caution } from "./source-check.js";

const data = {};
const state = { c: "Shimadzu", vs: "Agilent Technologies", fy: "" };
const plural = (n, one, many = one + "s") => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;
const sum = (values) => values.reduce((a, b) => a + b, 0);
const chosen = () => [state.c, state.vs].filter(Boolean);
const joined = (name) => data.names.names[name] || name;
const local = (iso) => new Date(iso + "T00:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

/** Net payment groups for a company: [{fy, bu, dept, type, cents}] */
function payments(company, fy = "") {
  return data.years.filter((d) => !fy || d.fiscalYear === fy).flatMap((d) => {
    const ci = d.companies.findIndex(([name]) => name === company);
    return ci < 0 ? [] : d.flows.filter((f) => f[1] === ci).map(([di, , type, cents]) => {
      const [bu] = d.departments[di];
      return { fy: d.fiscalYear, bu, type, cents };
    });
  });
}
const total = (rows) => sum(rows.map((r) => r.cents)) / 100;

function vendorsOf(vendor) {
  const names = typeof vendor === "string" ? [vendor] : Object.values(vendor).flat();
  return [...new Set(names)];
}
function listings(company) {
  return data.market.facilities.flatMap((site) => site.models
    .filter(([vendor]) => vendorsOf(vendor).some((v) => joined(v) === company))
    .map(([vendor, tech, model, url, report]) => ({
      campus: site.campus, lab: site.lab, tech, model, url: url || site.url, report,
      part: typeof vendor === "string" ? "" : Object.entries(vendor).filter(([, v]) => [v].flat().some((x) => joined(x) === company)).map(([k]) => k).join(" and "),
      partial: typeof vendor !== "string" && vendorsOf(vendor).length > 1,
      key: [site.campus, site.lab, tech, model].join(" | "),
    })));
}
const purchases = (company) => data.local.records.filter((r) => joined(r.vendor) === company).sort((a, b) => b.date.localeCompare(a.date));
const searchedOrders = (company) => data.orders.vendors.some((v) => joined(v) === company);
const orders = (company) => data.orders.cells.filter(([vendor]) => joined(vendor) === company)
  .map(([, family, year, dept, cell]) => ({ family, year, dept, ...cell }));
const issuer = (company) => data.market.companies.find((c) => joined(c.name) === company);
const counted = (company) => !data.names.unlisted.includes(company);
const info = (company) => data.index.companyInfo[company];

/** A department's newest name, because some were renamed between years. */
function deptName(bu) {
  const d = [...data.years].reverse().find((y) => y.departments.some(([id]) => id === bu));
  return officialName(data.official, bu) || d.departments.find(([id]) => id === bu)[1];
}

/** Departments whose net payments are above zero. */
const payers = (rows) => new Set(grouped([rows], (r) => r.bu, (r) => r.cents).filter(([, cents]) => cents > 0).map(([bu]) => bu));

/** A table with one column per chosen company. rows: [label, ...values]; fmt turns a value into text. */
function compareTable(host, caption, first, rows, fmt) {
  if (!rows.length) { host.replaceChildren(el("p", { class: "empty", text: "Nothing on record." })); return; }
  chartTable(host, caption, [{ label: first }, ...chosen().map((label) => ({ label, num: true }))],
    rows.map(([label, ...values]) => ({ key: label, cells: [label, ...values.map((v) => (v == null ? "—" : fmt(v)))] })));
}

/** Totals by a field for each chosen company, largest first. null means nothing recorded. */
function grouped(sets, keyOf, valueOf) {
  const table = new Map();
  sets.forEach((rows, i) => rows.forEach((r) => {
    const key = keyOf(r);
    if (!table.has(key)) table.set(key, sets.map(() => null));
    table.get(key)[i] += valueOf(r);
  }));
  return [...table].map(([key, values]) => [key, ...values]).sort((a, b) => sum(b.slice(1).map(Number)) - sum(a.slice(1).map(Number)) || String(a[0]).localeCompare(b[0]));
}

function drawSummary() {
  const full = data.index.default;
  const columns = chosen().map((c) => {
    const l = listings(c), p = purchases(c);
    return {
      latest: counted(c) ? moneyWords(total(payments(c, full))) : "Not counted",
      all: counted(c) ? moneyWords(total(payments(c))) : "Not counted",
      depts: counted(c) ? String(payers(payments(c)).size) : "Not counted",
      campus: l.length ? `${l.length} at ${plural(new Set(l.map((x) => x.campus)).size, "campus", "campuses")}` : "None in sample",
      local: p.length ? String(p.length) : "None in sample",
      orders: searchedOrders(c) ? String(sum(orders(c).map((o) => o.lines))) : "Not searched",
    };
  });
  const first = data.years[0].fiscalYear, last = data.index.years.find((y) => y.fiscalYear === data.years.at(-1).fiscalYear);
  const row = (label, key) => ({ key, cells: [label, ...columns.map((c) => c[key])] });
  chartTable($("#summary"), "Summary by company", [{ label: "" }, ...chosen().map((label) => ({ label, num: true }))], [
    row(`State payments, ${dash(full)}`, "latest"),
    row(`State payments since ${dash(first)}, through ${last.through}`, "all"),
    row("State departments that paid", "depts"),
    row("Instruments listed by campuses", "campus"),
    row("Local agency purchase records", "local"),
    row("State order lines, 2012–15", "orders"),
  ]);
}

function drawPayments() {
  const companies = chosen().filter(counted), missing = chosen().filter((c) => !counted(c));
  const complete = data.years.filter((d) => d.complete);
  const makers = new Map();
  for (const d of data.years) for (const [, ci, , cents] of d.flows) {
    const [name, segment] = d.companies[ci];
    if (segment === "instruments") makers.set(name, (makers.get(name) || 0) + cents);
  }
  const order = [...makers].sort((a, b) => b[1] - a[1]).map(([name]) => name);
  $("#pay-text").textContent = [
    ...companies.map((c) => {
      const place = order.indexOf(c) + 1;
      return !info(c) ? `No state payments to ${c} were found.` : place ? `${c} ranks ${place} of ${order.length} counted instrument makers by payments over all years.` : "";
    }),
    ...missing.map((c) => `${c} isn't among the companies whose state payments are counted.`),
  ].filter(Boolean).join(" ");
  const colors = [cssVar("--s1"), cssVar("--s2")];
  const labels = complete.map((d) => d.fiscalYear);
  if (companies.length) {
    lineChart($("#trend"), labels, chosen().map((name, i) => ({ name, short: name.replace(/ (Technologies|Scientific)$/, ""), color: colors[i], missing: "Not counted",
      values: labels.map((fy) => (counted(name) ? total(payments(name, fy)) : null)) })).filter((s) => counted(s.name)), { fmt: money });
  } else $("#trend").replaceChildren();
  const table = el("details", { open: $("#trend-table details")?.open || null }, el("summary", { text: "Show payments by year" }), el("div"));
  $("#trend-table").replaceChildren(table);
  compareTable(table.lastChild, "Net state payments by fiscal year", "Fiscal year",
    [...data.years].reverse().map((d) => [dash(d.fiscalYear) + (d.complete ? "" : " (partial)"),
      ...chosen().map((c) => (counted(c) ? total(payments(c, d.fiscalYear)) : null))]), money);

  const sets = chosen().map((c) => payments(c, state.fy));
  const when = state.fy ? "in " + dash(state.fy) : "over all years";
  const depts = grouped(sets, (r) => r.bu, (r) => r.cents / 100).map(([bu, ...values]) => [deptName(bu), ...values]);
  compareTable($("#buyers"), `Net payments by department ${when}`, "Department", depts, money);
  const overlap = $("#overlap");
  overlap.hidden = companies.length < 2 || !depts.length;
  if (!overlap.hidden) {
    const [a, b] = companies, [pa, pb] = sets.map(payers), both = [...pa].filter((bu) => pb.has(bu)).length;
    overlap.textContent = `${plural(both, "department")} paid both ${when}. ${pa.size - both} paid only ${a}, and ${pb.size - both} paid only ${b}.`;
  }
  compareTable($("#types"), `Net payments by expense category ${when}`, "Expense category",
    grouped(sets, (r) => data.index.purchaseTypes[r.type][1], (r) => r.cents / 100), money);
  $("#pay-notes").textContent = ["Net of refunds. The category is the account a department charged, not proof of what it bought.",
    ...companies.map((c) => info(c)?.note && `${c}: ${info(c).note.replace(/\.?$/, ".")}`)].filter(Boolean).join(" ");
}

function drawCampus() {
  const sets = chosen().map(listings);
  const older = Object.entries(data.names.older).filter(([, successor]) => chosen().includes(successor)).map(([brand, successor]) => {
    const n = sum(data.market.facilities.map((f) => f.models.filter(([v]) => vendorsOf(v).includes(brand)).length));
    return n ? `${brand} (${n}, later ${successor})` : null;
  }).filter(Boolean);
  const shared = sum(sets.map((rows) => rows.filter((r) => r.partial).length));
  $("#campus-text").textContent = ["Listings on public lab pages, by technique. One listing can cover several units."
    , shared ? "An LC-MS listing counts for a company that supplied either part." : "",
    older.length ? `Older brands are listed separately: ${older.join(", ")}.` : ""].filter(Boolean).join(" ");
  compareTable($("#campus"), "Campus instrument listings by technique", "Technique", grouped(sets, (r) => r.tech, () => 1), String);
  $("#campus-list").replaceChildren(...sets.map((rows, i) => (rows.length ? el("details", {},
    el("summary", { text: `${chosen()[i]}: see ${plural(rows.length, "listing")} and sources` }),
    el("ul", { class: "records" }, [...rows].sort((a, b) => a.campus.localeCompare(b.campus) || a.tech.localeCompare(b.tech)).map((r) => el("li", {},
      el("a", { href: r.url, text: r.model }), ` ${r.tech}${r.partial ? ` (${r.part} by this company)` : ""}`,
      el("small", { text: [`${r.campus}, ${r.lab}`, r.report ? [r.report.type, ...(r.report.years || [])].join(" ") : "", caution(data.check, r.key, "Model")].filter(Boolean).join(". ") }))))) : "")));
}

function drawLocal() {
  const sets = chosen().map(purchases);
  $("#local-text").textContent = sets.some((s) => s.length)
    ? "Orders, agreements, awards and approvals found in five agencies' public records. An approval isn't proof of delivery or payment."
    : "None of the sampled agency records name " + (chosen().length > 1 ? "either company." : "this company.");
  $("#local").replaceChildren(...sets.flatMap((rows, i) => (rows.length ? [el("h3", { text: chosen()[i] }),
    el("ul", { class: "records" }, rows.map((r) => el("li", {},
      el("a", { href: r.source, text: r.title }),
      ` ${r.amountCents == null ? "Price unstated" : (r.ceiling ? "Up to " : "") + "$" + (r.amountCents / 100).toLocaleString("en-US", { minimumFractionDigits: 2 })}`,
      el("small", { text: `${local(r.date)}. ${data.local.buyers[r.buyer]}. ${r.stage}, ${r.ref}.` }))))] : [])));
}

function drawOrders() {
  const searched = chosen().filter(searchedOrders), skipped = chosen().filter((c) => !searchedOrders(c));
  $("#orders-text").textContent = [searched.length ? "Order lines by the instrument family their description names. A line can be a part, supply or service." : "",
    skipped.length ? `This older file wasn't searched for ${skipped.join(" or ")}.` : ""].filter(Boolean).join(" ");
  $("#orders").hidden = !searched.length;
  compareTable($("#orders"), "State purchase-order lines by instrument family", "Instrument family",
    grouped(chosen().map(orders), (r) => r.family, (r) => r.lines), String);
}

function drawRevenue() {
  const found = chosen().map((c) => [c, issuer(c)]).filter(([, r]) => r);
  $("#revenue-section").hidden = !found.length;
  $("#revenue").replaceChildren(...found.map(([c, r]) => {
    const sign = r.currency === "JPY" ? "¥" : "$", text = ([, now]) => `${sign}${(now / 1000).toLocaleString("en-US", { maximumFractionDigits: 1 })} billion`;
    const change = r.company[1] / r.company[0] - 1;
    return el("p", {}, `${c}: ${text(r.company)} in the year ended ${r.period}, ${change < 0 ? "down" : "up"} ${pct(Math.abs(change))}. `,
      r.segment[1] !== r.company[1] ? `${r.scope}: ${text(r.segment)}. ` : "",
      el("a", { href: "chemistry-market.html#financials", text: "See the breakdown and filings" }));
  }));
}

function exportCSV() {
  const rows = [["Company", "Source", "Year or date", "Buyer or lab", "Category or technique", "Item", "Amount USD", "Lines or listings", "Link"]];
  for (const c of chosen()) {
    for (const p of payments(c)) rows.push([c, "State payments (net)", p.fy, deptName(p.bu), data.index.purchaseTypes[p.type][1], "", (p.cents / 100).toFixed(2), "", ""]);
    for (const l of listings(c)) rows.push([c, "Campus listing", (l.report?.years || []).join(" | "), `${l.campus}, ${l.lab}`, l.tech, l.model, "", "1", l.url]);
    for (const r of purchases(c)) rows.push([c, `Local ${r.stage.toLowerCase()}`, r.date, data.local.buyers[r.buyer], r.family, r.title, r.amountCents == null ? "" : (r.amountCents / 100).toFixed(2), "", r.source]);
    for (const o of orders(c)) rows.push([c, "State purchase orders 2012-15", o.year, o.dept, o.family, "", (o.cents / 100).toFixed(2), String(o.lines), ""]);
  }
  downloadCSV(`ca-lab-company-${chosen().join("-vs-").toLowerCase().replace(/[^a-z0-9]+/g, "-")}.csv`, rows);
}

function draw() {
  $("#company").value = state.c;
  $("#versus").value = state.vs;
  $("#period").value = state.fy;
  $("#swap").disabled = !state.vs;
  for (const o of $("#versus").options) o.disabled = o.value === state.c;
  document.title = `${chosen().join(" and ")} in California · CA Money`;
  writeHash(state);
  drawSummary(); drawPayments(); drawCampus(); drawLocal(); drawOrders(); drawRevenue();
}

/** Every company with something on record, grouped the way the payments page groups them. */
function options() {
  const paid = new Set(data.years.flatMap((d) => d.companies.map(([name]) => name)));
  const groups = Object.entries(data.index.segments).map(([key, { label }]) => [label, Object.keys(data.index.companyInfo)
    .filter((c) => data.index.companyInfo[c].segment === key && (paid.has(c) || listings(c).length || purchases(c).length))]);
  // Makers that were looked for in the payments, found none, and appear in a campus listing.
  const seen = new Set(data.market.facilities.flatMap((f) => f.models.flatMap(([v]) => vendorsOf(v).map(joined))));
  groups[0][1].push(...[...seen].filter((c) => !info(c) && counted(c) && !data.names.older[c]));
  groups.push(["Campus listings only", data.names.unlisted]);
  return groups;
}

function readState(names) {
  const h = readHash();
  if (names.has(h.c)) { state.c = h.c; state.vs = names.has(h.vs) && h.vs !== h.c ? h.vs : ""; }
  state.fy = data.years.some((d) => d.fiscalYear === h.fy) ? h.fy : "";
}

try {
  const [index, market, records, purchaseOrders, names, check, official] = await Promise.all([
    ...["index", "market-research", "local-procurement", "instrument-orders", "company-names"].map((f) => loadJSON(`data/lab/${f}.json`)),
    loadSourceCheck(), loadJSON("data/state/department-names.json").catch(() => null)]);
  Object.assign(data, { index, market, local: records, orders: purchaseOrders, names, check, official });
  data.years = (await Promise.all(index.years.map((y) => loadJSON(`data/lab/${y.file}`)))).sort((a, b) => a.beginYear - b.beginYear);
  const groups = options(), all = new Set(groups.flatMap(([, list]) => list));
  for (const id of ["#company", "#versus"]) {
    for (const [label, list] of groups) $(id).append(el("optgroup", { label }, [...list].sort((a, b) => a.localeCompare(b)).map((c) => el("option", { value: c, text: c }))));
  }
  $("#period").append(el("option", { value: "", text: "All years" }),
    ...[...data.years].reverse().map((d) => el("option", { value: d.fiscalYear, text: dash(d.fiscalYear) + (d.complete ? "" : " (partial)") })));
  $("#company").onchange = (e) => { if (e.target.value === state.vs) state.vs = state.c; state.c = e.target.value; draw(); };
  $("#versus").onchange = (e) => { state.vs = e.target.value; draw(); };
  $("#period").onchange = (e) => { state.fy = e.target.value; draw(); };
  $("#swap").onclick = () => { [state.c, state.vs] = [state.vs, state.c]; draw(); };
  $("#csv").onclick = exportCSV;
  $("#pick").onsubmit = (e) => e.preventDefault();
  window.addEventListener("hashchange", () => { readState(all); draw(); });
  let width = innerWidth;
  window.addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; drawPayments(); } });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawPayments);
  readState(all);
  $("#profile").hidden = false;
  draw();
  $("#status").hidden = true;
} catch (e) {
  console.warn(e);
  $("#profile").hidden = true;
  $("#status").textContent = "Company records could not be loaded. Reload to try again.";
}
