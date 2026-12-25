// State spending: a zoomable Sankey from fund groups to agencies to departments.
import {
  $, el, money, moneyWords, pct, dash, truncate, showTip, moveTip, hideTip,
  readHash, writeHash, loadJSON, cssVar, officialName as officialNameOf,
} from "./util.js";
import { columnChart, downloadCSV, chartTable, trendTools, deflator } from "./charts.js";

const DATA = "data/state/";

// Fixed fund -> color slot, so a fund keeps its color in every view and year.
const FUND_ORDER = ["General Fund", "Special Funds", "Federal Funds", "Bond Funds", "Other NonGovt Cost Funds"];
const FUND_LABEL = {
  "Other NonGovt Cost Funds": "Other non-governmental cost funds",
  "Other NonGovt Cost Fund": "Other non-governmental cost funds",
};
const AGENCY_LABEL = {
  "Bus Consumer Srvcs & Housing": "Business, Consumer Services & Housing",
  "Legislative, Judicial, & Exec": "Legislative, Judicial & Executive",
};
const OFFSET_NAME = "Negative entries";
// Account-type names as Open FI$Cal stores them -> display name and a short
// description based on the State Administrative Manual, section 7670.
const TYPE_INFO = {
  "Personal services": ["Personal services", "Salaries, wages and employee benefits."],
  "Operating Expense & Equipment": ["Operating expenses & equipment", "Goods and services other than personal services and special items of expense."],
  "Special Items of Expense": ["Special items of expense", "Large or special-purpose expenditures that normally have their own appropriation, such as medical and health care payments."],
  "Deductions (Trust, Agency, Fee": ["Deductions (trust, agency & feeder funds)", "Payments out of money held in trust, agency or feeder funds."],
  "Internal Cost Recovery": ["Internal cost recovery", "Allocated costs of central service agencies."],
  "Unclassified Expenses": ["Unclassified expenses", "Expenditures not described by any other account."],
  "Prior Year Adjustments": ["Prior-year adjustments", "Adjustments to prior-year appropriations."],
  "Unappropriated Expenses": ["Unappropriated expenses", "Expenditures not appropriated in the Budget Act, such as refunds to reverted appropriations."],
};
const typeName = (t) => (TYPE_INFO[doc.spendTypes[t]] || [doc.spendTypes[t]])[0];
const typeNote = (t) => (TYPE_INFO[doc.spendTypes[t]] || [])[1];
const OTHER_DEPTS = "Other departments";

let index = null;
let names = null;  // official department names (Department of Finance), optional
let cpi = null;    // California CPI by fiscal year (Department of Finance), optional
let trendOpts = { adjusted: false, table: false };
let doc = null;    // current fiscal-year file
let prep = null;   // precomputed sums for doc
let zoom = { type: "all" };
let showTable = false;
let mounted = false;

const fundName = (f) => FUND_LABEL[doc.funds[f]] || doc.funds[f];
const agencyName = (a) => AGENCY_LABEL[doc.agencies[a]] || doc.agencies[a];
// Departments: the Department of Finance's official name where the business
// unit matches, otherwise Open FI$Cal's (abbreviated) name.
const officialName = (bu) => officialNameOf(names, bu);
const deptNameOf = (dep) => officialName(dep[0]) || dep[1];
const deptName = (x) => deptNameOf(doc.departments[x]);
// Chart labels have little room, so the leading "Department of" of a full
// name is dropped there ("Department of State Hospitals" -> "State Hospitals").
// Tooltips, headings, tables and downloads keep the full name.
const shortLabel = (name) => name.replace(/^(California |State )?Department of (the )?(?=[A-Z])/, "");

function deptNameNote(x) {
  const [bu, fiscal] = doc.departments[x];
  const current = names?.names?.[bu];
  if (names?.renamed?.[bu] && current) return `Now called ${current}.`;
  if (names?.keep?.[bu] && current) return `Official name: ${current}.`;
  const official = officialName(bu);
  if (official && official.toLowerCase() !== fiscal.toLowerCase()) return `Open FI$Cal name: ${fiscal}.`;
  return null;
}

function fundSlot(f) {
  const name = doc.funds[f];
  const known = FUND_ORDER.indexOf(name);
  if (known >= 0) return known + 1;
  const unknown = doc.funds.filter((n) => !FUND_ORDER.includes(n)).sort();
  const slot = FUND_ORDER.length + 1 + unknown.indexOf(name);
  return slot <= 7 ? slot : null;
}
const fundOrder = (f) => { const s = fundSlot(f); return s ?? 99; };
const fundColor = (f) => { const s = fundSlot(f); return cssVar(s ? `--s${s}` : "--s-other"); };

// ---------------------------------------------------------------- prepare
function prepare(d) {
  const F = d.funds.length, D = d.departments.length;
  const netFD = new Float64Array(F * D);
  const netDT = Array.from({ length: D }, () => new Map());
  for (const [f, dep, t, v] of d.flows) {
    netFD[f * D + dep] += v;
    netDT[dep].set(t, (netDT[dep].get(t) || 0) + v);
  }
  const drawn = (f, dep) => Math.max(0, netFD[f * D + dep]);
  const deptDrawn = new Float64Array(D), deptNet = new Float64Array(D);
  let excluded = 0;
  for (let f = 0; f < F; f++) for (let dep = 0; dep < D; dep++) {
    const v = netFD[f * D + dep];
    deptNet[dep] += v;
    if (v > 0) deptDrawn[dep] += v; else excluded += v;
  }
  const agencyOf = d.departments.map((x) => x[2]);
  const agencyNet = new Float64Array(d.agencies.length);
  agencyOf.forEach((a, dep) => { agencyNet[a] += deptNet[dep]; });
  const fundNet = new Float64Array(F);
  for (let f = 0; f < F; f++) for (let dep = 0; dep < D; dep++) fundNet[f] += netFD[f * D + dep];
  return { F, D, netFD, netDT, drawn, deptDrawn, deptNet, agencyOf, agencyNet, fundNet, excluded };
}

// ---------------------------------------------------------------- graphs
function addLink(map, source, target, value, f) {
  if (!(value > 0)) return;
  const key = `${source}|${target}|${f}`;
  const l = map.get(key);
  if (l) l.value += value; else map.set(key, { source, target, value, fund: f });
}

function graphOverview() {
  const { F, D, drawn, deptDrawn, agencyOf } = prep;
  const total = d3.sum(deptDrawn);
  const ranked = d3.range(D).filter((x) => deptDrawn[x] > 0).sort((a, b) => deptDrawn[b] - deptDrawn[a]);
  const shown = new Set(ranked.filter((x, i) => i < 14 && deptDrawn[x] >= total * 0.0075));
  const agencyVal = new Float64Array(doc.agencies.length);
  ranked.forEach((x) => { agencyVal[agencyOf[x]] += deptDrawn[x]; });
  const agencyRank = d3.range(doc.agencies.length).sort((a, b) => agencyVal[b] - agencyVal[a]);
  const aOrder = new Map(agencyRank.map((a, i) => [a, i]));

  const nodes = [], links = new Map();
  const rest = ranked.filter((x) => !shown.has(x));
  for (let f = 0; f < F; f++) nodes.push({ id: `f${f}`, kind: "fund", f, name: fundName(f), order: fundOrder(f), net: prep.fundNet[f] });
  agencyRank.forEach((a, i) => { if (agencyVal[a] > 0) nodes.push({ id: `a${a}`, kind: "agency", a, name: agencyName(a), order: i, net: prep.agencyNet[a] }); });
  for (const x of shown) nodes.push({ id: `d${x}`, kind: "dept", d: x, name: deptName(x), short: shortLabel(deptName(x)), order: aOrder.get(agencyOf[x]) * 1e3 - deptDrawn[x] / total, net: prep.deptNet[x] });
  nodes.push({ id: "other", kind: "other", name: `${OTHER_DEPTS} (${rest.length})`, order: 1e9, net: d3.sum(rest, (x) => prep.deptNet[x]),
    members: rest.map((x) => [x, prep.deptNet[x]]) });

  for (const x of ranked) {
    const a = agencyOf[x];
    for (let f = 0; f < F; f++) {
      const v = drawn(f, x);
      addLink(links, `f${f}`, `a${a}`, v, f);
      addLink(links, `a${a}`, shown.has(x) ? `d${x}` : "other", v, f);
    }
  }
  return { nodes, links: [...links.values()], heads: ["Fund group", "Agency", "Department"], total, netTotal: doc.totals.net };
}

function typeStage(nodes, links, groups) {
  // Spending types for groups of departments. Types with a net negative
  // amount (internal cost recovery, adjustments...) can't be drawn as bands
  // leaving a department, so their exact total is drawn flowing in instead.
  const { netDT } = prep;
  const typeVal = new Map(), negByType = new Map();
  let negTotal = 0;
  for (const [nodeId, members] of groups) {
    let neg = 0;
    for (const x of members) {
      for (const [t, v] of netDT[x]) {
        if (v > 0) {
          typeVal.set(t, (typeVal.get(t) || 0) + v);
          addLink(links, nodeId, `t${t}`, v, -1);
        } else if (v < 0) {
          neg -= v;
          negByType.set(t, (negByType.get(t) || 0) - v);
        }
      }
    }
    if (neg > 0) { negTotal += neg; addLink(links, "offset", nodeId, neg, -2); }
  }
  [...typeVal.entries()].sort((a, b) => b[1] - a[1]).forEach(([t, v], i) =>
    nodes.push({ id: `t${t}`, kind: "type", t, name: typeName(t), order: i, net: v }));
  if (negTotal > 0) {
    nodes.push({ id: "offset", kind: "offset", name: OFFSET_NAME, order: 1e9, net: -negTotal,
      detail: [...negByType.entries()].sort((a, b) => b[1] - a[1]) });
  }
}

function graphAgency(a) {
  const { F, D, drawn, deptDrawn, agencyOf } = prep;
  const members = d3.range(D).filter((x) => agencyOf[x] === a && deptDrawn[x] > 0).sort((p, q) => deptDrawn[q] - deptDrawn[p]);
  const shown = members.slice(0, members.length > 24 ? 23 : 24);
  const rest = members.slice(shown.length);
  const nodes = [], links = new Map();
  const inAgency = d3.range(D).filter((x) => agencyOf[x] === a);
  for (let f = 0; f < F; f++) nodes.push({ id: `f${f}`, kind: "fund", f, name: fundName(f), order: fundOrder(f), net: d3.sum(inAgency, (x) => prep.netFD[f * D + x]) });
  shown.forEach((x, i) => nodes.push({ id: `d${x}`, kind: "dept", d: x, name: deptName(x), short: shortLabel(deptName(x)), order: i, net: prep.deptNet[x] }));
  if (rest.length) nodes.push({ id: "other", kind: "other", name: `${OTHER_DEPTS} (${rest.length})`, order: 1e9, net: d3.sum(rest, (x) => prep.deptNet[x]),
    members: rest.map((x) => [x, prep.deptNet[x]]) });
  for (const x of members) for (let f = 0; f < F; f++) addLink(links, `f${f}`, rest.includes(x) ? "other" : `d${x}`, drawn(f, x), f);
  const groups = shown.map((x) => [`d${x}`, [x]]);
  if (rest.length) groups.push(["other", rest]);
  typeStage(nodes, links, groups);
  return { nodes, links: [...links.values()], heads: ["Fund group", "Department", "Spending type"], total: d3.sum(members, (x) => deptDrawn[x]), netTotal: prep.agencyNet[a] };
}

function graphFund(f) {
  const { D, drawn, agencyOf } = prep;
  const vals = d3.range(D).map((x) => drawn(f, x));
  const total = d3.sum(vals);
  const ranked = d3.range(D).filter((x) => vals[x] > 0).sort((p, q) => vals[q] - vals[p]);
  const shown = new Set(ranked.filter((x, i) => i < 16 && vals[x] >= total * 0.006));
  const agencyVal = new Map();
  ranked.forEach((x) => agencyVal.set(agencyOf[x], (agencyVal.get(agencyOf[x]) || 0) + vals[x]));
  const agencyRank = [...agencyVal.keys()].sort((p, q) => agencyVal.get(q) - agencyVal.get(p));
  const aOrder = new Map(agencyRank.map((a, i) => [a, i]));
  const netOf = (x) => prep.netFD[f * D + x];
  const rest = ranked.filter((x) => !shown.has(x));
  const nodes = [{ id: `f${f}`, kind: "fund", f, name: fundName(f), order: 0, static: true, net: prep.fundNet[f] }], links = new Map();
  agencyRank.forEach((a, i) => nodes.push({ id: `a${a}`, kind: "agency", a, name: agencyName(a), order: i, net: d3.sum(d3.range(D).filter((x) => agencyOf[x] === a), netOf) }));
  for (const x of shown) nodes.push({ id: `d${x}`, kind: "dept", d: x, name: deptName(x), short: shortLabel(deptName(x)), order: aOrder.get(agencyOf[x]) * 1e3 - vals[x] / total, net: netOf(x) });
  if (rest.length) nodes.push({ id: "other", kind: "other", name: `${OTHER_DEPTS} (${rest.length})`, order: 1e9, net: d3.sum(rest, netOf),
    members: rest.map((x) => [x, netOf(x)]) });
  for (const x of ranked) {
    addLink(links, `f${f}`, `a${agencyOf[x]}`, vals[x], f);
    addLink(links, `a${agencyOf[x]}`, shown.has(x) ? `d${x}` : "other", vals[x], f);
  }
  return { nodes, links: [...links.values()], heads: ["Fund group", "Agency", "Department"], total, netTotal: prep.fundNet[f] };
}

function graphDept(x) {
  const { F, drawn, deptDrawn } = prep;
  const nodes = [], links = new Map();
  for (let f = 0; f < F; f++) nodes.push({ id: `f${f}`, kind: "fund", f, name: fundName(f), order: fundOrder(f), net: prep.netFD[f * prep.D + x] });
  nodes.push({ id: `d${x}`, kind: "dept", d: x, name: deptName(x), short: shortLabel(deptName(x)), order: 0, static: true, net: prep.deptNet[x] });
  for (let f = 0; f < F; f++) addLink(links, `f${f}`, `d${x}`, drawn(f, x), f);
  typeStage(nodes, links, [[`d${x}`, [x]]]);
  return { nodes, links: [...links.values()], heads: ["Fund group", "Department", "Spending type"], total: deptDrawn[x], netTotal: prep.deptNet[x] };
}

function currentGraph(twoLevels) {
  const g = zoom.type === "agency" ? graphAgency(zoom.a)
    : zoom.type === "fund" ? graphFund(zoom.f)
      : zoom.type === "dept" ? graphDept(zoom.d) : graphOverview();
  if (twoLevels) {
    // Phones show two levels at a time; tapping a band goes one level deeper.
    const drop = zoom.type === "all" || zoom.type === "fund" ? new Set(["dept", "other"]) : new Set(["type", "offset"]);
    const gone = new Set(g.nodes.filter((n) => drop.has(n.kind)).map((n) => n.id));
    g.nodes = g.nodes.filter((n) => !gone.has(n.id));
    g.links = g.links.filter((l) => !gone.has(l.source) && !gone.has(l.target));
    g.heads = g.heads.slice(0, 2);
  }
  // keep only nodes that carry a link
  const used = new Set(g.links.flatMap((l) => [l.source, l.target]));
  g.nodes = g.nodes.filter((n) => used.has(n.id));
  return g;
}

// ---------------------------------------------------------------- render
function linkColor(l) {
  return l.fund >= 0 ? fundColor(l.fund) : cssVar("--s-other");
}

const clickable = (n) => zoomTarget(n) || (n.kind === "other" && n.members?.length);

function zoomTarget(n) {
  if (n.static) return null;
  if (n.kind === "fund") return { type: "fund", f: n.f };
  if (n.kind === "agency") return { type: "agency", a: n.a };
  if (n.kind === "dept") return { type: "dept", d: n.d };
  return null;
}

function renderSankey() {
  const svg = d3.select("#sankey");
  const frame = $("#sankey-frame .scroll-x");
  const twoLevels = frame.clientWidth < 640;
  const width = twoLevels ? Math.max(300, frame.clientWidth) : Math.max(760, frame.clientWidth);
  const g = currentGraph(twoLevels);
  svg.classed("two-levels", twoLevels);
  if (!g.links.length) {
    // e.g. a department whose amounts this year net to zero or less: nothing can be drawn
    svg.selectAll("*").remove();
    svg.attr("viewBox", `0 0 ${width} 120`).attr("width", width).attr("height", 120);
    svg.append("text").attr("class", "label").attr("x", 12).attr("y", 60)
      .text(`Nothing to draw: net spending here in ${dash(doc.fiscalYear)} is ${money(g.netTotal ?? 0)}, with no positive amounts.`);
    renderLegend({ links: [] });
    renderTable({ links: [] }, g);
    return;
  }
  $("#sankey-frame .hint").textContent = twoLevels
    ? "This screen shows two levels at a time. Tap a fund, agency or department to go one level deeper."
    : "Click or press Enter on a fund, agency or department to zoom in. Hover for amounts.";
  const byCol = d3.rollup(g.nodes, (v) => v.length, (n) => n.kind);
  const tallest = Math.max(...byCol.values());
  const height = Math.round(Math.max(twoLevels ? 380 : 540, Math.min(1200, tallest * (twoLevels ? 27 : 33) + 70)));
  const narrow = width < 940;
  const ml = twoLevels ? 96 : narrow ? 132 : 186, mr = twoLevels ? 168 : narrow ? 178 : 238, mt = 30, mb = 8;

  const sankey = d3.sankey()
    .nodeId((d) => d.id)
    .nodeWidth(14)
    .nodePadding(twoLevels ? 11 : 15)
    .nodeAlign(d3.sankeyJustify)
    .nodeSort((a, b) => a.order - b.order)
    .linkSort((a, b) => (a.source === b.source
      ? (a.target.y0 - b.target.y0) || (fundOrderOf(a) - fundOrderOf(b))
      : (a.source.y0 - b.source.y0) || (fundOrderOf(a) - fundOrderOf(b))))
    .extent([[ml, mt], [width - mr, height - mb]]);
  const graph = sankey({ nodes: g.nodes.map((n) => ({ ...n })), links: g.links.map((l) => ({ ...l })) });
  g.total = d3.sum(graph.nodes.filter((n) => n.depth === 0), (n) => n.value);

  svg.attr("viewBox", `0 0 ${width} ${height}`).attr("width", width).attr("height", height);
  svg.selectAll("*").remove();
  svg.classed("hovering", false);

  // column headings
  const cols = d3.groups(graph.nodes, (n) => n.depth).sort((a, b) => a[0] - b[0]);
  const lastDepth = d3.max(graph.nodes, (n) => n.depth);
  svg.append("g").selectAll("text").data(cols).join("text")
    .attr("class", "col-head")
    .attr("x", ([depth, ns]) => depth === 0 ? ns[0].x1 : depth === lastDepth ? ns[0].x0 : ns[0].x0)
    .attr("y", 14)
    .attr("text-anchor", ([depth]) => depth === 0 ? "end" : "start")
    .text(([depth]) => g.heads[Math.min(depth, g.heads.length - 1)]);

  const link = svg.append("g").selectAll("path").data(graph.links).join("path")
    .attr("class", "link")
    .attr("d", d3.sankeyLinkHorizontal())
    .attr("stroke", linkColor)
    .attr("stroke-width", (d) => Math.max(1, d.width))
    .on("pointerenter", (e, d) => { focusLinks([d]); showTip(e, linkTip(d, g)); })
    .on("pointermove", moveTip)
    .on("pointerleave", () => { focusLinks(null); hideTip(); });

  // DOM (and tab) order follows the picture: column by column, top to bottom.
  const ordered = graph.nodes.slice().sort((a, b) => a.depth - b.depth || a.y0 - b.y0);
  const node = svg.append("g").selectAll("g").data(ordered).join("g")
    .attr("class", (d) => `node${clickable(d) ? "" : " static"}`)
    .attr("tabindex", 0)
    .attr("role", (d) => (clickable(d) ? "button" : "img"))
    .attr("aria-label", (d) => `${d.name}, ${money(amountOf(d))}${zoomTarget(d) ? ". Press Enter to zoom in." : clickable(d) ? ". Press Enter to list them." : ""}`);
  node.append("rect").attr("class", "hit")
    .attr("x", (d) => d.x0 - 6).attr("y", (d) => d.y0 - 2)
    .attr("width", (d) => d.x1 - d.x0 + 12).attr("height", (d) => Math.max(8, d.y1 - d.y0 + 4))
    .attr("fill", "transparent").attr("stroke", "none");
  node.append("rect").attr("class", "mark")
    .attr("x", (d) => d.x0).attr("y", (d) => d.y0)
    .attr("width", (d) => d.x1 - d.x0).attr("height", (d) => Math.max(1, d.y1 - d.y0))
    .attr("rx", 2)
    .attr("fill", (d) => (d.kind === "fund" ? fundColor(d.f) : cssVar("--ink-2")));

  const enter = (e, d) => {
    const ls = [...d.sourceLinks, ...d.targetLinks];
    focusLinks(ls);
    showTip(e, nodeTip(d, g));
  };
  node.on("pointerenter", enter).on("focus", enter)
    .on("pointermove", moveTip)
    .on("pointerleave blur", () => { focusLinks(null); hideTip(); })
    .on("click", (e, d) => activate(d))
    .on("keydown", (e, d) => {
      if ((e.key === "Enter" || e.key === " ") && clickable(d)) { e.preventDefault(); activate(d); }
    });

  // labels
  const maxChars = (d) => (twoLevels ? (d.depth === 0 ? 13 : 23)
    : d.depth === 0 ? (narrow ? 17 : 25) : d.depth === lastDepth ? (narrow ? 22 : 32) : (narrow ? 20 : 30));
  const pad = sankey.nodePadding();
  const label = node.filter((d) => d.y1 - d.y0 + pad >= 15)
    .append("text").attr("class", "label")
    .attr("x", (d) => (d.depth === 0 ? d.x0 - 8 : d.x1 + 8))
    .attr("y", (d) => (d.y0 + d.y1) / 2)
    .attr("text-anchor", (d) => (d.depth === 0 ? "end" : "start"));
  label.each(function (d) {
    const t = d3.select(this);
    const h = d.y1 - d.y0 + pad;
    const max = maxChars(d);
    // up to two lines of name, then the amount, as space allows
    const text = d.short || d.name;
    let lines = [text];
    if (text.length > max && h >= 44) {
      const words = text.split(" ");
      let first = "";
      while (words.length && (first + " " + words[0]).trim().length <= max) first = (first + " " + words.shift()).trim();
      lines = first ? [first, truncate(words.join(" "), max)] : [truncate(text, max)];
    } else lines = [truncate(text, max)];
    const showAmt = h >= (lines.length > 1 ? 58 : 36);
    const total = lines.length + (showAmt ? 1 : 0);
    lines.forEach((text, i) => t.append("tspan").attr("x", t.attr("x"))
      .attr("dy", i === 0 ? `${0.35 - (total - 1) * 0.6}em` : "1.2em").text(text));
    if (showAmt) t.append("tspan").attr("class", "amt").attr("x", t.attr("x")).attr("dy", "1.2em").text(money(amountOf(d)));
  });

  function focusLinks(ls) {
    if (!ls) { svg.classed("hovering", false); link.classed("on", false); return; }
    const on = new Set(ls);
    svg.classed("hovering", true);
    link.classed("on", (l) => on.has(l));
  }

  renderLegend(graph);
  renderTable(graph, g);
}

function fundOrderOf(l) { return l.fund >= 0 ? fundOrder(l.fund) : 100 + Math.abs(l.fund); }

// Labels show net amounts (what Open FI$Cal reports); band sizes can be
// slightly larger because negative amounts can't be drawn.
const amountOf = (d) => (d.net != null ? d.net : d.value);

function nodeTip(d, g) {
  const rows = [{ cls: "tt-value", text: money(amountOf(d)) }, { cls: "tt-name", text: d.name }];
  if (d.kind === "dept") {
    rows.push({ cls: "tt-sub", text: `${agencyName(prep.agencyOf[d.d])}, business unit ${doc.departments[d.d][0]}` });
    const note = deptNameNote(d.d);
    if (note) rows.push({ cls: "tt-sub", text: note });
  }
  if (d.kind === "type" && typeNote(d.t)) rows.push({ cls: "tt-sub", text: typeNote(d.t) });
  if (d.kind === "offset") {
    rows.push({ cls: "tt-sub", text: "Spending types with a net negative amount. They reduce net spending, so they're drawn flowing in:" });
    for (const [t, v] of d.detail.slice(0, 5)) rows.push({ cls: "tt-sub", text: `${typeName(t)}: ${money(-v)}` });
  } else if (g.netTotal && d.net != null && d.kind !== "type") {
    rows.push({ cls: "tt-sub", text: `${pct(d.net / g.netTotal)} of ${money(g.netTotal)} net` });
  }
  if (d.net != null && d.kind !== "offset" && Math.abs(d.value - d.net) >= Math.max(1, Math.abs(d.net) * 0.005)) {
    rows.push({ cls: "tt-sub", text: `Band drawn at ${money(d.value)}, because negative amounts can't be drawn.` });
  }
  if (zoomTarget(d)) rows.push({ cls: "tt-sub", text: "Click to zoom in" });
  else if (clickable(d)) rows.push({ cls: "tt-sub", text: "Click to list them" });
  return rows;
}

function linkTip(l, g) {
  const rows = [{ cls: "tt-value", text: money(l.value) },
    { cls: "tt-name", text: `${l.source.name} to ${l.target.name}` }];
  if (l.fund >= 0 && l.source.kind !== "fund") rows.push({ key: fundColor(l.fund), text: fundName(l.fund) });
  rows.push({ cls: "tt-sub", text: `${pct(l.value / l.target.value)} of ${truncate(l.target.name, 40)}` });
  return rows;
}

function renderLegend(graph) {
  const box = $("#fund-legend");
  box.replaceChildren();
  const funds = [...new Set(graph.links.filter((l) => l.fund >= 0).map((l) => l.fund))].sort((a, b) => fundOrder(a) - fundOrder(b));
  for (const f of funds) box.append(el("span", { class: "key" }, el("span", { class: "sw", style: `background:${fundColor(f)}` }), fundName(f)));
  if (graph.links.some((l) => l.fund < 0)) {
    box.append(el("span", { class: "key" }, el("span", { class: "sw", style: `background:${cssVar("--s-other")}` }), "Spending type (not split by fund)"));
  }
}

function renderTable(graph, g) {
  const wrap = $("#state-table");
  wrap.hidden = !showTable;
  if (!showTable) return;
  const rows = [...graph.links].sort((a, b) => b.value - a.value);
  const table = el("table", { class: "data" },
    el("caption", { class: "sr-only" }, "Flows shown in the chart"),
    el("thead", {}, el("tr", {}, el("th", { text: "From" }), el("th", { text: "To" }), el("th", { text: "Fund group" }),
      el("th", { class: "num", text: "Amount" }), el("th", { class: "num", text: "Share" }))),
    el("tbody", {}, rows.map((l) => el("tr", {},
      el("td", { text: l.source.name }), el("td", { text: l.target.name }),
      el("td", { text: l.fund >= 0 ? fundName(l.fund) : "—" }),
      el("td", { class: "num", text: money(l.value) }), el("td", { class: "num", text: pct(l.value / g.total) })))));
  wrap.replaceChildren(table);
}

// ---------------------------------------------------------------- text
function headline() {
  const fy = dash(doc.fiscalYear);
  const partial = !doc.complete;
  if (zoom.type === "all") {
    const net = doc.totals.net;
    return [partial ? `So far in ${fy}, Open FI$Cal shows ${moneyWords(net)} of spending by California state departments.`
      : `In ${fy}, Open FI$Cal shows ${moneyWords(net)} of spending by California state departments.`,
    "Follow it from the funds that paid for it to the agencies and departments that spent it. A few large departments are not in Open FI$Cal; see the notes below the chart."];
  }
  if (zoom.type === "agency") {
    const n = prep.agencyOf.filter((a, x) => a === zoom.a && prep.deptDrawn[x] > 0).length;
    return [`${agencyName(zoom.a)}: ${moneyWords(prep.agencyNet[zoom.a])} in ${fy}.`,
      `${n} department${n === 1 ? "" : "s"} in this agency, by the funds that paid for them and what the money was spent on.`];
  }
  if (zoom.type === "fund") {
    return [`${fundName(zoom.f)}: ${moneyWords(prep.fundNet[zoom.f])} of spending in ${fy}.`,
      "Which agencies and departments this group of funds paid for."];
  }
  const x = zoom.d;
  return [`${deptName(x)}: ${moneyWords(prep.deptNet[x])} in ${fy}.`,
    `Part of ${agencyName(prep.agencyOf[x])}. Where its money came from and what it was spent on.`];
}

function renderText() {
  const [h, sub] = headline();
  $("#state-headline").textContent = h;
  $("#state-sub").textContent = sub;

  const crumbs = $("#state-crumbs");
  crumbs.replaceChildren();
  const trail = [{ label: "All spending", z: { type: "all" } }];
  if (zoom.type === "agency") trail.push({ label: agencyName(zoom.a), z: zoom });
  if (zoom.type === "fund") trail.push({ label: fundName(zoom.f), z: zoom });
  if (zoom.type === "dept") {
    const a = prep.agencyOf[zoom.d];
    trail.push({ label: agencyName(a), z: { type: "agency", a } }, { label: deptName(zoom.d), z: zoom });
  }
  trail.forEach((c, i) => {
    if (i) crumbs.append(el("span", { class: "sep", "aria-hidden": "true" }, "›"));
    const last = i === trail.length - 1;
    crumbs.append(el("button", { type: "button", "aria-current": last ? "true" : null, onclick: last ? null : () => go(c.z) }, c.label));
  });

  const notes = [];
  if (!doc.complete) notes.push(`${dash(doc.fiscalYear)} isn't complete: these figures cover July ${doc.beginYear} through ${doc.through}, and recent months can still change.`);
  const latest = index.years.find((y) => y.complete) || index.years[0];
  const me = index.years.find((y) => y.fiscalYear === doc.fiscalYear);
  if (me && latest && me.departments < latest.departments * 0.75) {
    notes.push(`Fewer departments appear in Open FI$Cal for ${dash(doc.fiscalYear)} (${me.departments}) than for ${dash(latest.fiscalYear)} (${latest.departments}), so its totals are not comparable with later years.`);
  }
  const notice = $("#state-notice");
  notice.textContent = notes.join(" ");
  notice.hidden = !notes.length;

  // panel below the chart
  const below = $("#state-below");
  below.replaceChildren();
  if (zoom.type === "fund") {
    const rows = doc.fundDetail.filter((r) => r[0] === zoom.f).slice(0, 12);
    below.append(el("div", { class: "panel" },
      el("h2", { text: `Largest funds in ${fundName(zoom.f)}` }),
      el("p", { class: "panel-sub", text: `Net spending charged to each fund in ${dash(doc.fiscalYear)}.` }),
      el("table", { class: "data" },
        el("thead", {}, el("tr", {}, el("th", { text: "Fund" }), el("th", { text: "Code" }), el("th", { class: "num", text: "Amount" }))),
        el("tbody", {}, rows.map((r) => el("tr", {}, el("td", { text: r[2] || "—" }), el("td", { text: r[1] }), el("td", { class: "num", text: money(r[3]) })))))));
  }
  const excluded = Math.abs(prep.excluded);
  const updated = doc.source.filesUpdated ? new Date(doc.source.filesUpdated) : null;
  const fmtDate = (dt) => dt.toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  below.append(el("p", { class: "small-note" },
    `Source: Open FI$Cal monthly spending files${updated ? ` (last updated ${fmtDate(updated)})` : ""}, ${doc.totals.rows.toLocaleString("en-US")} transactions recorded in fiscal year ${dash(doc.fiscalYear)}. `,
    excluded >= 1 ? `Net-negative fund amounts not drawn this year: ${money(excluded)}. ` : "",
    `Processed ${fmtDate(new Date(doc.generatedAt))}.`));
}

// ---------------------------------------------------------------- state + routing
function zoomToHash() {
  const base = { view: "state", fy: doc?.fiscalYear, adj: trendOpts.adjusted ? "1" : null };
  if (zoom.type === "agency") base.agency = doc.agencies[zoom.a];
  if (zoom.type === "fund") base.fund = doc.funds[zoom.f];
  if (zoom.type === "dept") base.dept = doc.departments[zoom.d][0] + ":" + doc.departments[zoom.d][1];
  return base;
}

function zoomFromHash(h) {
  if (h.agency) { const a = doc.agencies.indexOf(h.agency); if (a >= 0) return { type: "agency", a }; }
  if (h.fund) { const f = doc.funds.indexOf(h.fund); if (f >= 0) return { type: "fund", f }; }
  if (h.dept) {
    const exact = doc.departments.findIndex((x) => `${x[0]}:${x[1]}` === h.dept);
    const byBu = exact >= 0 ? exact : doc.departments.findIndex((x) => x[0] === h.dept.split(":")[0]);
    if (byBu >= 0) return { type: "dept", d: byBu };
  }
  return { type: "all" };
}

function activate(d) {
  if (d.kind === "other") showOthers(d);
  else go(zoomTarget(d));
}

/** Lists the departments drawn together as "Other departments", each with a button to open it. */
function showOthers(d) {
  hideTip();
  const below = $("#state-below");
  below.querySelector("#others-panel")?.remove();
  const rows = d.members.slice().sort((a, b) => b[1] - a[1]);
  const panel = el("div", { class: "panel", id: "others-panel", tabindex: "-1" },
    el("h2", { text: `The ${rows.length} departments in “${OTHER_DEPTS}”` }),
    el("p", { class: "panel-sub", text: `Too small to draw separately in this view. Net spending in ${dash(doc.fiscalYear)}${zoom.type === "fund" ? ` from ${fundName(zoom.f)}` : ""}.` }),
    el("div", { class: "table-wrap" }, el("table", { class: "data" },
      el("thead", {}, el("tr", {}, el("th", { text: "Department" }), el("th", { text: "Agency" }), el("th", { class: "num", text: "Amount" }))),
      el("tbody", {}, rows.map(([x, v]) => el("tr", {},
        el("td", {}, el("button", { type: "button", class: "link", onclick: () => go({ type: "dept", d: x }) }, deptName(x))),
        el("td", { text: agencyName(prep.agencyOf[x]) }), el("td", { class: "num", text: money(v) })))))));
  below.prepend(panel);
  panel.focus({ preventScroll: true });
  panel.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

function go(z) {
  if (!z) return;
  hideTip();
  zoom = z;
  writeHash(zoomToHash(), { replace: false });
  draw();
  $("#state-headline").scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

function draw() {
  renderText();
  renderSankey();
  renderTrend();
}

// ---------------------------------------------------------------- finder
function finderEntries() {
  const out = [];
  doc.funds.forEach((n, f) => out.push({ label: fundName(f), alt: [n], kind: "Fund group", z: { type: "fund", f } }));
  doc.agencies.forEach((n, a) => out.push({ label: agencyName(a), alt: [n], kind: "Agency", z: { type: "agency", a } }));
  doc.departments.forEach((dep, x) => out.push({
    label: deptName(x), alt: [dep[1], dep[0]], kind: `Department in ${agencyName(dep[2])}, business unit ${dep[0]}`, z: { type: "dept", d: x },
  }));
  return out;
}

function fillFinder() {
  const seen = new Set();
  $("#state-find-list").replaceChildren(...finderEntries().filter((e) => !seen.has(e.label) && seen.add(e.label))
    .map((e) => el("option", { value: e.label, label: e.kind })));
}

function find(text) {
  const q = text.trim().toLowerCase();
  const status = $("#state-find-status");
  if (!q) { status.textContent = ""; return; }
  const entries = finderEntries();
  const exact = entries.filter((e) => [e.label, ...e.alt].some((n) => n.toLowerCase() === q));
  const partial = q.length >= 3 ? entries.filter((e) => [e.label, ...e.alt].some((n) => n.toLowerCase().includes(q))) : [];
  const hits = exact.length ? exact : partial;
  if (hits.length === 1 || (exact.length && new Set(exact.map((e) => JSON.stringify(e.z))).size === 1)) {
    status.textContent = "";
    $("#state-find").value = "";
    go(hits[0].z);
  } else if (hits.length > 1) {
    status.textContent = `${hits.length} matches. Keep typing or pick one from the list.`;
  } else {
    status.textContent = `Nothing called “${text.trim()}” in ${dash(doc.fiscalYear)}. Try part of the name or a four-digit business-unit code.`;
  }
}

function switchYear(fy) {
  const keep = zoomToHash();  // stay zoomed on the same fund, agency or department
  return loadYear(fy, keep).then(() => writeHash(zoomToHash(), { replace: false }));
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

/** Net spending in cents by business unit for the entity, in one year's file (null if it isn't there). */
function netsIn(d, key) {
  let match = () => true;
  if (key.type === "fund") { const f = d.funds.indexOf(key.name); if (f < 0) return null; match = (fl) => fl[0] === f; }
  if (key.type === "agency") { const a = d.agencies.indexOf(key.name); if (a < 0) return null; match = (fl) => d.departments[fl[1]][2] === a; }
  if (key.type === "dept") { const x = d.departments.findIndex((dep) => dep[0] === key.bu); if (x < 0) return null; match = (fl) => fl[1] === x; }
  const byBu = new Map();
  for (const fl of d.flows) {
    if (!match(fl)) continue;
    const bu = d.departments[fl[1]][0];
    byBu.set(bu, (byBu.get(bu) || 0) + (fl[4] ?? Math.round(fl[3] * 100)));
  }
  return byBu;
}
const sumCents = (m) => { let c = 0; for (const v of m.values()) c += v; return c; };
function netIn(d, key) { const m = netsIn(d, key); return m ? sumCents(m) / 100 : null; }

/**
 * Change from the previous fiscal year for the current view. Years are only
 * compared when both are complete and the same departments carry the
 * spending: if departments holding more than 1% of either year's amount are
 * in Open FI$Cal in one year only, the change would mostly measure coverage.
 */
function yearChange(key, cur, prev) {
  if (!cur?.complete || !prev?.complete) return null;
  const a = netsIn(cur, key), b = netsIn(prev, key);
  if (!a || !b) return null;
  const ta = sumCents(a), tb = sumCents(b);
  if (!(ta > 0 && tb > 0)) return null;
  let onlyA = 0, onlyB = 0;
  for (const [bu, v] of a) if (!b.has(bu)) onlyA += Math.abs(v);
  for (const [bu, v] of b) if (!a.has(bu)) onlyB += Math.abs(v);
  if (onlyA > 0.01 * ta || onlyB > 0.01 * tb) return { comparable: false, prev: prev.fiscalYear };
  const c = cpi?.california || {};
  const real = c[cur.fiscalYear] && c[prev.fiscalYear] ? (ta / c[cur.fiscalYear]) / (tb / c[prev.fiscalYear]) - 1 : null;
  return { comparable: true, prev: prev.fiscalYear, prevValue: tb / 100, nominal: ta / tb - 1, real };
}

function changeText(c) {
  if (!c) return "";
  if (!c.comparable) return `Not compared with ${dash(c.prev)}, because departments joined or left Open FI$Cal in between and would distort the change.`;
  const dir = (v) => `${(Math.abs(v) * 100).toFixed(1)}% ${v >= 0 ? "more" : "less"}`;
  return `That's ${dir(c.nominal)} than in ${dash(c.prev)} (${moneyWords(c.prevValue)})`
    + (c.real != null ? `, or ${dir(c.real)} after inflation.` : ".");
}

function zoomKey() {
  if (zoom.type === "fund") return { type: "fund", name: doc.funds[zoom.f], label: fundName(zoom.f) };
  if (zoom.type === "agency") return { type: "agency", name: doc.agencies[zoom.a], label: agencyName(zoom.a) };
  if (zoom.type === "dept") return { type: "dept", bu: doc.departments[zoom.d][0], label: deptName(zoom.d) };
  return { type: "all", label: "State spending" };
}

/**
 * The rows behind the change from the previous year: departments, or spending types on a
 * department's own page. Works in cents, so the rows always add up to the total.
 */
function renderMovers(key, cur, prev) {
  const panel = $("#state-movers");
  const entry = (d) => index.years.find((y) => y.fiscalYear === d?.fiscalYear);
  const latest = index.years.find((y) => y.complete) || index.years[0];
  const covered = (d) => entry(d)?.departments >= latest.departments * 0.75;
  panel.hidden = true;
  if (!cur?.complete || !prev?.complete || !covered(cur) || !covered(prev)) return;
  const byType = key.type === "dept";
  const collect = (d) => {
    if (!byType) return netsIn(d, key);
    const m = new Map(), x = d.departments.findIndex((dep) => dep[0] === key.bu);
    if (x < 0) return null;
    for (const fl of d.flows) if (fl[1] === x) m.set(d.spendTypes[fl[2]], (m.get(d.spendTypes[fl[2]]) || 0) + (fl[4] ?? Math.round(fl[3] * 100)));
    return m;
  };
  const a = collect(prev), b = collect(cur);
  if (!a || !b) return;
  const label = (id) => {
    if (byType) return (TYPE_INFO[id] || [id])[0];
    return deptNameOf([cur, prev].map((d) => d.departments.find((dep) => dep[0] === id)).find(Boolean));
  };
  const all = [...new Set([...a.keys(), ...b.keys()])].map((id) => ({ id, was: a.get(id), now: b.get(id), diff: (b.get(id) || 0) - (a.get(id) || 0) }))
    .filter((r) => r.diff !== 0).sort((p, q) => Math.abs(q.diff) - Math.abs(p.diff));
  if (all.length < 2) return;
  const shown = all.slice(0, all.length <= 9 ? 9 : 8), rest = all.slice(shown.length);
  const sum = (rows, k) => rows.reduce((t, r) => t + (r[k] || 0), 0);
  const signed = (c) => (c > 0 ? "+" : "") + money(c / 100);
  const max = Math.abs(shown[0].diff);
  const bar = (c) => el("span", { class: `delta ${c < 0 ? "down" : "up"}`, "aria-hidden": "true" }, el("i", { style: `width:${Math.max(1, Math.abs(c) / max * 50)}%` }));
  const row = (name, was, now, diff, opts = {}) => el("tr", { class: opts.cls || null },
    el("th", { scope: "row" }, name, el("small", { text: opts.note || `${money((was || 0) / 100)} to ${money((now || 0) / 100)}` })),
    el("td", {}, opts.cls ? "" : bar(diff)), el("td", { class: "num", text: signed(diff) }));
  const body = shown.map((r) => {
    const x = byType ? -1 : cur.departments.findIndex((dep) => dep[0] === r.id);
    const name = x >= 0 ? el("button", { type: "button", class: "link", onclick: () => go({ type: "dept", d: x }) }, label(r.id)) : label(r.id);
    const only = r.was == null ? `Only in ${dash(cur.fiscalYear)}: ${money(r.now / 100)}` : r.now == null ? `Only in ${dash(prev.fiscalYear)}: ${money(r.was / 100)}` : null;
    return row(name, r.was, r.now, r.diff, { note: only });
  });
  if (rest.length) body.push(row(`${rest.length} other ${byType ? "spending types" : "departments"}`, sum(rest, "was"), sum(rest, "now"), sum(rest, "diff"), { cls: "rest" }));
  body.push(row("Total", sumCents(a), sumCents(b), sumCents(b) - sumCents(a), { cls: "self" }));
  $("#movers-title").textContent = `What changed most since ${dash(prev.fiscalYear)}`;
  $("#movers-sub").textContent = `Net spending in ${dash(cur.fiscalYear)} against ${dash(prev.fiscalYear)}, by ${byType ? "spending type" : "department"}, not adjusted for inflation.`
    + (!byType && shown.some((r) => r.was == null || r.now == null) ? " One listed in only one of the years may have joined or left Open FI$Cal rather than started or stopped spending." : "");
  $("#movers-table").replaceChildren(el("table", { class: "data movers" },
    el("caption", { class: "sr-only" }, "Largest changes from the previous year"),
    el("thead", {}, el("tr", {}, el("th", { scope: "col", text: byType ? "Spending type" : "Department" }), el("td", {}), el("th", { scope: "col", class: "num", text: "Change" }))),
    el("tbody", {}, body)));
  panel.hidden = false;
}

let trendToken = 0;
async function renderTrend() {
  const host = $("#trend-chart");
  if (!host) return;
  const token = ++trendToken;
  const key = zoomKey();
  $("#state-change").textContent = "";
  $("#state-movers").hidden = true;
  const defl = deflator(cpi);
  const adjusted = trendOpts.adjusted && !!defl;
  $("#trend-title").textContent = `${key.label} by fiscal year`;
  $("#trend-tools").replaceChildren(trendTools({ adjusted, table: trendOpts.table, canAdjust: !!defl }, (o) => {
    trendOpts = o;
    writeHash(zoomToHash());
    renderTrend();
  }));
  const latest = index.years.find((y) => y.complete) || index.years[0];
  const lowCoverage = (y) => latest && y.departments < latest.departments * 0.75;
  const prevEntry = index.years.find((y) => y.beginYear === doc.beginYear - 1);
  let values, docs = null;
  if (key.type === "all") values = new Map(index.years.map((y) => [y.fiscalYear, y.net]));
  else {
    if (!allYears) host.replaceChildren(el("p", { class: "empty", text: "Loading other years…" }));
    try {
      docs = await loadAllYears();
      values = new Map([...docs].map(([fy, d]) => [fy, netIn(d, key)]));
    } catch (e) {
      if (token === trendToken) host.replaceChildren(el("p", { class: "empty", text: "Other years couldn't be loaded. Reload the page to try again." }));
      return;
    }
  }
  let prevDoc = prevEntry ? docs?.get(prevEntry.fiscalYear) : null;
  if (!prevDoc && prevEntry) prevDoc = await loadJSON(DATA + prevEntry.file).then(normalize).catch(() => null);
  if (token !== trendToken) return;  // the zoom changed while loading
  $("#state-change").textContent = changeText(yearChange(key, doc, prevDoc));
  renderMovers(key, doc, prevDoc);

  const years = index.years.slice().reverse();
  const rows = years.map((y) => {
    const v = values.get(y.fiscalYear);
    const f = defl?.factor(y.fiscalYear);
    const notes = [];
    if (v == null) notes.push("Not in Open FI$Cal this year.");
    if (!y.complete) notes.push(`July ${y.beginYear} through ${y.through} only.`);
    if (lowCoverage(y)) notes.push(`Only ${y.departments} departments are in Open FI$Cal this year, against ${latest.departments} in ${dash(latest.fiscalYear)}.`);
    const cpiNote = defl && v != null && f == null ? "No California consumer price index for this year yet." : null;
    if (adjusted && cpiNote) notes.push(cpiNote);
    return { y, v, real: v != null && f != null ? v * f : null, notes, tableNotes: adjusted || !cpiNote ? notes : [...notes, cpiNote] };
  });
  const points = rows.map(({ y, v, real, notes }) => ({
    label: y.fiscalYear, value: adjusted ? real : v, emphasis: y.fiscalYear === doc.fiscalYear,
    missing: v == null ? "Not in Open FI$Cal" : "Not adjusted yet",
    partial: !y.complete || lowCoverage(y), note: notes.join(" "),
    onClick: y.fiscalYear === doc.fiscalYear || v == null ? null : () => switchYear(y.fiscalYear),
  }));
  columnChart(host, points);

  const tableHost = $("#trend-table");
  if (trendOpts.table) {
    const cols = [{ label: "Fiscal year" }, { label: "Net spending, as spent", num: true }];
    if (defl) cols.push({ label: `In ${dash(defl.base)} dollars`, num: true });
    cols.push({ label: "Note" });
    chartTable(tableHost, `${key.label} by fiscal year`, cols, rows.slice().reverse().map(({ y, v, real, tableNotes }) => ({
      key: y.fiscalYear,
      cells: [dash(y.fiscalYear), money(v, { digits: 2 }), ...(defl ? [money(real, { digits: 2 })] : []), tableNotes.join(" ")],
    })), { current: doc.fiscalYear });
  } else tableHost.replaceChildren();

  const faded = points.some((p) => p.partial && p.value != null);
  const unadjusted = adjusted && rows.some((r) => r.v != null && r.real == null);
  $("#trend-sub").textContent = (adjusted
    ? `Net spending recorded in each fiscal year, in ${dash(defl.base)} dollars, using the California consumer price index.`
      + (unadjusted ? ` Years after ${dash(defl.base)} are left out until their index is published.` : "")
    : "Net spending recorded in each fiscal year, as spent (not adjusted for inflation).")
    + (faded ? " Lighter columns are years that aren't complete or that include far fewer departments, so they aren't comparable with the rest." : "")
    + " Click a column to show that year.";
}

// ---------------------------------------------------------------- download
function downloadYear() {
  const header = ["fiscal_year", "fund_group", "agency", "business_unit", "department", "department_open_fiscal_name", "spending_type", "amount"];
  const cents = (fl) => fl[4] ?? Math.round(fl[3] * 100);
  const out = doc.flows.slice().sort((p, q) => p[1] - q[1] || p[0] - q[0] || p[2] - q[2]).map((fl) => {
    const dep = doc.departments[fl[1]];
    const c = cents(fl);
    return [doc.fiscalYear, doc.funds[fl[0]], doc.agencies[dep[2]], dep[0], deptNameOf(dep), dep[1], typeName(fl[2]),
      `${c < 0 ? "-" : ""}${Math.floor(Math.abs(c) / 100)}.${String(Math.abs(c) % 100).padStart(2, "0")}`];
  });
  downloadCSV(`california-state-spending-${doc.fiscalYear}${doc.complete ? "" : "-partial"}.csv`, [header, ...out]);
}

function normalize(d) {
  if (d.unit === "cents" && !d._dollars) {
    // Stored in cents so sums are exact; the charts work in dollars.
    for (const fl of d.flows) { fl[4] = fl[3]; fl[3] /= 100; }  // keep exact cents for downloads
    for (const fd of d.fundDetail) fd[3] /= 100;
    d.totals.net = d.totals.netCents / 100;
    d._dollars = true;
  }
  return d;
}

async function loadYear(fy, h = {}) {
  const entry = index.years.find((y) => y.fiscalYear === fy) || index.years.find((y) => y.fiscalYear === index.default) || index.years[0];
  const frame = $("#sankey-frame");
  frame.style.opacity = doc ? "0.55" : "";
  doc = normalize(await loadJSON(DATA + entry.file));
  prep = prepare(doc);
  fillFinder();
  frame.style.opacity = "";
  $("#state-year").value = doc.fiscalYear;
  zoom = zoomFromHash(h);
  writeHash(zoomToHash());
  draw();
}

function renderChecks() {
  const li = $("#state-checks");
  if (!li || !index) return;
  const nFiles = Object.keys(index.sourceFiles || {}).length;
  const st = index.stats || {};
  li.hidden = !nFiles;
  if (!nFiles) return;
  const when = new Date(index.generatedAt).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  const parts = [`Automated checks in the latest update (${when}): all ${nFiles.toLocaleString("en-US")} monthly files Open FI$Cal has posted were read, ${(st.rows || 0).toLocaleString("en-US")} transactions in all.`];
  parts.push(st.skipped ? `${st.skipped.toLocaleString("en-US")} rows couldn't be read and were left out.` : "Every row could be read.");
  if (st.nonExpense) parts.push(`${st.nonExpense.toLocaleString("en-US")} rows used an account outside the expenditure range; they're kept, as Open FI$Cal publishes them.`);
  parts.push("A year is published only when every monthly file was processed, so a failed download can't leave a year short.");
  if (names) {
    parts.push(`Full department names come from the Department of Finance's ${names.source.replace(/^California Department of Finance, /, "")}${names.retrieved ? `, retrieved ${new Date(names.retrieved + "T12:00:00").toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" })}` : ""}.`);
  }
  li.textContent = parts.join(" ");
}

export async function showState() {
  const h = readHash();
  if (!mounted) {
    mounted = true;
    try {
      index = await loadJSON(DATA + "index.json");
    } catch (e) {
      $("#state-headline").textContent = "State spending data is not available yet.";
      $("#state-sub").textContent = "The monthly update job has not finished its first run. Check back after it completes.";
      $("#sankey-frame").hidden = true;
      return;
    }
    [names, cpi] = await Promise.all([
      loadJSON(DATA + "department-names.json").catch(() => null),
      loadJSON("data/cpi.json").catch(() => null),
    ]);
    const finder = $("#state-find");
    finder.addEventListener("change", () => find(finder.value));
    finder.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); find(finder.value); } });
    renderChecks();
    const sel = $("#state-year");
    for (const y of index.years) {
      const partial = y.complete ? "" : ` (through ${y.through})`;
      sel.append(el("option", { value: y.fiscalYear }, `${dash(y.fiscalYear)}${partial}`));
    }
    sel.addEventListener("change", () => switchYear(sel.value));
    $("#state-csv").addEventListener("click", downloadYear);
    $("#state-table-toggle").addEventListener("click", (e) => {
      showTable = !showTable;
      e.currentTarget.setAttribute("aria-pressed", String(showTable));
      e.currentTarget.textContent = showTable ? "Hide table" : "Show as table";
      renderSankey();
    });
    let t;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => { if (!$("#state-view").hidden && doc) { renderSankey(); renderTrend(); } }, 150); });
    window.addEventListener("themechange", () => { if (!$("#state-view").hidden && doc) draw(); });
  }
  if (!index) return;
  trendOpts.adjusted = h.adj === "1" && !!cpi;
  const fy = h.fy || index.default;
  if (!doc || doc.fiscalYear !== fy) await loadYear(fy, h);
  else { zoom = zoomFromHash(h); draw(); }
}
