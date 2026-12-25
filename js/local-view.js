// Cities & counties: per-resident spending on everyday services, compared with neighbors.
import {
  $, el, svgEl, money, perRes, pct, count, dash, median, truncate,
  showTip, moveTip, hideTip, readHash, writeHash, loadJSON, cssVar,
} from "./util.js";
import { lineChart, downloadCSV, chartTable, trendTools, deflator } from "./charts.js";

const DATA = "data/local/";
const GEO = "data/geo/";
const DEFAULT_ENTITY = { cities: "Sacramento", counties: "Sacramento" };
const COMPARE = {
  cities: [["county", "Cities in the same county"], ["near", "Nearest cities"], ["size", "Cities of similar size"]],
  counties: [["neighbors", "Neighboring counties"], ["size", "Counties of similar size"], ["all", "All counties"]],
};

let index = null;
let geo = null;          // { counties: FeatureCollection, neighbors: Map, points: {} }
let doc = null;          // current year file
let rows = [];           // entities with derived numbers
let state = { kind: "cities", fy: null, e: null, s: "police", cmp: "county" };
let mounted = false;
let cpi = null;          // California CPI by fiscal year, optional
let trendOpts = { adjusted: false, table: false };

const groups = () => index[state.kind].groups;
const groupLabel = (k) => (k === "total" ? "All services" : groups().find((g) => g.key === k)?.label || k);
const noun = () => (state.kind === "cities" ? "city" : "county");

// ---------------------------------------------------------------- data
function deriveRows(d) {
  const keys = d.groups;
  return d.entities.map(([name, extra, pop, values, capital, debt, lines]) => {
    const per = {};
    keys.forEach((k, i) => { per[k] = pop > 0 ? values[i] / pop : null; });
    const total = values.reduce((a, b) => a + b, 0);
    per.total = pop > 0 ? total / pop : null;
    return {
      name, pop, values: Object.fromEntries(keys.map((k, i) => [k, values[i]])), total, per,
      county: d.kind === "cities" ? extra : name, area: d.kind === "counties" ? extra : null,
      capital, debt, lines,
    };
  });
}

async function loadGeo() {
  if (geo) return geo;
  const topo = await loadJSON(GEO + "ca-counties.topo.json");
  const counties = topojson.feature(topo, topo.objects.counties);
  const nb = topojson.neighbors(topo.objects.counties.geometries);
  const neighbors = new Map(counties.features.map((f, i) => [f.properties.name, nb[i].map((j) => counties.features[j].properties.name)]));
  let points = {};
  try { points = (await loadJSON(GEO + "city-points.json")).points; } catch (e) { /* map shows counties only */ }
  const lower = new Map(Object.entries(points).map(([k, v]) => [k.toLowerCase(), v]));
  geo = { counties, neighbors, points, pointFor: (name) => points[name] || lower.get(name.toLowerCase()) };
  return geo;
}

function selected() { return rows.find((r) => r.name === state.e) || null; }

function peers(sel, list = rows) {
  if (!sel) return [];
  const others = list.filter((r) => r.per.total != null);
  if (state.kind === "cities") {
    if (state.cmp === "county") return others.filter((r) => r.county === sel.county);
    if (state.cmp === "near") {
      const p = geo.pointFor(sel.name);
      if (!p) return [sel];
      const candidates = [];
      for (const row of others) {
        const q = geo.pointFor(row.name);
        if (row.name !== sel.name && q) candidates.push({ row, distance: d3.geoDistance(p, q) });
      }
      candidates.sort((a, b) => a.distance - b.distance || a.row.name.localeCompare(b.row.name));
      return [sel, ...candidates.slice(0, 12).map((c) => c.row)];
    }
  } else {
    if (state.cmp === "neighbors") {
      const names = new Set([sel.name, ...(geo.neighbors.get(sel.name) || [])]);
      return others.filter((r) => names.has(r.name));
    }
    if (state.cmp === "all") return others;
  }
  // similar size: closest populations on a log scale
  const lp = Math.log(sel.pop || 1);
  return others.slice().sort((a, b) => Math.abs(Math.log(a.pop || 1) - lp) - Math.abs(Math.log(b.pop || 1) - lp)).slice(0, state.kind === "cities" ? 15 : 11);
}

/** Describes the comparison group without the selected place, e.g. "the 12 nearest cities". */
function compareLabel(sel, set) {
  const n = set.filter((r) => r.name !== sel?.name).length;
  const plural = (one, many) => (n === 1 ? one : many);
  if (!sel || n === 0) return "";
  if (state.kind === "cities") {
    if (state.cmp === "county") return `the other ${n} ${plural("city", "cities")} in ${sel.county} County`;
    if (state.cmp === "near") return `the ${n} nearest ${plural("city", "cities")}`;
    return `the ${n} ${plural("city", "cities")} closest in population`;
  }
  if (state.cmp === "neighbors") return `the ${n} neighboring ${plural("county", "counties")}`;
  if (state.cmp === "all") return `the other ${n} counties`;
  return `the ${n} ${plural("county", "counties")} closest in population`;
}

/**
 * The group's median per resident. For one service, places that report nothing for it are
 * left out: usually another agency provides it there, so $0 isn't what the service costs.
 * Fewer than three amounts would make a median that swings with one city's budget.
 */
function groupMedian(list, key) {
  const v = list.map((r) => r.per[key]).filter((x) => x != null && (key === "total" || x > 0));
  return v.length >= (key === "total" ? 2 : 3) ? median(v) : null;
}
const reportingNone = (list, key) => (key === "total" ? 0 : list.filter((r) => !(r.per[key] > 0)).length);

/**
 * Cities pay for different sets of services. When at least a third of the group differs
 * from the selected place on whether a sizable service (5% of its total) is reported at
 * all, compare the totals again without those services.
 */
function sameServices(sel, list) {
  if (!sel || !(sel.per.total > 0) || list.length < 2) return null;
  const uneven = groups().filter((g) => {
    const has = sel.per[g.key] > 0;
    if (list.filter((r) => (r.per[g.key] > 0) !== has).length * 3 < list.length) return false;
    const size = has ? sel.per[g.key] : median(list.map((r) => r.per[g.key]).filter((v) => v > 0));
    return size >= 0.05 * sel.per.total;
  });
  if (!uneven.length || uneven.length === groups().length) return null;
  const rest = (r) => r.per.total - d3.sum(uneven, (g) => r.per[g.key]);
  return { uneven, own: rest(sel), median: median(list.map(rest)) };
}
const listWords = (a) => (a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} and ${a.at(-1)}`);

const others = (sel, set) => set.filter((r) => r.name !== sel?.name);
const placeName = (r) => (state.kind === "cities" ? r.name : `${r.name} County`);

// ---------------------------------------------------------------- text
function renderText(sel, set) {
  const fy = dash(doc.fiscalYear);
  if (!sel) {
    $("#local-headline").textContent = state.e ? `No spending record for ${placeName({ name: state.e })} in ${fy}.` : `Choose a ${noun()} to view spending.`;
    $("#local-fair").hidden = true;
    $("#local-sub").textContent = `Choose another fiscal year or a different ${noun()} to see reported amounts.`;
    return;
  }
  $("#local-headline").textContent = `${placeName(sel)} spent ${perRes(sel.per.total)} per resident on day-to-day services in ${fy}.`;
  const peersOnly = others(sel, set);
  const med = median(peersOnly.map((r) => r.per.total));
  const fix = (doc.corrections || []).find((c) => c.entity === sel.name);
  const endYear = Number(doc.fiscalYear.slice(0, 4)) + 1;
  const parts = [fix
    ? `Population ${count(sel.pop)}. The State Controller's ${fy} report lists ${count(fix.reportedPopulation)}, which is ${fix.swappedWith}'s population (the two are swapped in that report), so this site uses ${count(fix.usedPopulation)}.`
      + (fix.dofEstimate ? ` The Department of Finance's estimate for January 1, ${endYear} is ${count(fix.dofEstimate)}.` : "")
    : `Population ${count(sel.pop)}, as estimated in the same report.`];
  const odd = (index[state.kind].populationCheck?.outliers || []).find((o) => o.entity === sel.name && o.fiscalYear === doc.fiscalYear);
  if (odd) {
    const fewer = odd.dofEstimate < odd.population;
    const vsReport = Math.round((Math.abs(odd.population - odd.dofEstimate) / odd.population) * 100);
    const perResident = Math.round(Math.abs(odd.population / odd.dofEstimate - 1) * 100);
    parts.push(`The Department of Finance estimates ${count(odd.dofEstimate)} for ${odd.dofDate}, ${vsReport}% ${fewer ? "fewer" : "more"} than the report lists; with that figure, per-resident amounts would be ${perResident}% ${fewer ? "higher" : "lower"}.`);
  }
  if (state.cmp === "near" && !geo.pointFor(sel.name)) {
    parts.push("A map location is unavailable for this city. Choose a different comparison group to see peer spending.");
  }
  if (med != null && peersOnly.length >= 2) parts.push(`The median for ${compareLabel(sel, set)} was ${perRes(med)}.`);
  if (sel.capital || sel.debt) {
    parts.push(`Not included above: ${perRes(sel.capital / sel.pop)} per resident on capital projects and ${perRes(sel.debt / sel.pop)} on debt service.`);
  }
  if (state.kind === "cities" && sel.name === "San Francisco") {
    parts.push("San Francisco is a combined city and county, so its totals include services counties usually provide, such as jails, probation, public health and social services.");
  }
  $("#local-sub").textContent = parts.join(" ");
  const fair = sameServices(sel, peersOnly);
  $("#local-fair").hidden = !fair;
  if (fair) {
    const names = listWords(fair.uneven.map((g) => g.label.toLowerCase()));
    $("#local-fair").textContent = `These ${state.kind} don't all pay for the same services. Leaving out ${names}, which some report and others don't, ${placeName(sel)} spent ${perRes(fair.own)} per resident and the median was ${perRes(fair.median)}.`;
  }
}

// ---------------------------------------------------------------- charts
function hbar({ host, data, valueKey, highlight, medianValue, onPick, rowH = 30, labelW = 190, fmt = perRes, ticks: showTicks, blue, clipAt }) {
  host.replaceChildren();
  if (!data.length) { host.append(el("p", { class: "empty", text: "No data for this selection." })); return; }
  const width = Math.max(280, host.clientWidth || 520);
  const stacked = width < 460;           // phones: label above the bar
  const lw = stacked ? 0 : labelW;
  const rh = stacked ? rowH + 14 : rowH;
  const valW = 64;
  const top = 6, height = top + data.length * rh + 26;
  let max = d3.max(data, (d) => Math.max(valueKey(d) || 0, showTicks ? d.tick || 0 : 0)) || 1;
  if (clipAt && clipAt < max) max = clipAt;  // extreme outliers run off the end, marked with a break
  const min = Math.min(0, medianValue ?? 0, ...data.map((d) => Math.min(valueKey(d) ?? 0, showTicks ? d.tick ?? 0 : 0)));
  const x = d3.scaleLinear().domain([min, Math.max(max, medianValue || 0)]).nice().range([lw + (stacked ? 2 : 0), width - valW]);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img" });
  host.append(svg);
  const s = d3.select(svg);

  // gridlines + axis
  const ticks = x.ticks(Math.max(2, Math.min(stacked ? 3 : 5, Math.floor((x.range()[1] - x.range()[0]) / 70))));
  s.append("g").selectAll("line").data(ticks).join("line")
    .attr("x1", (d) => x(d)).attr("x2", (d) => x(d)).attr("y1", top).attr("y2", height - 22)
    .attr("stroke", cssVar("--hair"));
  s.append("g").selectAll("text").data(ticks).join("text").attr("class", "tick-label")
    .attr("x", (d) => x(d)).attr("y", height - 6).attr("text-anchor", "middle")
    .text((d) => (fmt === perRes ? `$${d3.format(d >= 10000 ? "~s" : ",")(d)}` : money(d)));

  const bh = 14;
  const barY = stacked ? rh - bh - 6 : (rh - bh) / 2;
  const row = s.append("g").selectAll("g").data(data).join("g")
    .attr("class", (d) => `bar-row${highlight(d) ? " active" : ""}`)
    .attr("transform", (d, i) => `translate(0,${top + i * rh})`)
    .attr("tabindex", onPick ? 0 : null)
    .attr("role", onPick ? "button" : null)
    .attr("aria-label", (d) => `${d.label}: ${fmt(valueKey(d))}`);
  row.append("rect").attr("class", "hit").attr("x", 0).attr("y", 0).attr("width", width).attr("height", rh).attr("rx", 6);
  row.append("text").attr("class", (d) => `row-label${d.self ? " sel" : ""}`)
    .attr("x", stacked ? 2 : lw - 10).attr("y", stacked ? 14 : rh / 2).attr("dy", stacked ? 0 : "0.35em")
    .attr("text-anchor", stacked ? "start" : "end")
    .text((d) => (stacked ? d.label : truncate(d.label, Math.floor(labelW / 7.4))));
  // bar with a 4px rounded data end, square at the baseline
  row.append("path")
    .attr("fill", (d) => (blue || d.self ? cssVar("--s1") : cssVar("--dim-bar")))
    .attr("d", (d) => {
      const x0 = x(0), x1 = x(Math.min(valueKey(d) || 0, x.domain()[1])), y0 = barY;
      if (x1 === x0) return "";
      const r = Math.min(4, Math.abs(x1 - x0)), end = x1 - Math.sign(x1 - x0) * r;
      return `M${x0},${y0}H${end}Q${x1},${y0} ${x1},${y0 + r}V${y0 + bh - r}Q${x1},${y0 + bh} ${end},${y0 + bh}H${x0}Z`;
    });
  if (showTicks) {
    row.filter((d) => d.tick != null).append("line").attr("class", "median-tick")
      .attr("x1", (d) => x(d.tick)).attr("x2", (d) => x(d.tick))
      .attr("y1", barY - 4).attr("y2", barY + bh + 4);
  }
  const clipped = (d) => (valueKey(d) || 0) > x.domain()[1];
  row.filter(clipped).append("path").attr("class", "break")
    .attr("d", () => { const bx = x.range()[1] - 14; return `M${bx},${barY + bh + 2}l5,${-bh - 4}M${bx + 5},${barY + bh + 2}l5,${-bh - 4}`; });
  row.append("text").attr("class", "row-value")
    .attr("x", (d) => (clipped(d) ? x.range()[1] + 6 : x(Math.max(0, valueKey(d) || 0)) + 6)).attr("y", barY + bh / 2).attr("dy", "0.35em")
    .text((d) => (valueKey(d) == null ? "—" : fmt(valueKey(d))));
  if (medianValue != null) {
    s.append("line").attr("class", "median-line").attr("x1", x(medianValue)).attr("x2", x(medianValue))
      .attr("y1", top - 2).attr("y2", height - 22);
  }
  row.on("pointerenter focus", (e, d) => showTip(e, d.tip))
    .on("pointermove", moveTip)
    .on("pointerleave blur", hideTip);
  if (onPick) {
    row.on("click", (e, d) => onPick(d))
      .on("keydown", (e, d) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(d); } });
  }
}

function renderProfile(sel, set) {
  const host = $("#profile-chart");
  $("#profile-title").textContent = sel ? `${placeName(sel)}: spending per resident` : "Spending per resident";
  if (!sel) { host.replaceChildren(el("p", { class: "empty", text: `No service amounts available for this selection.` })); $("#profile-sub").textContent = ""; return; }
  const peersOnly = others(sel, set);
  $("#profile-sub").textContent = peersOnly.length >= 2
    ? `By service area in ${dash(doc.fiscalYear)}. The upright mark is the median for ${compareLabel(sel, set)}, counting only those that report the service and shown when at least three do. Click a row to compare it.`
    : `By service area in ${dash(doc.fiscalYear)}. This comparison group has too few other places for a median; choose another under “Compare with”. Click a row to compare it.`;
  const data = groups().map((g) => {
    const v = sel.per[g.key];
    const tick = groupMedian(peersOnly, g.key), none = reportingNone(peersOnly, g.key);
    return {
      key: g.key, label: g.label, v, tick, self: g.key === state.s,
      tip: [{ cls: "tt-value", text: `${perRes(v)} per resident` }, { cls: "tt-name", text: g.label },
        { cls: "tt-sub", text: `${money(sel.values[g.key])} in total` },
        { cls: "tt-sub", text: tick != null ? `Median for ${compareLabel(sel, set)}: ${perRes(tick)}` : peersOnly.length ? "Too few places in the group report this for a median" : "" },
        none ? { cls: "tt-sub", text: `${none} of ${peersOnly.length} report none. Another agency may provide it there.` } : null].filter((t) => t && t.text),
    };
  });
  hbar({ host, data, valueKey: (d) => d.v, highlight: (d) => d.key === state.s, onPick: (d) => set_({ s: d.key }), ticks: true, blue: true, rowH: 30, labelW: 258 });
}

let showAllRanks = false;

function renderRank(sel, set) {
  const host = $("#rank-chart");
  const svc = groupLabel(state.s);
  if (!sel) { host.replaceChildren(); $("#rank-sub").textContent = ""; $("#rank-title").textContent = svc; return; }
  const groupText = compareLabel(sel, set);
  $("#rank-title").textContent = groupText ? `${svc}: ${placeName(sel)} and ${groupText}` : `${svc}: ${placeName(sel)}`;
  const med = groupMedian(others(sel, set), state.s), none = reportingNone(others(sel, set), state.s);
  const ranked = set.filter((r) => r.per[state.s] != null).sort((a, b) => b.per[state.s] - a.per[state.s]);
  const me = ranked.findIndex((r) => r.name === sel.name);
  const LIMIT = 21;
  let shown = ranked;
  if (!showAllRanks && ranked.length > LIMIT) {
    const start = Math.max(0, Math.min(ranked.length - LIMIT, me - Math.floor(LIMIT / 2)));
    shown = ranked.slice(start, start + LIMIT);
  }
  let position = "";
  if (me >= 0 && ranked.length > 2) {
    const value = ranked[me].per[state.s];
    const first = ranked.findIndex((r) => r.per[state.s] === value);
    const tied = ranked[first + 1]?.per[state.s] === value;
    position = ` ${placeName(sel)} is ${tied ? "tied for " : ""}${ordinal(first + 1)} highest of these ${ranked.length}.`;
  }
  const windowNote = shown.length < ranked.length ? ` Showing the ${shown.length} closest in rank.` : "";
  const medText = (med != null ? ` The thin line is the median for ${groupText}${none ? " that report this service" : ""} (${perRes(med)}).` : others(sel, set).length >= 2 ? " Too few of them report this service for a median." : "")
    + (none ? ` ${none} of ${others(sel, set).length} report none; another agency, such as a special district or the county, may provide it there.` : "");
  $("#rank-sub").textContent = `Per resident, ${dash(doc.fiscalYear)}.${medText}${position}${windowNote}${ranked.length > 1 ? ` Click a bar to switch to that ${noun()}.` : ""}`;
  const data = shown.map((r) => ({
    name: r.name, label: r.name, v: r.per[state.s], self: r.name === sel.name,
    tip: [{ cls: "tt-value", text: `${perRes(r.per[state.s])} per resident` }, { cls: "tt-name", text: placeName(r) },
      { cls: "tt-sub", text: `${money(r.values[state.s] ?? r.total)} total, population ${count(r.pop)}` }],
  }));
  // Keep the scale readable when a few places with tiny populations are extreme.
  const vals = ranked.map((r) => r.per[state.s]);
  const q90 = d3.quantile(vals.slice().sort((a, b) => a - b), 0.9) || 0;
  const clipAt = Math.max(q90 * 1.4, (sel.per[state.s] || 0) * 1.25, (med || 0) * 2.5);
  hbar({ host, data, valueKey: (d) => d.v, highlight: (d) => d.self, medianValue: med, onPick: (d) => set_({ e: d.name }), rowH: 26, labelW: 170, clipAt });
  if (ranked.length > LIMIT) {
    host.append(el("button", { type: "button", class: "ghost small", onclick: () => { showAllRanks = !showAllRanks; renderRank(sel, set); } },
      showAllRanks ? `Show the ${LIMIT} closest in rank` : `Show all ${ranked.length}`));
  }
  if (data.some((d) => d.v > clipAt)) host.append(el("p", { class: "small-note", text: "Bars marked with a break run past the end of the scale; their full amount is printed beside them." }));
  if (state.kind === "cities" && state.cmp === "county" && set.length <= 2) {
    host.append(el("p", { class: "small-note", text: `This year’s comparison includes ${set.length} reporting ${set.length === 1 ? "city" : "cities"} in ${sel.county} County. Choose “Nearest cities” for a wider comparison.` }));
  }
  if (state.kind === "cities" && set.some((r) => r.name === "San Francisco") && sel.name !== "San Francisco") {
    host.append(el("p", { class: "small-note", text: "San Francisco is a combined city and county, so its amounts include county services." }));
  }
}

function ordinal(n) {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

function seqColors() { return [1, 2, 3, 4, 5].map((i) => cssVar(`--seq-${i}`)); }

function renderMap(sel, set) {
  const host = $("#map-chart");
  host.replaceChildren();
  const svc = groupLabel(state.s);
  $("#map-title").textContent = `${svc} per resident across California`;
  const width = Math.max(280, host.clientWidth || 480);
  const height = Math.round(width * 1.05);
  const proj = d3.geoAlbers().parallels([34, 40.5]).rotate([120, 0]).fitExtent([[6, 6], [width - 6, height - 6]], geo.counties);
  const path = d3.geoPath(proj);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": `Map of ${svc.toLowerCase()} spending per resident` });
  host.append(svg);
  const s = d3.select(svg);

  const vals = rows.map((r) => r.per[state.s]).filter(Number.isFinite);
  const scale = d3.scaleQuantile().domain(vals).range(seqColors());
  const peerNames = new Set(set.map((r) => r.name));
  const byName = new Map(rows.map((r) => [r.name, r]));

  if (state.kind === "counties") {
    s.append("g").selectAll("path").data(geo.counties.features).join("path")
      .attr("d", path)
      .attr("class", (f) => `county choro${f.properties.name === sel?.name ? " sel" : peerNames.has(f.properties.name) ? " peer" : ""}`)
      .style("fill", (f) => { const r = byName.get(f.properties.name); const v = r?.per[state.s]; return Number.isFinite(v) ? scale(v) : cssVar("--raised"); })
      .on("pointerenter", (e, f) => showTip(e, entityTip(byName.get(f.properties.name), f.properties.name)))
      .on("pointermove", moveTip).on("pointerleave", hideTip)
      .on("click", (e, f) => byName.has(f.properties.name) && set_({ e: f.properties.name }));
    s.select(".sel").raise();
    $("#map-sub").textContent = "The color shows spending per resident on this service, from low to high on the scale below. Click a county to select it.";
  } else {
    s.append("g").selectAll("path").data(geo.counties.features).join("path")
      .attr("d", path).attr("class", (f) => `county${f.properties.name === sel?.county ? " home" : ""}`);
    const pts = rows.filter((r) => geo.pointFor(r.name)).map((r) => {
      const [lon, lat] = geo.pointFor(r.name);
      const [px, py] = proj([lon, lat]);
      return { r, px, py };
    });
    const rad = d3.scaleSqrt().domain([0, d3.max(pts, (p) => p.r.pop) || 1]).range([2, 10]);
    pts.sort((a, b) => b.r.pop - a.r.pop);
    s.append("g").selectAll("circle").data(pts).join("circle")
      .attr("class", (p) => `dot${peerNames.has(p.r.name) && p.r.name !== sel?.name ? " peer" : ""}`)
      .attr("cx", (p) => p.px).attr("cy", (p) => p.py).attr("r", (p) => rad(p.r.pop))
      .attr("fill", (p) => { const v = p.r.per[state.s]; return Number.isFinite(v) ? scale(v) : cssVar("--hair"); });
    const me = pts.find((p) => p.r.name === sel?.name);
    if (me) {
      s.append("circle").attr("class", "dot-sel").attr("cx", me.px).attr("cy", me.py).attr("r", rad(me.r.pop) + 4);
      s.append("text").attr("class", "map-label").attr("x", me.px + rad(me.r.pop) + 7).attr("y", me.py).attr("dy", "0.35em")
        .attr("text-anchor", me.px > width * 0.62 ? "end" : "start")
        .attr("dx", me.px > width * 0.62 ? -2 * (rad(me.r.pop) + 7) : 0)
        .text(me.r.name);
    }
    // nearest-dot hover/click layer (hit area much larger than the dots)
    const delaunay = d3.Delaunay.from(pts, (p) => p.px, (p) => p.py);
    const nearest = (e) => {
      const [mx, my] = d3.pointer(e, svg);
      const i = delaunay.find(mx, my);
      const p = pts[i];
      return p && Math.hypot(p.px - mx, p.py - my) < 22 ? p : null;
    };
    s.append("rect").attr("width", width).attr("height", height).attr("fill", "transparent")
      .style("cursor", "pointer")
      .on("pointermove", (e) => { const p = nearest(e); if (p) showTip(e, entityTip(p.r)); else hideTip(); })
      .on("pointerleave", hideTip)
      .on("click", (e) => { const p = nearest(e); if (p) set_({ e: p.r.name }); });
    $("#map-sub").textContent = pts.length
      ? "Each dot is a city, sized by population. The color shows spending per resident on this service, from low to high on the scale below. Outlined dots are the comparison group."
      : "City locations are not available yet.";
  }
  // legend
  const legend = $("#map-legend");
  legend.replaceChildren();
  const q = vals.length ? scale.quantiles() : [];
  legend.append(el("span", { text: "Per resident: low" }),
    el("span", { class: "steps", "aria-hidden": "true" }, seqColors().map((c) => el("span", { style: `background:${c}` }))),
    el("span", { text: `high${q.length ? `, in five equal-size groups split at ${q.map(perRes).join(", ")}` : ""}` }),
    el("span", { class: "steps", "aria-hidden": "true" }, el("span", { style: `background:${state.kind === "counties" ? cssVar("--raised") : cssVar("--hair")};width:14px;box-shadow:0 0 0 1px ${cssVar("--base")} inset` })),
    el("span", { text: "no per-resident figure" }));
}

function entityTip(r, fallbackName) {
  if (!r && fallbackName === "San Francisco") {
    return [{ cls: "tt-name", text: "San Francisco" }, { cls: "tt-sub", text: "A combined city and county; it reports to the State Controller as a city. Switch to Cities to see it." }];
  }
  if (!r) return [{ cls: "tt-name", text: fallbackName ? `${fallbackName} County` : "" }, { cls: "tt-sub", text: "No report for this year" }];
  const v = r.per[state.s];
  return [{ cls: "tt-value", text: `${perRes(v)} per resident` },
    { cls: "tt-name", text: state.kind === "cities" ? `${r.name} (${r.county} County)` : `${r.name} County` },
    { cls: "tt-sub", text: `${groupLabel(state.s)}, population ${count(r.pop)}` }];
}

function renderLines(sel) {
  const host = $("#lines-table");
  host.replaceChildren();
  if (!sel) { $("#lines-sub").textContent = ""; return; }
  $("#lines-sub").textContent = `The State Controller's report lines behind each service area for ${placeName(sel)}, ${dash(doc.fiscalYear)}.`;
  const lines = sel.lines.map(([li, v]) => ({ group: doc.lines[li][0], line: doc.lines[li][1], v }));
  const order = new Map(groups().map((g, i) => [g.key, i]));
  lines.sort((a, b) => (a.group === state.s ? -1 : 0) - (b.group === state.s ? -1 : 0) || order.get(a.group) - order.get(b.group) || b.v - a.v);
  const body = el("tbody");
  let current = null;
  for (const l of lines) {
    if (l.group !== current) {
      current = l.group;
      const sum = d3.sum(lines.filter((x) => x.group === current), (x) => x.v);
      body.append(el("tr", { class: `group${current === state.s ? " self" : ""}` },
        el("th", { scope: "rowgroup", text: groupLabel(current) }),
        el("td", { class: "num", text: money(sum) }), el("td", { class: "num", text: perRes(sum / sel.pop) })));
    }
    body.append(el("tr", { class: "line" }, el("td", { text: l.line }),
      el("td", { class: "num", text: money(l.v) }), el("td", { class: "num", text: perRes(l.v / sel.pop) })));
  }
  const table = el("table", { class: "data lines-table" },
    el("thead", {}, el("tr", {}, el("th", { text: "Service area and report line" }),
      el("th", { class: "num", text: "Amount" }), el("th", { class: "num", text: "Per resident" }))), body);
  host.append(el("div", { class: "table-wrap" }, table));
}

// ---------------------------------------------------------------- over time
const allLocal = {};
function loadAllLocal(kind) {
  if (!allLocal[kind]) {
    allLocal[kind] = Promise.all(index[kind].years.map((fy) => loadJSON(`${DATA}${kind}-${fy}.json`)
      .then((d) => [fy, { doc: d, rows: deriveRows(d) }])))
      .then((pairs) => new Map(pairs))
      .catch((e) => { delete allLocal[kind]; throw e; });
  }
  return allLocal[kind];
}

/**
 * A year whose day-to-day total is at least 1.5 times the years on both sides
 * (or the only one of them there is), with the report line behind most of the gap.
 * These are usually one-off payments, so a year like this isn't a normal budget.
 */
function oneYearJump(name, fy, years, labels) {
  const at = (y) => { const d = y && years.get(y); const row = d?.rows.find((r) => r.name === name); return row && row.total > 0 ? { fy: y, d: d.doc, row } : null; };
  const i = labels.indexOf(fy), me = at(fy), before = at(labels[i - 1]), after = at(labels[i + 1]);
  const sides = [before, after].filter(Boolean);
  if (!me || !sides.length || sides.some((s) => me.row.total < 1.5 * s.row.total)) return null;
  const base = before || after;
  const byLine = (x) => new Map(x.row.lines.map(([li, v]) => [x.d.lines[li].join("|"), v]));
  const was = byLine(base);
  let top = null;
  for (const [key, v] of byLine(me)) {
    const extra = v - (was.get(key) || 0);
    if (!top || extra > top.extra) top = { group: key.split("|")[0], line: key.split("|").slice(1).join("|"), v, was: was.get(key) || 0, extra };
  }
  if (top.extra < 0.5 * (me.row.total - base.row.total)) top = null;
  return { fy, before, after, total: me.row.total, top, base };
}

function jumpText(j) {
  const x = (s, when) => `${(j.total / s.row.total).toFixed(1)} times ${when} (${dash(s.fy)})`;
  const sides = [j.before && x(j.before, "the year before"), j.after && x(j.after, "the year after")].filter(Boolean).join(" and ");
  return `${dash(j.fy)} stands out: total day-to-day spending was ${sides}. `
    + (j.top ? `Most of the difference is one report line, “${j.top.line}”: ${money(j.top.v)}, against ${money(j.top.was)} in ${dash(j.base.fy)}. ` : "The difference is spread over several report lines. ")
    + "A one-time payment, such as paying down pension debt, can do this. The report doesn't say what the money was for, so compare this year with care."
    + (j.before && !j.after ? " There's no later report yet to show whether it lasted." : "");
}

let trendToken = 0;
async function renderTrend() {
  const sel = state.e ? { name: state.e } : null;
  const host = $("#trend-local");
  const token = ++trendToken;
  const svc = groupLabel(state.s);
  const defl = deflator(cpi);
  const adjusted = trendOpts.adjusted && !!defl;
  $("#local-change").textContent = "";
  $("#local-notice").hidden = true;
  $("#trend-local-title").textContent = sel ? `${svc} per resident over time` : "Over time";
  $("#trend-local-tools").replaceChildren(sel ? trendTools({ adjusted, table: trendOpts.table, canAdjust: !!defl }, (o) => {
    trendOpts = o;
    writeState();
    renderTrend();
  }) : "");
  if (!sel) { host.replaceChildren(); $("#trend-local-table").replaceChildren(); $("#trend-local-sub").textContent = ""; return; }
  const kind = state.kind;
  if (!allLocal[kind]) host.replaceChildren(el("p", { class: "empty", text: "Loading other years…" }));
  let years;
  try { years = await loadAllLocal(kind); } catch (e) {
    if (token === trendToken) host.replaceChildren(el("p", { class: "empty", text: "Other years couldn't be loaded. Reload the page to try again." }));
    return;
  }
  if (token !== trendToken || kind !== state.kind) return;
  const labels = index[kind].years.slice().reverse();
  const mine = [], med = [], markers = {}, notes = {}, totals = [];
  let groupSizes = [];
  for (const fy of labels) {
    const { doc: d, rows: rs } = years.get(fy);
    const me = rs.find((r) => r.name === sel.name);
    const f = adjusted ? defl.factor(fy) : 1;
    const adj = (v) => (v == null || f == null ? null : v * f);
    mine.push(adj(me ? me.per[state.s] ?? null : null));
    totals.push(me ? me.per.total : null);
    const set = me ? peers(me, rs) : [];
    const rest = others(me, set);
    groupSizes.push(rest.length);
    med.push(adj(groupMedian(rest, state.s)));
    const fix = (d.corrections || []).find((c) => c.entity === sel.name);
    if (fix) { markers[fy] = "*"; notes[fy] = `Population corrected: the report lists ${count(fix.reportedPopulation)}, ${fix.swappedWith}'s population.`; }
    else if (!me) notes[fy] = `No report from ${placeName(sel)} this year.`;
    const jump = oneYearJump(sel.name, fy, years, labels);
    if (jump && fy === state.fy) { $("#local-notice").textContent = jumpText(jump); $("#local-notice").hidden = false; }
    if (jump && (state.s === "total" || jump.top?.group === state.s)) {
      markers[fy] = (markers[fy] || "") + "†";
      notes[fy] = [notes[fy], jump.top ? `One-year jump, mostly “${jump.top.line}” (${money(jump.top.v)}).` : "One-year jump over several report lines."].filter(Boolean).join(" ");
    }
    if (adjusted && f == null && me) notes[fy] = [notes[fy], "No California consumer price index for this year yet."].filter(Boolean).join(" ");
  }
  // Change in day-to-day spending per resident from the previous year, for the headline.
  const i = labels.indexOf(state.fy);
  if (i > 0 && totals[i] != null && totals[i - 1] > 0) {
    const c = cpi?.california || {};
    const nominal = totals[i] / totals[i - 1] - 1;
    const real = c[labels[i]] && c[labels[i - 1]] ? (totals[i] / c[labels[i]]) / (totals[i - 1] / c[labels[i - 1]]) - 1 : null;
    const dir = (v) => `${(Math.abs(v) * 100).toFixed(1)}% ${v >= 0 ? "more" : "less"}`;
    $("#local-change").textContent = `Per resident, that's ${dir(nominal)} than in ${dash(labels[i - 1])} (${perRes(totals[i - 1])})`
      + (real != null ? `, or ${dir(real)} after inflation.` : ".");
  }
  const series = [{ name: placeName(sel), short: sel.name, color: cssVar("--s1"), values: mine, missing: adjusted ? "Not adjusted yet" : "No report" }];
  if (med.some((v) => v != null)) {
    series.push({ name: `Median for ${compareText()}`, short: "Median", color: cssVar("--ink-2"), dashed: true, values: med });
  }
  lineChart(host, labels, series, { markers, notes, current: state.fy, onPick: (fy) => set_({ fy }) });
  if (trendOpts.table) {
    const unit = adjusted ? ` (${dash(defl.base)} dollars)` : "";
    chartTable($("#trend-local-table"), `${svc} per resident over time`,
      [{ label: "Fiscal year" }, { label: `${sel.name}${unit}`, num: true }, ...(series[1] ? [{ label: `Median${unit}`, num: true }] : []), { label: "Note" }],
      labels.map((fy, k) => ({ key: fy, cells: [dash(fy) + (markers[fy] || ""), perRes(mine[k]), ...(series[1] ? [perRes(med[k])] : []), notes[fy] || ""] })).reverse(),
      { current: state.fy });
  } else $("#trend-local-table").replaceChildren();
  const lo = d3.min(groupSizes.filter((n) => n > 0)), hi = d3.max(groupSizes);
  $("#trend-local-sub").textContent = `${placeName(sel)} each year` + (series.length > 1 ? `, against the median for ${compareText()} ${state.s === "total" ? "" : " that report this service"} that year` : ". Too few reporting peers for a median")
    + (lo && hi && lo !== hi && state.cmp !== "all" ? ` (${lo} to ${hi} places, as reports came in)` : "")
    + (adjusted ? `. In ${dash(defl.base)} dollars, using the California consumer price index.` : ". As spent, not adjusted for inflation.")
    + " Click a year to show it."
    + (Object.values(markers).some((m) => m.includes("*")) ? " * Population corrected that year." : "")
    + (Object.values(markers).some((m) => m.includes("†")) ? " † Spending jumped for one year; select that year for details." : "");
}

/** The comparison choice in words, without counts (they vary by year). */
function compareText() {
  const sel = selected();
  if (state.kind === "cities") {
    if (state.cmp === "county") return sel ? `other cities in ${sel.county} County` : "other cities in the same county";
    if (state.cmp === "near") return "the nearest cities";
    return "cities closest in population";
  }
  if (state.cmp === "neighbors") return "neighboring counties";
  if (state.cmp === "all") return "all other counties";
  return "counties closest in population";
}

// ---------------------------------------------------------------- download
function downloadYear() {
  const gs = groups();
  const header = ["fiscal_year", state.kind === "cities" ? "city" : "county"];
  if (state.kind === "cities") header.push("county");
  header.push("population", "population_note", "current_expenditures", "current_per_resident");
  for (const g of gs) header.push(`${g.key}`, `${g.key}_per_resident`);
  header.push("capital_outlay", "debt_service");
  const fixes = new Map((doc.corrections || []).map((c) => [c.entity, c]));
  const dollars = (v) => (v == null ? "" : (Math.round(v * 100) / 100).toFixed(2));
  const out = rows.slice().sort((a, b) => a.name.localeCompare(b.name)).map((r) => {
    const fix = fixes.get(r.name);
    const line = [doc.fiscalYear, r.name];
    if (state.kind === "cities") line.push(r.county);
    line.push(r.pop, fix ? `corrected: report lists ${fix.reportedPopulation} (${fix.swappedWith})` : "",
      dollars(r.total), dollars(r.per.total));
    for (const g of gs) line.push(dollars(r.values[g.key] ?? 0), dollars(r.per[g.key]));
    line.push(dollars(r.capital || 0), dollars(r.debt || 0));
    return line;
  });
  downloadCSV(`california-${state.kind}-${doc.fiscalYear}.csv`, [header, ...out]);
}

function renderChips() {
  let chips = $("#service-chips");
  if (!chips) {
    chips = el("div", { class: "chips", id: "service-chips", role: "group", "aria-label": "Service area" });
    $("#local-view .filters").after(chips);
  }
  chips.replaceChildren(...[{ key: "total", label: "All services" }, ...groups()].map((g) =>
    el("button", { type: "button", "aria-pressed": String(g.key === state.s), onclick: () => set_({ s: g.key }) }, g.label)));
}

// ---------------------------------------------------------------- state
function syncControls() {
  document.querySelectorAll("#kind-seg button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.kind === state.kind)));
  $("#entity-label").textContent = state.kind === "cities" ? "City" : "County";
  const list = $("#entity-list");
  list.replaceChildren(...rows.map((r) => el("option", { value: r.name })));
  $("#entity-input").value = state.e || "";
  const ys = $("#local-year");
  ys.replaceChildren(...index[state.kind].years.map((y) => el("option", { value: y }, dash(y))));
  ys.value = state.fy;
  const cs = $("#compare-set");
  cs.replaceChildren(...COMPARE[state.kind].map(([k, label]) => el("option", { value: k }, label)));
  cs.value = state.cmp;
}

function renderSource() {
  let note = $("#local-source");
  if (!note) {
    note = el("p", { class: "small-note", id: "local-source" });
    document.querySelector(".local-grid").after(note);
  }
  const src = index[state.kind].source || {};
  const updated = src.updatedAt ? new Date(src.updatedAt + "T12:00:00").toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" }) : null;
  const checks = (index[state.kind].checks || []).filter((c) => c.entities);
  const passed = checks.filter((c) => c.matched === c.entities);
  const failed = checks.filter((c) => c.matched !== c.entities);
  let checkText = "";
  for (const c of passed) checkText += ` In ${dash(c.fiscalYear)}, the report lines match the separately published totals for all ${c.entities} ${state.kind}.`;
  for (const c of failed) {
    const gap = c.largestGap ? ` by ${c.largestGap.percent < 0.1 ? "under 0.1" : c.largestGap.percent}% at most (${c.largestGap.name})` : "";
    checkText += ` In ${dash(c.fiscalYear)}, ${c.matched} of ${c.entities} ${state.kind} match to the dollar. For the other ${c.entities - c.matched}, the Controller's two datasets differ${gap}, so these figures may still be revised.`;
  }
  const pc = index[state.kind].populationCheck?.years?.[state.fy];
  if (pc && pc.compared) {
    checkText += ` Populations: ${Math.round((pc.within3 / pc.compared) * 100)}% of the ${pc.compared} ${state.kind} are within 3% of the Department of Finance's estimates for ${dash(state.fy)}.`;
  }
  const fixes = new Set((index[state.kind].corrections || []).map((c) => `${c.entity}|${c.fiscalYear}`)).size;
  if (fixes) checkText += ` ${fixes} population figure${fixes === 1 ? " was" : "s were"} corrected (see About these numbers).`;
  note.textContent = `Source: ${src.name || "State Controller's Office"} (${src.publisher || "By the Numbers"})${updated ? `, dataset updated ${updated}` : ""}. Figures are as each government reported them.${checkText}`;
}

function render() {
  const sel = selected();
  const set = peers(sel);
  renderChips();
  renderText(sel, set);
  renderProfile(sel, set);
  renderMap(sel, set);
  renderRank(sel, set);
  renderLines(sel);
  renderTrend();
  renderSource();
  writeState();
}

function writeState() {
  writeHash({ view: "local", kind: state.kind, fy: state.fy, e: state.e, s: state.s, cmp: state.cmp, adj: trendOpts.adjusted ? "1" : null });
}

async function load() {
  const years = index[state.kind].years;
  if (!years.includes(state.fy)) state.fy = years[0];
  const { kind, fy } = state;
  const result = await loadJSON(`${DATA}${kind}-${fy}.json`);
  if (state.kind !== kind || state.fy !== fy) return false;
  doc = result;
  rows = deriveRows(doc);
  // Preserve a known place through a gap. An unrecognized bookmark still
  // opens the default place, as it did before historical selections existed.
  if (state.e && !rows.some((r) => r.name === state.e)) {
    const requested = state.e;
    const history = await loadAllLocal(kind);
    if (state.kind !== kind || state.fy !== fy || state.e !== requested) return false;
    if (![...history.values()].some((year) => year.rows.some((r) => r.name === requested))) state.e = null;
  }
  if (!state.e) state.e = rows.some((r) => r.name === DEFAULT_ENTITY[kind]) ? DEFAULT_ENTITY[kind] : rows[0]?.name;
  if (state.s !== "total" && !doc.groups.includes(state.s)) state.s = doc.groups[0];
  if (!COMPARE[state.kind].some(([k]) => k === state.cmp)) state.cmp = COMPARE[state.kind][0][0];
  return true;
}

async function set_(patch) {
  hideTip();
  $("#local-find-status").textContent = "";
  if (patch.e || patch.s || patch.cmp || patch.kind || patch.fy) showAllRanks = false;
  const kindChanged = patch.kind && patch.kind !== state.kind;
  state = { ...state, ...patch };
  if (kindChanged) { state.e = null; state.s = "total"; state.cmp = COMPARE[state.kind][0][0]; }
  if ((kindChanged || patch.fy) && !(await load())) return;
  syncControls();
  render();
}

export async function showLocal() {
  const h = readHash();
  if (!mounted) {
    mounted = true;
    try {
      [index, , cpi] = await Promise.all([loadJSON(DATA + "index.json"), loadGeo(), loadJSON("data/cpi.json").catch(() => null)]);
    } catch (e) {
      $("#local-headline").textContent = "City and county data is not available yet.";
      $("#local-sub").textContent = "The monthly update job has not finished its first run. Check back after it completes.";
      document.querySelector(".local-grid").hidden = true;
      return;
    }
    document.querySelectorAll("#kind-seg button").forEach((b) => b.addEventListener("click", () => set_({ kind: b.dataset.kind })));
    const input = $("#entity-input");
    const pick = () => {
      const v = input.value.trim().toLowerCase();
      const r = rows.find((x) => x.name.toLowerCase() === v) || rows.find((x) => x.name.toLowerCase().startsWith(v) && v.length >= 3);
      const status = $("#local-find-status");
      status.textContent = r || !v ? "" : `No ${noun()} called “${input.value.trim()}” in ${dash(doc.fiscalYear)}. Pick a name from the list.`;
      if (r) set_({ e: r.name });
    };
    input.addEventListener("change", pick);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") pick(); });
    $("#local-year").addEventListener("change", (e) => set_({ fy: e.target.value }));
    $("#compare-set").addEventListener("change", (e) => set_({ cmp: e.target.value }));
    $("#local-csv").addEventListener("click", downloadYear);
    let t;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => { if (!$("#local-view").hidden && doc) render(); }, 150); });
    window.addEventListener("themechange", () => { if (!$("#local-view").hidden && doc) render(); });
  }
  if (!index) return;
  const kind = h.kind === "counties" ? "counties" : "cities";
  trendOpts.adjusted = h.adj === "1" && !!cpi;
  state = {
    kind, fy: h.fy || null, e: h.e || null,
    s: h.s || "total", cmp: h.cmp || COMPARE[kind][0][0],
  };
  if (!(await load())) return;
  const sel0 = selected();
  if (!h.cmp && kind === "cities" && sel0 && rows.filter((r) => r.county === sel0.county).length < 4) state.cmp = "near";
  syncControls();
  render();
}
