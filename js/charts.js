// Small reusable charts for the "over time" panels, and CSV downloads.
import { el, svgEl, money, perRes, showTip, moveTip, hideTip, cssVar } from "./util.js";

/**
 * Fiscal-year axis labels that fit the space per year: "2024–25", "24–25", or, when
 * there isn't room for all, the selected year, then marked years, then the rest from
 * the newest back, never two side by side. A mark whose label didn't fit stands alone.
 */
function yearTicks(labels, step, { current, markers = {} } = {}) {
  const short = (l) => `${l.slice(2, 4)}–${l.slice(5, 7)}`;
  if (step >= 60) return labels.map((l) => l.replace("-", "–") + (markers[l] || ""));
  if (step >= 38) return labels.map((l) => short(l) + (markers[l] || ""));
  const placed = new Set();
  const place = (i) => { if (i >= 0 && !placed.has(i - 1) && !placed.has(i + 1)) placed.add(i); };
  place(labels.indexOf(current));
  labels.forEach((l, i) => { if (markers[l]) place(i); });
  for (let i = labels.length - 1; i >= 0; i--) place(i);
  return labels.map((l, i) => (placed.has(i) ? short(l) : "") + (markers[l] || ""));
}

/**
 * Column chart of one value per fiscal year.
 * points: [{label, value, note, emphasis, muted, partial, onClick}]
 */
export function columnChart(host, points, { fmt = money } = {}) {
  host.replaceChildren();
  const width = Math.max(300, host.clientWidth || 600);
  const height = 220, top = 22, bottom = 40, left = 58, right = 8;
  const vals = points.map((p) => p.value).filter((v) => v != null);
  if (!vals.length) { host.append(el("p", { class: "empty", text: "No amounts for this selection." })); return; }
  const y = d3.scaleLinear().domain([Math.min(0, d3.min(vals)), Math.max(0, d3.max(vals))]).nice().range([height - bottom, top]);
  const x = d3.scaleBand().domain(points.map((p) => p.label)).range([left, width - right]).padding(0.28);
  const bw = Math.min(24, x.bandwidth());
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img" });
  host.append(svg);
  const s = d3.select(svg);
  const ticks = y.ticks(4);
  s.append("g").selectAll("line").data(ticks).join("line")
    .attr("x1", left).attr("x2", width - right).attr("y1", (d) => y(d)).attr("y2", (d) => y(d))
    .attr("stroke", (d) => (d === 0 ? cssVar("--base") : cssVar("--hair")));
  s.append("g").selectAll("text").data(ticks).join("text").attr("class", "tick-label")
    .attr("x", left - 8).attr("y", (d) => y(d)).attr("dy", "0.35em").attr("text-anchor", "end").text((d) => fmt(d));
  const g = s.append("g").selectAll("g").data(points).join("g")
    .attr("class", "bar-row").attr("tabindex", (p) => (p.onClick ? 0 : null))
    .attr("role", (p) => (p.onClick ? "button" : null))
    .attr("aria-label", (p) => `${p.label}: ${p.value == null ? "no data" : fmt(p.value)}${p.note ? `. ${p.note}` : ""}`);
  g.append("rect").attr("class", "hit").attr("x", (p) => x(p.label) - 4).attr("y", top - 16)
    .attr("width", x.bandwidth() + 8).attr("height", height - bottom - top + 34).attr("rx", 6);
  g.append("path")
    .attr("fill", (p) => (p.emphasis ? cssVar("--s1") : cssVar("--dim-bar")))
    .attr("opacity", (p) => (p.partial ? 0.55 : 1))
    .attr("d", (p) => {
      if (p.value == null || p.value === 0) return "";
      const cx = x(p.label) + (x.bandwidth() - bw) / 2, y0 = y(0), y1 = y(p.value), r = Math.min(4, Math.abs(y1 - y0));
      return p.value > 0
        ? `M${cx},${y0}V${y1 + r}Q${cx},${y1} ${cx + r},${y1}H${cx + bw - r}Q${cx + bw},${y1} ${cx + bw},${y1 + r}V${y0}Z`
        : `M${cx},${y0}V${y1 - r}Q${cx},${y1} ${cx + r},${y1}H${cx + bw - r}Q${cx + bw},${y1} ${cx + bw},${y1 - r}V${y0}Z`;
    });
  g.filter((p) => p.emphasis && p.value != null).append("text").attr("class", "row-value")
    .attr("x", (p) => x(p.label) + x.bandwidth() / 2).attr("y", (p) => (p.value >= 0 ? y(p.value) - 6 : y(p.value) + 14))
    .attr("text-anchor", "middle").text((p) => fmt(p.value));
  const names = yearTicks(points.map((p) => p.label), x.step(), {
    current: points.find((p) => p.emphasis)?.label, markers: Object.fromEntries(points.map((p) => [p.label, p.marker || ""])),
  });
  g.append("text").attr("class", "tick-label").attr("x", (p) => x(p.label) + x.bandwidth() / 2)
    .attr("y", height - bottom + 16).attr("text-anchor", "middle")
    .text((p, i) => names[i]);
  g.on("pointerenter focus", (e, p) => showTip(e, [
    { cls: "tt-value", text: p.value == null ? (p.missing || "No data") : fmt(p.value) },
    { cls: "tt-name", text: p.label.replace("-", "–") },
    p.note ? { cls: "tt-sub", text: p.note } : null,
    p.onClick ? { cls: "tt-sub", text: "Click to show this year" } : null,
  ])).on("pointermove", moveTip).on("pointerleave blur", hideTip);
  g.filter((p) => p.onClick).on("click", (e, p) => p.onClick())
    .on("keydown", (e, p) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); p.onClick(); } });
}

/**
 * Line chart with up to two series over fiscal years and a hover crosshair.
 * labels: ["2017-18", ...]; series: [{name, short, color, dashed, values: [number|null]}]
 * Each line is labeled at its last point as well as in the legend.
 */
export function lineChart(host, labels, series, { fmt = perRes, markers = {}, notes = {}, current, onPick } = {}) {
  host.replaceChildren();
  const width = Math.max(300, host.clientWidth || 600);
  const endLabels = width >= 520;
  const height = 240, top = 16, bottom = 40, left = 60, right = endLabels ? 120 : 16;
  const all = series.flatMap((s) => s.values).filter((v) => v != null);
  if (!all.length) { host.append(el("p", { class: "empty", text: "No amounts for this selection." })); return; }
  const legend = el("div", { class: "legend" }, series.map((s) =>
    el("span", { class: "key" }, el("span", { class: `sw line${s.dashed ? " dashed" : ""}`, style: `--c:${s.color}` }), s.name)));
  host.append(legend);
  const min = Math.min(0, d3.min(all)), max = Math.max(0, d3.max(all));
  const y = d3.scaleLinear().domain([min, min === max ? 1 : max]).nice().range([height - bottom, top]);
  const x = d3.scalePoint().domain(labels).range([left, width - right]).padding(0.3);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img" });
  host.append(svg);
  const s = d3.select(svg);
  const ticks = y.ticks(4);
  s.append("g").selectAll("line").data(ticks).join("line").attr("x1", left).attr("x2", width - right)
    .attr("y1", (d) => y(d)).attr("y2", (d) => y(d)).attr("stroke", (d) => (d === 0 ? cssVar("--base") : cssVar("--hair")));
  s.append("g").selectAll("text").data(ticks).join("text").attr("class", "tick-label").attr("x", left - 8)
    .attr("y", (d) => y(d)).attr("dy", "0.35em").attr("text-anchor", "end").text((d) => fmt(d));
  const names = yearTicks(labels, x.step(), { current, markers });
  s.append("g").selectAll("text").data(labels).join("text").attr("class", (d) => `tick-label${d === current ? " cur" : ""}`)
    .attr("x", (d) => x(d)).attr("y", height - bottom + 16).attr("text-anchor", "middle")
    .text((d, i) => names[i]);
  const line = d3.line().defined((d) => d != null).x((d, i) => x(labels[i])).y((d) => y(d));
  if (current && labels.includes(current)) {
    s.append("line").attr("x1", x(current)).attr("x2", x(current)).attr("y1", top).attr("y2", height - bottom)
      .attr("stroke", cssVar("--hair")).attr("stroke-width", 6).attr("stroke-linecap", "round");
  }
  for (const ser of series) {
    s.append("path").attr("d", line(ser.values)).attr("fill", "none").attr("stroke", ser.color)
      .attr("stroke-width", 2).attr("stroke-linejoin", "round").attr("stroke-linecap", "round")
      .attr("stroke-dasharray", ser.dashed ? "5 4" : null);
    s.append("g").selectAll("circle").data(ser.values.map((v, i) => [v, i]).filter(([v]) => v != null)).join("circle")
      .attr("cx", ([, i]) => x(labels[i])).attr("cy", ([v]) => y(v)).attr("r", 4)
      .attr("fill", ser.color).attr("stroke", cssVar("--surface")).attr("stroke-width", 2);
  }
  if (endLabels) {
    // direct labels at each line's last point, nudged apart when they'd overlap
    const ends = series.map((ser) => {
      const i = d3.maxIndex(ser.values.map((v, j) => (v == null ? -1 : j)));
      return { ser, i, y: ser.values[i] == null ? null : y(ser.values[i]) };
    }).filter((e) => e.y != null).sort((a, b) => a.y - b.y);
    for (let k = 1; k < ends.length; k++) if (ends[k].y - ends[k - 1].y < 15) ends[k].y = ends[k - 1].y + 15;
    s.append("g").selectAll("text").data(ends).join("text").attr("class", "end-label")
      .attr("x", (e) => x(labels[e.i]) + 9).attr("y", (e) => e.y).attr("dy", "0.35em")
      .text((e) => truncateText(e.ser.short || e.ser.name, 16));
  }
  const cross = s.append("line").attr("y1", top).attr("y2", height - bottom).attr("stroke", cssVar("--base")).attr("opacity", 0);
  const tipRows = (i) => [{ cls: "tt-name", text: labels[i].replace("-", "–") },
    ...series.map((ser) => ({ key: ser.color, text: `${ser.values[i] == null ? (ser.missing || "No report") : fmt(ser.values[i])}  ${ser.name}` })),
    notes[labels[i]] ? { cls: "tt-sub", text: notes[labels[i]] } : null,
    onPick && labels[i] !== current ? { cls: "tt-sub", text: "Click or press Enter to show this year" } : null];
  const at = (i) => cross.attr("x1", x(labels[i])).attr("x2", x(labels[i])).attr("opacity", 1);
  const nearest = (e) => { const [mx] = d3.pointer(e, svg); return d3.minIndex(labels, (l) => Math.abs(x(l) - mx)); };
  // Keyboard: the plot is one focusable control; arrow keys move between years.
  let ki = Math.max(0, labels.indexOf(current));
  const keyTip = () => {
    at(ki);
    const r = svg.getBoundingClientRect(), scale = r.width / width;
    showTip({ clientX: r.left + x(labels[ki]) * scale, clientY: r.top + top * scale + 20 }, tipRows(ki));
  };
  const plot = s.append("rect").attr("class", "plot-hit").attr("x", left).attr("y", top)
    .attr("width", width - left - right).attr("height", height - top - bottom)
    .attr("fill", "transparent").attr("tabindex", 0).attr("role", "group")
    .attr("aria-label", `${series.map((x) => x.name).join(" and ")}, ${labels.length} years. Use the arrow keys to read each year.`)
    .on("pointermove", (e) => { const i = nearest(e); at(i); showTip(e, tipRows(i)); })
    .on("pointerleave", () => { cross.attr("opacity", 0); hideTip(); })
    .on("focus", keyTip)
    .on("blur", () => { cross.attr("opacity", 0); hideTip(); })
    .on("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        ki = Math.min(labels.length - 1, Math.max(0, ki + (e.key === "ArrowRight" ? 1 : -1)));
        keyTip();
      } else if ((e.key === "Enter" || e.key === " ") && onPick && labels[ki] !== current) {
        e.preventDefault(); hideTip(); onPick(labels[ki]);
      }
    })
    .style("cursor", onPick ? "pointer" : null)
    .on("click", (e) => {
      if (!onPick) return;
      const i = nearest(e);
      if (labels[i] !== current) { hideTip(); onPick(labels[i]); }
    });
}

/** Converts amounts to dollars of the latest fiscal year with a published California CPI. */
export function deflator(cpi) {
  const vals = cpi?.california;
  if (!vals || !Object.keys(vals).length) return null;
  const base = Object.keys(vals).sort().at(-1);
  return { base, factor: (fy) => (vals[fy] ? vals[base] / vals[fy] : null) };
}

/** A plain data table that mirrors a chart. columns: [{label, num}], rows: arrays of cell text. */
export function chartTable(host, caption, columns, rows, { current } = {}) {
  host.replaceChildren(el("div", { class: "table-wrap" }, el("table", { class: "data" },
    el("caption", { class: "sr-only" }, caption),
    el("thead", {}, el("tr", {}, columns.map((c) => el("th", { class: c.num ? "num" : null, scope: "col", text: c.label })))),
    el("tbody", {}, rows.map((r) => el("tr", { class: r.key === current ? "self" : null },
      r.cells.map((v, i) => el(i === 0 ? "th" : "td", { class: columns[i].num ? "num" : null, scope: i === 0 ? "row" : null, text: v }))))))));
}

/**
 * Controls for an over-time panel: "As spent / Adjusted for inflation" and a table toggle.
 * Returns the element; calls onChange({adjusted, table}) when either changes.
 */
export function trendTools({ adjusted, table, canAdjust = true }, onChange) {
  const state = { adjusted, table };
  const seg = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Dollars" });
  const opt = (label, value) => el("button", {
    type: "button", role: "radio", "aria-checked": String(state.adjusted === value), disabled: !canAdjust && value,
    onclick: () => { if (state.adjusted === value) return; state.adjusted = value; onChange({ ...state }); },
  }, label);
  seg.append(opt("As spent", false), opt("Adjusted for inflation", true));
  const tbl = el("button", {
    type: "button", class: "ghost small", "aria-pressed": String(state.table),
    onclick: () => { state.table = !state.table; onChange({ ...state }); },
  }, state.table ? "Hide table" : "Show as table");
  return el("div", { class: "panel-tools" }, seg, tbl);
}

const truncateText = (t, n) => (t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t);

/** Download rows as a CSV file. rows: array of arrays; first row is the header. */
export function downloadCSV(filename, rows) {
  const esc = (v) => {
    if (v == null) return "";
    const t = typeof v === "number" ? (Number.isInteger(v) ? String(v) : v.toFixed(2)) : String(v);
    return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
  };
  const blob = new Blob([rows.map((r) => r.map(esc).join(",")).join("\r\n") + "\r\n"], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = el("a", { href: url, download: filename });
  document.body.append(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 1000);
}

/**
 * Horizontal bars split into colored segments, one row per item.
 * rows: [{key, label, total, parts: {typeKey: value}, tip: [...], self}]
 * types: [{key, label, color}] in drawing order. Negative parts stack left of zero,
 * positive parts stack right, and the row label gives the net amount.
 */
export function stackedBars(host, rows, types, { fmt = money, onPick, labelW = 210, rowH = 30 } = {}) {
  host.replaceChildren();
  if (!rows.length) { host.append(el("p", { class: "empty", text: "Nothing to show for this selection." })); return; }
  const width = Math.max(280, host.clientWidth || 600);
  const stacked = width < 520;
  const lw = stacked ? 0 : labelW;
  const rh = stacked ? rowH + 14 : rowH;
  const valW = 74, top = 4, bh = 14;
  const height = top + rows.length * rh + 24;
  const extent = (r, negative) => types.reduce((sum, t) => {
    const value = r.parts[t.key] || 0;
    return sum + (negative ? Math.min(0, value) : Math.max(0, value));
  }, 0);
  const min = d3.min(rows, (r) => extent(r, true));
  const max = d3.max(rows, (r) => extent(r, false));
  const x = d3.scaleLinear().domain([min, min === max ? 1 : max]).nice().range([lw + (stacked ? 2 : 0), width - valW]);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img" });
  host.append(svg);
  const s = d3.select(svg);
  const ticks = x.ticks(Math.max(2, Math.min(stacked ? 3 : 5, Math.floor((x.range()[1] - x.range()[0]) / 80))));
  s.append("g").selectAll("line").data(ticks).join("line").attr("x1", (d) => x(d)).attr("x2", (d) => x(d))
    .attr("y1", top).attr("y2", height - 20).attr("stroke", cssVar("--hair"));
  s.append("g").selectAll("text").data(ticks).join("text").attr("class", "tick-label")
    .attr("x", (d) => x(d)).attr("y", height - 5).attr("text-anchor", "middle").text((d) => fmt(d));
  const barY = stacked ? rh - bh - 6 : (rh - bh) / 2;
  const row = s.append("g").selectAll("g").data(rows).join("g")
    .attr("class", (r) => `bar-row${r.self ? " active" : ""}`)
    .attr("transform", (r, i) => `translate(0,${top + i * rh})`)
    .attr("tabindex", onPick ? 0 : null).attr("role", onPick ? "button" : null)
    .attr("aria-label", (r) => `${r.label}: ${fmt(r.total)}`);
  row.append("rect").attr("class", "hit").attr("x", 0).attr("y", 0).attr("width", width).attr("height", rh).attr("rx", 6);
  row.append("text").attr("class", (r) => `row-label${r.self ? " sel" : ""}`)
    .attr("x", stacked ? 2 : lw - 10).attr("y", stacked ? 14 : rh / 2).attr("dy", stacked ? 0 : "0.35em")
    .attr("text-anchor", stacked ? "start" : "end")
    .text((r) => (stacked ? r.label : (r.label.length > Math.floor(labelW / 7.2) ? r.label.slice(0, Math.floor(labelW / 7.2) - 1).trimEnd() + "…" : r.label)));
  row.each(function (r) {
    const g = d3.select(this);
    let negative = 0, positive = 0;
    for (const t of types) {
      const value = r.parts[t.key] || 0;
      if (!value) continue;
      const start = value < 0 ? negative : positive;
      const end = start + value;
      if (value < 0) negative = end;
      else positive = end;
      g.append("rect").attr("class", "bar-segment").attr("fill", t.color)
        .attr("x", x(Math.min(start, end))).attr("width", Math.abs(x(end) - x(start)))
        .attr("y", barY).attr("height", bh);
    }
    g.append("text").attr("class", "row-value").attr("x", x(positive) + 6).attr("y", barY + bh / 2).attr("dy", "0.35em").text(fmt(r.total));
  });
  row.on("pointerenter focus", (e, r) => showTip(e, r.tip)).on("pointermove", moveTip).on("pointerleave blur", hideTip);
  if (onPick) {
    row.on("click", (e, r) => onPick(r))
      .on("keydown", (e, r) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(r); } });
  }
}
