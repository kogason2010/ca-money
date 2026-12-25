// Analytical chemistry: what state departments pay analytical-instrument and
// laboratory companies, by company and by expense category.
import {
  $, el, money, moneyWords, pct, dash, readHash, writeHash, loadJSON, cssVar, officialName,
} from "./util.js";
import { columnChart, stackedBars, downloadCSV, chartTable, trendTools, deflator } from "./charts.js";

const DATA = "data/lab/";
// Expense categories keep one color slot each, in this order, in every view and year.
const TYPE_SLOTS = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6", "--s7", "--s-other"];
const LIMIT = 20;

let index = null;
let doc = null;
let cpi = null;
let coverage = null;   // departments on FI$Cal by fiscal year, from the state data
let names = null;      // full department names (Department of Finance), optional
let mounted = false;
let state = { fy: null, c: null, d: null, segs: null };
let trendOpts = { adjusted: false, table: false };
let showAll = false;

const types = () => index.purchaseTypes.map(([key, label, note], i) => ({ key, label, note, color: cssVar(TYPE_SLOTS[i] || "--s-other") }));
const typeKeyOf = (t) => index.purchaseTypes[t][0];
const segLabel = (k) => index.segments[k]?.label || k;
const defaultSegs = () => Object.entries(index.segments).filter(([, s]) => s.default !== false).map(([k]) => k);

// ---------------------------------------------------------------- data
function normalize(d) {
  if (d.unit === "cents" && !d._dollars) {
    for (const f of d.flows) { f[4] = f[3]; f[3] /= 100; }
    for (const v of d.vendors) v[2] /= 100;
    for (const a of d.accounts) a[4] /= 100;
    d._dollars = true;
  }
  return d;
}

const companyIdx = (d, name) => d.companies.findIndex((c) => c[0] === name);
const deptIdx = (d, bu) => d.departments.findIndex((x) => x[0] === bu);

/** Flows of one year's file that pass the current filters (segments, company, department). */
function filtered(d, { c = state.c, d: bu = state.d, segs = state.segs } = {}) {
  const ci = c ? companyIdx(d, c) : -1, di = bu ? deptIdx(d, bu) : -1;
  if ((c && ci < 0) || (bu && di < 0)) return [];
  const segOk = d.companies.map(([, seg]) => segs.has(seg));
  return d.flows.filter((f) => segOk[f[1]] && (ci < 0 || f[1] === ci) && (di < 0 || f[0] === di));
}

function group(flows, by) {
  const m = new Map();
  for (const f of flows) {
    const k = f[by];
    let g = m.get(k);
    if (!g) m.set(k, g = { key: k, parts: {}, total: 0, cents: 0 });
    const t = typeKeyOf(f[2]);
    g.parts[t] = (g.parts[t] || 0) + f[3];
    g.total += f[3];
    g.cents += f[4] ?? Math.round(f[3] * 100);
  }
  return [...m.values()].sort((a, b) => b.total - a.total);
}

const deptName = (x) => officialName(names, doc.departments[x][0]) || doc.departments[x][1];
const agencyName = (x) => doc.departments[x][2];
const companyName = (c) => doc.companies[c][0];

function partTips(g) {
  return types().filter((t) => Math.abs(g.parts[t.key] || 0) >= 0.5)
    .map((t) => ({ key: t.color, text: `${money(g.parts[t.key])}  ${t.label}` }));
}

/**
 * Years when far fewer departments were on FI$Cal (the same rule as the state
 * page: under 75% of the latest complete year), so their totals aren't comparable.
 */
function lowCoverage(fy) {
  if (!coverage) return false;
  const n = coverage.byYear.get(fy);
  return n != null && n < coverage.latest.departments * 0.75;
}
const coverageNote = (fy) => `Only ${coverage.byYear.get(fy)} departments were on FI$Cal in ${dash(fy)}, against ${coverage.latest.departments} in ${dash(coverage.latest.fiscalYear)}, so this year isn't comparable with later ones.`;

// ---------------------------------------------------------------- text
function headline(flows) {
  const fy = dash(doc.fiscalYear);
  const total = flows.reduce((s, f) => s + f[3], 0);
  const soFar = doc.complete ? "In" : "So far in";
  const di = state.d ? deptIdx(doc, state.d) : -1;
  const dn = di >= 0 ? deptName(di) : null;
  if (state.c && !flows.length) return [`No state payments to ${state.c} in ${fy}.`, `${companyNote(state.c)} Choose another year, or a column in the yearly chart below.`.trim()];
  if (state.c && dn) return [`${dn}: ${moneyWords(total)} in net payments to ${state.c} in ${fy}.`, companyNote(state.c)];
  if (state.c) {
    const n = new Set(flows.map((f) => f[0])).size;
    return [`${state.c}: ${moneyWords(total)} from state departments in ${fy}.`,
      `${companyNote(state.c)} Paid by ${n} department${n === 1 ? "" : "s"}, by expense category.`.trim()];
  }
  if (dn) {
    const n = new Set(flows.map((f) => f[1])).size;
    return [`${dn}: ${moneyWords(total)} to analytical chemistry companies in ${fy}.`,
      `${n} compan${n === 1 ? "y" : "ies"}, by expense category. Part of ${agencyName(di)}.`];
  }
  const n = new Set(flows.map((f) => f[1])).size;
  return [`${soFar} ${fy}, California state departments paid ${moneyWords(total)} to analytical instrument and laboratory companies.`,
    `${n} companies, matched in the selected categories. Payments are grouped by the accounting code used by the paying department. From Open FI$Cal's vendor payments; see the notes below for what's counted.`];
}

function companyNote(c) {
  const info = index.companyInfo[c] || {};
  return [segLabel(info.segment), info.note].filter(Boolean).join(". ") + (info.note || info.segment ? "." : "");
}

function renderText(flows) {
  const [h, sub] = headline(flows);
  $("#lab-headline").textContent = h;
  $("#lab-sub").textContent = sub;
  const crumbs = $("#lab-crumbs");
  crumbs.replaceChildren();
  const trail = [{ label: "All companies", s: { c: null, d: null } }];
  const di = state.d ? deptIdx(doc, state.d) : -1;
  if (di >= 0) trail.push({ label: deptName(di), s: { c: null, d: state.d } });
  if (state.c) trail.push({ label: state.c, s: { c: state.c, d: state.d } });
  trail.forEach((t, i) => {
    if (i) crumbs.append(el("span", { class: "sep", "aria-hidden": "true" }, "›"));
    const last = i === trail.length - 1;
    crumbs.append(el("button", { type: "button", "aria-current": last ? "true" : null, onclick: last ? null : () => set_(t.s) }, t.label));
  });
  const notes = [];
  if (!doc.complete) notes.push(`${dash(doc.fiscalYear)} isn't complete: the latest available monthly file is ${doc.through}, and recent months can still change.`);
  if (lowCoverage(doc.fiscalYear)) notes.push(coverageNote(doc.fiscalYear));
  const notice = $("#lab-notice");
  notice.textContent = notes.join(" ");
  notice.hidden = !notes.length;
}

// ---------------------------------------------------------------- charts
function renderMain(flows) {
  const host = $("#lab-main-chart");
  const di = state.d ? deptIdx(doc, state.d) : -1;
  let rows, title, sub, onPick;
  if (state.c) {
    const groups = group(flows, 0);
    title = di >= 0 ? `Payments from ${deptName(di)} to ${state.c}` : `Who paid ${state.c}`;
    sub = `Departments, by expense category, in ${dash(doc.fiscalYear)}. Click a department to see only its payments.`;
    rows = groups.map((g) => ({
      key: doc.departments[g.key][0], label: deptName(g.key), total: g.total, parts: g.parts, self: di === g.key,
      tip: [{ cls: "tt-value", text: money(g.total) }, { cls: "tt-name", text: deptName(g.key) },
        { cls: "tt-sub", text: agencyName(g.key) }, ...partTips(g)],
    }));
    onPick = (r) => set_({ d: r.key });
  } else {
    const groups = group(flows, 1);
    title = di >= 0 ? `Payments from ${deptName(di)}, by company` : "Companies, by expense category";
    sub = `Net payments in ${dash(doc.fiscalYear)}. Click a company to see who paid it.`;
    rows = groups.map((g) => ({
      key: companyName(g.key), label: companyName(g.key), total: g.total, parts: g.parts,
      tip: [{ cls: "tt-value", text: money(g.total) }, { cls: "tt-name", text: companyName(g.key) },
        { cls: "tt-sub", text: segLabel(doc.companies[g.key][1]) }, ...partTips(g), { cls: "tt-sub", text: "Click to see who paid it" }],
    }));
    onPick = (r) => set_({ c: r.key });
  }
  $("#lab-main-title").textContent = title;
  $("#lab-main-sub").textContent = sub;
  const shown = showAll ? rows : rows.slice(0, LIMIT);
  stackedBars(host, shown, types(), { onPick, labelW: 270 });
  if (rows.length > LIMIT) {
    host.append(el("button", { type: "button", class: "ghost small", onclick: () => { showAll = !showAll; render(); } },
      showAll ? `Show the top ${LIMIT}` : `Show all ${rows.length}`));
  }
  if (rows.some((r) => types().some((t) => (r.parts[t.key] || 0) < -0.5))) {
    host.append(el("p", { class: "small-note", text: "Refunds and reversals can make an expense category negative. Those segments extend left of zero. Each row shows the net total." }));
  }
  // legend with totals for the current selection
  const legend = $("#lab-legend");
  const totals = group(flows.map((f) => [0, 0, f[2], f[3], f[4]]), 0)[0]?.parts || {};
  legend.replaceChildren(...types().filter((t) => Math.abs(totals[t.key] || 0) >= 0.5).map((t) =>
    el("span", { class: "key", title: t.note }, el("span", { class: "sw", style: `background:${t.color}` }), `${t.label} ${money(totals[t.key])}`)));
}

function renderTypes(flows) {
  const host = $("#lab-types-chart");
  const totals = group(flows.map((f) => [0, 0, f[2], f[3], f[4]]), 0)[0]?.parts || {};
  const all = Object.values(totals).reduce((s, v) => s + v, 0);
  const rows = types().filter((t) => Math.abs(totals[t.key] || 0) >= 0.5).map((t) => ({
    key: t.key, label: t.label, total: totals[t.key], parts: { [t.key]: totals[t.key] },
    tip: [{ cls: "tt-value", text: money(totals[t.key]) }, { cls: "tt-name", text: t.label },
      { cls: "tt-sub", text: all === 0 ? "Net payments across categories total zero." : `${pct(totals[t.key] / all)} of ${money(all)}` }, { cls: "tt-sub", text: t.note }],
  })).sort((a, b) => b.total - a.total);
  stackedBars(host, rows, types(), { labelW: 200, rowH: 28 });
}

function renderDepts(flows) {
  const panel = $("#lab-depts");
  panel.hidden = !!(state.c || state.d);
  if (panel.hidden) return;
  const all = group(flows, 0), groups = all.slice(0, 12);
  $("#lab-depts-sub").textContent = `${all.length > 12 ? `The 12 departments that paid these companies the most, of ${all.length}` : "The departments that paid these companies"} in ${dash(doc.fiscalYear)}. Click one to see its payments by expense category.`;
  stackedBars($("#lab-depts-chart"), groups.map((g) => ({
    key: doc.departments[g.key][0], label: deptName(g.key), total: g.total, parts: g.parts,
    tip: [{ cls: "tt-value", text: money(g.total) }, { cls: "tt-name", text: deptName(g.key) }, { cls: "tt-sub", text: agencyName(g.key) },
      ...partTips(g), { cls: "tt-sub", text: "Click to see its payments" }],
  })), types(), { onPick: (r) => set_({ d: r.key }), labelW: 200, rowH: 28 });
}

function renderDetail() {
  const panel = $("#lab-detail");
  panel.hidden = !state.c;
  if (!state.c) return;
  const ci = companyIdx(doc, state.c);
  const vendors = doc.vendors.filter((v) => v[0] === ci);
  const accounts = doc.accounts.filter((a) => a[0] === ci);
  const typeLabel = (t) => index.purchaseTypes[t][1];
  $("#lab-detail-sub").textContent = state.d
    ? `For all departments in ${dash(doc.fiscalYear)} (the vendor files' names and accounts aren't split by department here).`
    : !vendors.length ? `No payee name was counted as ${state.c} in ${dash(doc.fiscalYear)}.`
    : `Every payee name counted as ${state.c} in ${dash(doc.fiscalYear)}, and the accounts the payments were charged to.`;
  const host = $("#lab-detail-tables");
  host.replaceChildren(
    el("p", {}, el("a", { id: "lab-profile-link", href: "company.html#" + new URLSearchParams({ c: state.c }), text: `See campus instruments, local purchases and every year for ${state.c} →` })),
    ...(!vendors.length ? [] : [
    el("h3", { text: "Vendor names" }),
    el("div", { class: "table-wrap" }, el("table", { class: "data" },
      el("thead", {}, el("tr", {}, el("th", { text: "Name on the payee record" }), el("th", { class: "num", text: "Amount" }))),
      el("tbody", {}, vendors.map((v) => el("tr", {}, el("td", { text: v[1] }), el("td", { class: "num", text: money(v[2]) })))))),
    el("h3", { text: "Accounts" }),
    el("div", { class: "table-wrap" }, el("table", { class: "data" },
      el("thead", {}, el("tr", {}, el("th", { text: "Account" }), el("th", { text: "Expense category" }), el("th", { class: "num", text: "Amount" }))),
      el("tbody", {}, accounts.slice(0, 25).map((a) => el("tr", {}, el("td", { text: `${a[1]} ${a[2]}` }), el("td", { text: typeLabel(a[3]) }),
        el("td", { class: "num", text: money(a[4]) })))))),
    ]),
  );
  const repeated = (doc.repeated || []).find((r) => r[0] === ci);
  if (repeated) {
    host.append(el("p", { class: "small-note", id: "lab-repeated", text: `${repeated[1].toLocaleString("en-US")} accounting line${repeated[1] === 1 ? "" : "s"} (${money(repeated[2] / 100)} net) in this total repeat${repeated[1] === 1 ? "s" : ""} another line in every column. The files don't show whether that's an error or separate units on one invoice.` }));
  }
  if (accounts.length > 25) host.append(el("p", { class: "small-note", text: `The 25 largest of ${accounts.length} accounts. The CSV download has every payment group.` }));
}

// ---------------------------------------------------------------- over time
let allYears = null;
function loadAllYears() {
  if (!allYears) {
    allYears = Promise.all(index.years.map((y) => loadJSON(DATA + y.file).then(normalize)))
      .then((ds) => new Map(ds.map((d) => [d.fiscalYear, d])))
      .catch((e) => { allYears = null; throw e; });
  }
  return allYears;
}

let trendToken = 0;
async function renderTrend() {
  const host = $("#lab-trend-chart");
  const token = ++trendToken;
  const defl = deflator(cpi);
  const adjusted = trendOpts.adjusted && !!defl;
  $("#lab-trend-tools").replaceChildren(trendTools({ adjusted, table: trendOpts.table, canAdjust: !!defl }, (o) => {
    trendOpts = o; writeState(); renderTrend();
  }));
  if (!allYears) host.replaceChildren(el("p", { class: "empty", text: "Loading other years…" }));
  let docs;
  try { docs = await loadAllYears(); } catch (e) {
    if (token === trendToken) host.replaceChildren(el("p", { class: "empty", text: "Other years couldn't be loaded. Reload the page to try again." }));
    return;
  }
  if (token !== trendToken) return;
  renderChange(docs);
  renderYears(docs);
  const low = (y) => lowCoverage(y.fiscalYear);
  const rows = index.years.slice().reverse().map((y) => {
    const d = docs.get(y.fiscalYear);
    const fl = filtered(d);
    const v = fl.length ? fl.reduce((s, f) => s + (f[4] ?? Math.round(f[3] * 100)), 0) / 100 : (state.c && companyIdx(d, state.c) < 0 ? null : 0);
    const f = defl?.factor(y.fiscalYear);
    const notes = [];
    if (!y.complete) notes.push(`Latest available month: ${y.through}.`);
    if (low(y)) notes.push(coverageNote(y.fiscalYear));
    if (adjusted && v != null && f == null) notes.push("No California consumer price index for this year yet.");
    return { y, v, real: v != null && f != null ? v * f : null, notes };
  });
  columnChart(host, rows.map(({ y, v, real, notes }) => ({
    label: y.fiscalYear, value: adjusted ? real : v, emphasis: y.fiscalYear === doc.fiscalYear,
    missing: v == null ? "No payments" : "Not adjusted yet", partial: !y.complete || low(y), note: notes.join(" "),
    onClick: y.fiscalYear === doc.fiscalYear ? null : () => set_({ fy: y.fiscalYear }),
  })));
  if (trendOpts.table) {
    const cols = [{ label: "Fiscal year" }, { label: "Net payments, as spent", num: true }];
    if (defl) cols.push({ label: `In ${dash(defl.base)} dollars`, num: true });
    cols.push({ label: "Note" });
    chartTable($("#lab-trend-table"), "Payments by fiscal year", cols, rows.slice().reverse().map(({ y, v, real, notes }) => ({
      key: y.fiscalYear, cells: [dash(y.fiscalYear), money(v, { digits: 2 }), ...(defl ? [money(real, { digits: 2 })] : []), notes.join(" ")],
    })), { current: doc.fiscalYear });
  } else $("#lab-trend-table").replaceChildren();
  $("#lab-trend-sub").textContent = (adjusted
    ? `Net payments for this selection in each fiscal year, in ${dash(defl.base)} dollars, using the California consumer price index.`
    : "Net payments for this selection in each fiscal year, as spent (not adjusted for inflation).")
    + " Lighter columns are years that aren't complete or had far fewer departments on FI$Cal. Click a column to show that year.";
}

/** Change from the previous fiscal year, when both years are complete and comparable. */
function renderChange(docs) {
  const box = $("#lab-change");
  box.textContent = "";
  const cur = index.years.find((y) => y.fiscalYear === doc.fiscalYear);
  const prev = index.years.find((y) => y.beginYear === doc.beginYear - 1);
  if (!cur?.complete || !prev?.complete) return;
  if (lowCoverage(prev.fiscalYear) || lowCoverage(cur.fiscalYear)) {
    box.textContent = `Not compared with ${dash(prev.fiscalYear)}, because far fewer departments were on FI$Cal then.`;
    return;
  }
  const sum = (d) => filtered(d).reduce((s, f) => s + (f[4] ?? Math.round(f[3] * 100)), 0) / 100;
  const a = sum(docs.get(cur.fiscalYear)), b = sum(docs.get(prev.fiscalYear));
  if (!(a > 0 && b > 0)) return;
  const c = cpi?.california || {};
  const real = c[cur.fiscalYear] && c[prev.fiscalYear] ? (a / c[cur.fiscalYear]) / (b / c[prev.fiscalYear]) - 1 : null;
  const dir = (v) => `${(Math.abs(v) * 100).toFixed(1)}% ${v >= 0 ? "more" : "less"}`;
  box.textContent = `That's ${dir(a / b - 1)} than in ${dash(prev.fiscalYear)} (${moneyWords(b)})` + (real != null ? `, or ${dir(real)} after inflation.` : ".");
}

let showAllYears = false;
/** Companies (or, on a company's page, nothing) by fiscal year, as a table with in-cell bars. */
function renderYears(docs) {
  const panel = $("#lab-years");
  panel.hidden = !!state.c;
  if (state.c) return;
  const years = index.years.slice().reverse();
  const byCompany = new Map();
  for (const y of years) {
    const d = docs.get(y.fiscalYear);
    for (const f of filtered(d, { c: null })) {
      const name = d.companies[f[1]][0];
      let row = byCompany.get(name);
      if (!row) byCompany.set(name, row = { name, seg: d.companies[f[1]][1], cents: {}, total: 0 });
      const v = f[4] ?? Math.round(f[3] * 100);
      row.cents[y.fiscalYear] = (row.cents[y.fiscalYear] || 0) + v;
      row.total += v;
    }
  }
  const rows = [...byCompany.values()].sort((a, b) => b.total - a.total);
  const shown = showAllYears ? rows : rows.slice(0, 15);
  const max = Math.max(1, ...shown.flatMap((r) => Object.values(r.cents).map(Math.abs)));
  const di = state.d ? deptIdx(doc, state.d) : -1;
  $("#lab-years-sub").textContent = `${di >= 0 ? `What ${deptName(di)} paid each company` : "Net payments to each company"} in each fiscal year, as spent. Bar length shows the size of each amount, including net refunds. Click a company to open it.`;
  const head = el("tr", {}, el("th", { scope: "col", text: "Company" }),
    ...years.map((y) => el("th", { scope: "col", class: `num${y.fiscalYear === doc.fiscalYear ? " cur" : ""}${lowCoverage(y.fiscalYear) || !y.complete ? " faint" : ""}`,
      title: !y.complete ? `July ${y.beginYear} through ${y.through} only` : lowCoverage(y.fiscalYear) ? "Far fewer departments on FI$Cal" : null },
    `’${y.fiscalYear.slice(2, 4)}–${y.fiscalYear.slice(5, 7)}`)));
  const body = shown.map((r) => el("tr", {},
    el("th", { scope: "row" }, el("button", { type: "button", class: "link", onclick: () => set_({ c: r.name }) }, r.name)),
    ...years.map((y) => {
      const v = r.cents[y.fiscalYear];
      const w = v ? Math.max(2, Math.round(Math.abs(v) / max * 100)) : 0;
      return el("td", { class: `num bar-cell${y.fiscalYear === doc.fiscalYear ? " cur" : ""}`, style: `--w:${w}%`,
        title: v == null ? "No payments" : `${r.name}, ${dash(y.fiscalYear)}: ${money(v / 100, { digits: 2 })}` },
      v == null ? "" : money(v / 100));
    })));
  const host = $("#lab-years-table");
  host.replaceChildren(el("div", { class: "table-wrap" }, el("table", { class: "data years-table" },
    el("caption", { class: "sr-only" }, "Payments to each company by fiscal year"), el("thead", {}, head), el("tbody", {}, body))));
  host.firstChild.scrollLeft = host.firstChild.scrollWidth;  // on a phone, start at the newest years
  if (rows.length > 15) {
    host.append(el("button", { type: "button", class: "ghost small", onclick: () => { showAllYears = !showAllYears; renderYears(docs); } },
      showAllYears ? "Show the top 15" : `Show all ${rows.length}`));
  }
}

// ---------------------------------------------------------------- download
function downloadYear() {
  const header = ["fiscal_year", "business_unit", "department", "department_open_fiscal_name", "agency", "company", "company_group", "purchase_type", "amount"];
  const fmt = (c) => `${c < 0 ? "-" : ""}${Math.floor(Math.abs(c) / 100)}.${String(Math.abs(c) % 100).padStart(2, "0")}`;
  const rows = doc.flows.map((f) => [doc.fiscalYear, doc.departments[f[0]][0], deptName(f[0]), doc.departments[f[0]][1], agencyName(f[0]), companyName(f[1]),
    segLabel(doc.companies[f[1]][1]), index.purchaseTypes[f[2]][1], fmt(f[4] ?? Math.round(f[3] * 100))]);
  downloadCSV(`california-analytical-chemistry-payments-${doc.fiscalYear}${doc.complete ? "" : "-partial"}.csv`, [header, ...rows]);
}

// ---------------------------------------------------------------- controls
function renderChips() {
  const box = $("#lab-segs");
  box.replaceChildren(...Object.entries(index.segments).map(([k, s]) => el("button", {
    type: "button", "aria-pressed": String(state.segs.has(k)), title: s.note,
    onclick: () => {
      const next = new Set(state.segs);
      if (next.has(k)) { if (next.size > 1) next.delete(k); } else next.add(k);
      set_({ segs: next });
    },
  }, s.label)));
}

/** Payees that were considered and not counted, with amounts, so the choice can be checked. */
function renderLeftOut() {
  const item = $("#lab-left-out-item");
  const groups = index.leftOut || [];
  item.hidden = !groups.length;
  if (!groups.length) return;
  const latest = index.default;
  const total = (g) => Object.values(g.cents).reduce((s, v) => s + v, 0);
  chartTable($("#lab-left-out"), "Payees considered and not counted",
    [{ label: "Payee" }, { label: "Why it isn't counted" }, { label: dash(latest), num: true }, { label: "All years", num: true }],
    [...groups].sort((a, b) => total(b) - total(a)).map((g) => ({
      key: g.label, cells: [g.label, g.why, money((g.cents[latest] || 0) / 100), money(total(g) / 100)],
    })), { current: null });
}

function renderChecks() {
  const li = $("#lab-checks");
  if (!li) return;
  const st = index.stats || {};
  const nFiles = Object.keys(index.sourceFiles || {}).length;
  const when = new Date(index.generatedAt).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  li.textContent = `Latest update (${when}): all ${nFiles} monthly vendor files were read, ${(st.rows || 0).toLocaleString("en-US")} accounting lines in all (one invoice can take several), of which ${(st.matched || 0).toLocaleString("en-US")} went to the ${Object.keys(index.companyInfo).length} companies listed here.`
    + (st.skipped ? ` ${st.skipped} matching rows couldn't be read.` : " Every matching row could be read.")
    + (st.repeatedRows ? ` ${st.repeatedRows.toLocaleString("en-US")} of those lines, ${money(st.repeatedCents / 100)} net, repeat another line in every column${st.repeatedAcrossFiles == null ? "" : st.repeatedAcrossFiles ? `, ${st.repeatedAcrossFiles.toLocaleString("en-US")} of them in a different monthly file` : ", always within the same monthly file"}. They are counted, because the files don't show whether they are errors or separate units on one invoice.` : "");
  renderLeftOut();
  const list = $("#lab-company-list");
  if (list) {
    list.replaceChildren(...Object.entries(index.segments).map(([k, s]) => {
      const names = Object.entries(index.companyInfo).filter(([, i]) => i.segment === k).map(([c]) => c);
      return el("li", {}, el("strong", { text: `${s.label}: ` }), names.join(", ") || "none", s.note ? ` (${s.note})` : "");
    }));
  }
}

function writeState({ push = false } = {}) {
  const segs = [...state.segs].sort().join(",");
  writeHash({
    view: "lab", fy: state.fy, c: state.c, d: state.d,
    segs: segs === defaultSegs().sort().join(",") ? null : segs, adj: trendOpts.adjusted ? "1" : null,
  }, { replace: !push });
}

function render() {
  const flows = filtered(doc);
  renderChips();
  renderText(flows);
  renderMain(flows);
  renderTypes(flows);
  renderDepts(flows);
  renderDetail();
  renderTrend();
  $("#lab-year").value = doc.fiscalYear;
  writeState();
}

async function load() {
  const entry = index.years.find((y) => y.fiscalYear === state.fy) || index.years.find((y) => y.fiscalYear === index.default) || index.years[0];
  state.fy = entry.fiscalYear;
  doc = normalize(await loadJSON(DATA + entry.file));
  // A counted company stays open in a year without payments; only unknown names are dropped.
  if (state.c && !index.companyInfo[state.c]) state.c = null;
  if (state.d && deptIdx(doc, state.d) < 0) state.d = null;
}

async function set_(patch) {
  const fyChanged = patch.fy && patch.fy !== state.fy;
  if ("c" in patch || "d" in patch || patch.segs) { showAll = false; showAllYears = false; }
  state = { ...state, ...patch };
  if (fyChanged) await load();
  writeState({ push: true });
  render();
  $("#lab-headline").scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

export async function showLab() {
  const h = readHash();
  if (!mounted) {
    mounted = true;
    try {
      let stateIndex;
      [index, cpi, stateIndex, names] = await Promise.all([loadJSON(DATA + "index.json"), loadJSON("data/cpi.json").catch(() => null),
        loadJSON("data/state/index.json").catch(() => null), loadJSON("data/state/department-names.json").catch(() => null)]);
      if (stateIndex) {
        const latest = stateIndex.years.find((y) => y.complete) || stateIndex.years[0];
        coverage = { latest, byYear: new Map(stateIndex.years.map((y) => [y.fiscalYear, y.departments])) };
      }
    } catch (e) {
      $("#lab-headline").textContent = "Analytical chemistry data is not available yet.";
      $("#lab-sub").textContent = "The monthly update job has not produced it yet. Check back after it runs.";
      $("#lab-grid").hidden = true;
      return;
    }
    const sel = $("#lab-year");
    for (const y of index.years) sel.append(el("option", { value: y.fiscalYear }, `${dash(y.fiscalYear)}${y.complete ? "" : ` (through ${y.through})`}`));
    sel.addEventListener("change", () => set_({ fy: sel.value }));
    $("#lab-csv").addEventListener("click", downloadYear);
    renderChecks();
    let t;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => { if (!$("#lab-view").hidden && doc) render(); }, 150); });
    window.addEventListener("themechange", () => { if (!$("#lab-view").hidden && doc) render(); });
  }
  if (!index) return;
  const segs = h.segs ? new Set(h.segs.split(",").filter((k) => index.segments[k])) : new Set(defaultSegs());
  state = { fy: h.fy || null, c: h.c || null, d: h.d || null, segs: segs.size ? segs : new Set(defaultSegs()) };
  trendOpts.adjusted = h.adj === "1" && !!cpi;
  await load();
  render();
}
