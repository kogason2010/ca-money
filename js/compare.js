// Two instrument makers' product lines side by side, with the models California records name.
import { $, el, loadJSON, readHash, writeHash } from "./util.js";
import { downloadCSV } from "./charts.js";

const data = {};
const state = { a: "Shimadzu", b: "Agilent Technologies", show: "all" };
const joined = (name) => data.names.names[name] || name;
const list = (value) => (typeof value === "string" ? [value] : Object.values(value).flat());
const makers = () => Object.keys(data.products.companies);

/** Models named in California for one company and technique: campus listings, then systems bought by local agencies. */
function inCalifornia(company, families) {
  const campus = data.market.facilities.flatMap((site) => site.models
    .filter(([vendor, family]) => families.includes(family) && list(vendor).some((v) => joined(v) === company))
    .map(([vendor, , model, url]) => ({
      model, url: url || site.url, place: `${site.campus}, ${site.lab}`,
      // In "LC by one maker, MS by another", say which part this company supplied.
      part: typeof vendor === "string" || new Set(list(vendor)).size === 1 ? ""
        : Object.entries(vendor).filter(([, v]) => [v].flat().some((x) => joined(x) === company)).map(([k]) => k).join(" and "),
    })));
  const local = data.local.records
    .filter((r) => joined(r.vendor) === company && families.includes(r.family) && r.kind.startsWith("System"))
    .map((r) => ({ model: r.title, url: r.source, place: `${data.local.buyers[r.buyer]}, ${r.date.slice(0, 4)}`, part: "" }));
  return [...campus, ...local];
}

/** Everything known about one company's line in one technique. */
function line(company, [key, , families]) {
  const maker = data.products.companies[company];
  const reviewed = Boolean(maker.sources.length) && (!maker.checked || maker.checked.includes(key));
  return { sold: maker.lines[key] || null, reviewed, ca: inCalifornia(company, families) };
}
const has = (l) => Boolean(l.sold || l.ca.length);

function cell(company, l) {
  const td = el("td");
  if (l.sold?.length) td.append(el("ul", {}, l.sold.map(([model]) => el("li", { text: model }))));
  else td.append(el("p", { class: "none", text: l.sold ? "Offered. No model named in the pages checked."
    : l.reviewed ? "None in the pages checked" : "Current models not checked" }));
  if (l.ca.length) {
    td.append(el("details", {}, el("summary", { text: `In California: ${l.ca.length}` }),
      el("ul", {}, l.ca.map((r) => el("li", {}, el("a", { href: r.url, text: r.model }),
        el("small", { text: r.place + (r.part ? `. ${company} supplied the ${r.part}.` : "") }))))));
  }
  return td;
}

function draw() {
  $("#a").value = state.a;
  $("#b").value = state.b;
  for (const [id, other] of [["#a", state.b], ["#b", state.a]]) for (const o of $(id).options) o.disabled = o.value === other;
  for (const b of $("#show").children) b.setAttribute("aria-pressed", String(b.dataset.show === state.show));
  document.title = `${state.a} and ${state.b} product lines · CA Money`;
  writeHash({ ...state, show: state.show === "all" ? "" : state.show });
  $("#to-profile").href = "company.html#" + new URLSearchParams({ c: state.a, vs: state.b });
  const rows = data.products.techniques.map((t) => ({ t, a: line(state.a, t), b: line(state.b, t) })).filter((r) => has(r.a) || has(r.b));
  // Compare what the makers sell now. Older instruments in labs don't show a current line.
  const both = rows.filter((r) => r.a.sold && r.b.sold);
  const differ = rows.filter((r) => (r.a.sold && !r.b.sold && r.b.reviewed) || (r.b.sold && !r.a.sold && r.a.reviewed));
  const only = (side) => differ.filter((r) => r[side].sold).map((r) => r.t[1]);
  const unchecked = [["a", state.a], ["b", state.b]].filter(([side]) => rows.some((r) => !r[side].reviewed)).map(([, name]) => name);
  $("#overlap").textContent = [both.length ? `${state.a} and ${state.b} both sell ${both.length} of the product lines below.` : "",
    only("a").length ? `Only ${state.a} names these: ${only("a").join(", ")}.` : "",
    only("b").length ? `Only ${state.b} names these: ${only("b").join(", ")}.` : "",
    unchecked.length ? `Some current lines weren't checked for ${unchecked.join(" or ")}, so those can't be compared.` : ""].filter(Boolean).join(" ");
  const shown = rows.filter((r) => state.show === "all" || (state.show === "both" ? both : differ).includes(r));
  const table = $("#lines");
  [...table.tHead.rows[0].cells].forEach((th, i) => { th.textContent = [state.a, state.b][i]; });
  table.querySelectorAll("tbody").forEach((b) => b.remove());
  table.append(...shown.map((r) => el("tbody", { "data-line": r.t[0] },
    el("tr", {}, el("th", { colspan: 2, scope: "rowgroup", text: r.t[1] })),
    el("tr", {}, cell(state.a, r.a), cell(state.b, r.b)))));
  if (!shown.length) table.append(el("tbody", {}, el("tr", {}, el("td", { colspan: 2, text: "No product lines match this choice." }))));
  $("#sources").replaceChildren(...[state.a, state.b].map((c) => {
    const maker = data.products.companies[c];
    return el("div", {}, el("h3", { text: c }), el("p", { text: maker.scope }),
      el("ul", {}, maker.sources.map((s) => el("li", {}, el("a", { href: s.url, text: s.label })))));
  }));
}

function exportCSV() {
  const rows = [["Technique", "Company", "Type", "Model", "Place", "Source"]];
  for (const t of data.products.techniques) for (const c of [state.a, state.b]) {
    const l = line(c, t), sources = data.products.companies[c].sources;
    for (const [model, source] of l.sold || []) rows.push([t[1], c, "Sold by maker", model, "", sources[source - 1].url]);
    if (l.sold && !l.sold.length) rows.push([t[1], c, "Offered, no model named", "", "", ""]);
    for (const r of l.ca) rows.push([t[1], c, "In California", r.model, r.place, r.url]);
  }
  downloadCSV(`product-lines-${state.a}-${state.b}.csv`.toLowerCase().replace(/[^a-z0-9.]+/g, "-"), rows);
}

function readState() {
  const h = readHash(), known = makers();
  if (known.includes(h.a) && known.includes(h.b) && h.a !== h.b) { state.a = h.a; state.b = h.b; }
  state.show = ["both", "differ"].includes(h.show) ? h.show : "all";
}

try {
  const [products, names, market, local] = await Promise.all(
    ["product-lines", "company-names", "market-research", "local-procurement"].map((f) => loadJSON(`data/lab/${f}.json`)));
  Object.assign(data, { products, names, market, local });
  for (const id of ["a", "b"]) {
    $("#" + id).append(...makers().map((m) => el("option", { value: m, text: m })));
    $("#" + id).onchange = (e) => { state[id] = e.target.value; draw(); };
  }
  $("#swap").onclick = () => { [state.a, state.b] = [state.b, state.a]; draw(); };
  $("#csv").onclick = exportCSV;
  $("#show").onclick = (e) => { if (e.target.dataset.show) { state.show = e.target.dataset.show; draw(); } };
  $("#pick").onsubmit = (e) => e.preventDefault();
  window.addEventListener("hashchange", () => { readState(); draw(); });
  readState();
  draw();
  $("#result").hidden = false;
  $("#status").hidden = true;
} catch (e) {
  console.warn(e);
  $("#status").textContent = "Product lines could not be loaded. Reload to try again.";
}
