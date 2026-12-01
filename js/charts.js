// Small reusable charts for the "over time" panels, and CSV downloads.
import { el, svgEl, money, perRes, showTip, moveTip, hideTip, cssVar } from "./util.js";

/** Fiscal-year axis label that fits the space per year: "2024–25", "24–25", or every other "24–25". */
function yearTick(label, i, n, step, keep) {
  if (step >= 60) return label.replace("-", "–");
  const short = `${label.slice(2, 4)}–${label.slice(5, 7)}`;
  if (step >= 34 || keep || (n - 1 - i) % 2 === 0) return short;
  return "";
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
  g.append("text").attr("class", "tick-label").attr("x", (p) => x(p.label) + x.bandwidth() / 2)
    .attr("y", height - bottom + 16).attr("text-anchor", "middle")
    .text((p, i) => { const t = yearTick(p.label, i, points.length, x.step(), p.emphasis); return t ? t + (p.marker || "") : ""; });
  g.on("pointerenter focus", (e, p) => showTip(e, [
    { cls: "tt-value", text: p.value == null ? "No data" : fmt(p.value) },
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
  const y = d3.scaleLinear().domain([0, d3.max(all)]).nice().range([height - bottom, top]);
  const x = d3.scalePoint().domain(labels).range([left, width - right]).padding(0.3);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img" });
  host.append(svg);
  const s = d3.select(svg);
  const ticks = y.ticks(4);
  s.append("g").selectAll("line").data(ticks).join("line").attr("x1", left).attr("x2", width - right)
    .attr("y1", (d) => y(d)).attr("y2", (d) => y(d)).attr("stroke", (d) => (d === 0 ? cssVar("--base") : cssVar("--hair")));
  s.append("g").selectAll("text").data(ticks).join("text").attr("class", "tick-label").attr("x", left - 8)
    .attr("y", (d) => y(d)).attr("dy", "0.35em").attr("text-anchor", "end").text((d) => fmt(d));
  s.append("g").selectAll("text").data(labels).join("text").attr("class", (d) => `tick-label${d === current ? " cur" : ""}`)
    .attr("x", (d) => x(d)).attr("y", height - bottom + 16).attr("text-anchor", "middle")
    .text((d, i) => { const t = yearTick(d, i, labels.length, x.step(), d === current || markers[d]); return t ? t + (markers[d] || "") : ""; });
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
  s.append("rect").attr("x", left).attr("y", top).attr("width", width - left - right).attr("height", height - top - bottom)
    .attr("fill", "transparent")
    .on("pointermove", (e) => {
      const [mx] = d3.pointer(e, svg);
      const i = d3.minIndex(labels, (l) => Math.abs(x(l) - mx));
      cross.attr("x1", x(labels[i])).attr("x2", x(labels[i])).attr("opacity", 1);
      showTip(e, [{ cls: "tt-name", text: labels[i].replace("-", "–") },
        ...series.map((ser) => ({ key: ser.color, text: `${ser.values[i] == null ? "No report" : fmt(ser.values[i])}  ${ser.name}` })),
        notes[labels[i]] ? { cls: "tt-sub", text: notes[labels[i]] } : null,
        onPick && labels[i] !== current ? { cls: "tt-sub", text: "Click to show this year" } : null]);
    })
    .on("pointerleave", () => { cross.attr("opacity", 0); hideTip(); })
    .style("cursor", onPick ? "pointer" : null)
    .on("click", (e) => {
      if (!onPick) return;
      const [mx] = d3.pointer(e, svg);
      const i = d3.minIndex(labels, (l) => Math.abs(x(l) - mx));
      if (labels[i] !== current) { hideTip(); onPick(labels[i]); }
    });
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
