const get = id => document.getElementById(id);
const unique = values => [...new Set(values)].sort();
const sumSystems = rows => rows.reduce((total, row) => total + row.systems, 0);
const normalize = text => text.toLowerCase().replace(/[^a-z0-9]/g, "");
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const money = cents => cents == null ? "Price unstated" : dollars.format(cents / 100);
const date = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
const numberOf = (n, singular, plural = singular + "s") => n + " " + (n === 1 ? singular : plural);

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function link(text, url) {
  const a = el("a", text);
  a.href = url;
  return a;
}
function basis(row) {
  if (row.amountCents === null) return "No stated price";
  if (row.ceiling) return "Maximum";
  return { Approval: "Approved amount", Award: "Contract value", Order: "Order total", Agreement: "Schedule subtotal" }[row.stage];
}

function showRecord(row, agency, open) {
  const details = el("details", undefined, "entry");
  details.open = open;
  const summary = el("summary");
  function column(cls, label, text) {
    const col = el("span", undefined, cls);
    col.append(el("strong", label), el("small", text));
    summary.append(col);
  }
  column("date", date.format(new Date(row.date)), row.stage);
  column("supplier", row.vendor, row.buyer);
  column("description", row.title, [row.family, row.kind, numberOf(row.systems, "new system")].join(" · "));
  column("amount", money(row.amountCents), row.amountCents === null ? row.ref : basis(row));
  const body = el("div", undefined, "breakdown");
  body.append(el("p", agency + " · " + row.ref), el("p", row.note));
  if (row.lines) {
    const list = el("dl");
    function item(label, cents, cls) {
      const line = el("div", undefined, cls);
      line.append(el("dt", label), el("dd", money(cents)));
      list.append(line);
    }
    for (const [label, cents] of row.lines) item(label, cents);
    item(basis(row), row.amountCents, "sum");
    if (row.capCents) item("Separate agreement ceiling", row.capCents);
    body.append(list);
  }
  body.append(link("Source · " + row.ref, row.source));
  if (row.context) body.append(link(row.capCents ? "Pricing schedule" : "Staff report", row.context));
  details.append(summary, body);
  return details;
}

function compare(rows, buyers, measure, pick) {
  const table = get("matrix"), axis = get("axis").value;
  const records = measure === "records";
  const title = axis === "buyer" ? "Agency" : "Technique";
  const metric = records ? "records" : "new systems";
  table.replaceChildren();
  table.setAttribute("aria-label", title + " by supplier, " + metric);
  if (!rows.length) {
    get("legend").textContent = "No records match. Reset the filters or try another keyword.";
    return;
  }
  const vendors = unique(rows.map(r => r.vendor));
  const head = table.createTHead().insertRow();
  for (const name of [title, ...vendors]) {
    const th = el("th", name);
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  const cells = [];
  for (const group of unique(rows.map(r => r[axis]))) {
    const tr = body.insertRow(), th = el("th", group);
    th.scope = "row";
    if (axis === "buyer") th.title = buyers[group];
    tr.append(th);
    for (const vendor of vendors) {
      const cell = tr.insertCell();
      const matches = rows.filter(r => r[axis] === group && r.vendor === vendor);
      if (!matches.length) { cell.textContent = "—"; continue; }
      const n = records ? matches.length : sumSystems(matches);
      const button = el("button", n, n ? "" : "zero");
      button.type = "button";
      button.setAttribute("aria-label", [group, vendor, numberOf(n, records ? "record" : "new system")].join(", "));
      button.onclick = () => pick(axis, group, vendor);
      cell.append(button);
      cells.push({button, n});
    }
  }
  const max = Math.max(1, ...cells.map(c => c.n));
  for (const {button, n} of cells) {
    button.style.setProperty("--wash", "hsl(207 78% " + (96 - 30 * n / max) + "%)");
  }
  get("legend").textContent = (records
    ? "One record per supplier and action or order. One record can cover several systems."
    : "A zero marks a service or accessory record with no new systems.") +
    " A dash means no matching record. Darker cells show higher counts in this selection. Select a number to see its sources.";
}

function download(rows, buyers) {
  const decimal = n => n == null ? "" : (n / 100).toFixed(2);
  const output = [["Date", "Agency", "Reference", "Stage", "Supplier", "Technique", "Scope", "New systems",
    "Description", "Document amount USD", "Amount basis", "Separate agreement ceiling USD", "Breakdown USD",
    "Notes", "Source", "Supporting document"]];
  for (const r of rows) {
    output.push([r.date, buyers[r.buyer], r.ref, r.stage, r.vendor, r.family, r.kind, r.systems, r.title,
      decimal(r.amountCents), basis(r), decimal(r.capCents),
      (r.lines || []).map(([name, cents]) => name + " " + decimal(cents)).join(" | "), r.note, r.source, r.context || ""]);
  }
  const quote = value => '"' + String(value).replaceAll('"', '""') + '"';
  const csv = output.map(row => row.map(quote).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], {type: "text/csv;charset=utf-8"}));
  const a = link("Download", url);
  a.download = "california-local-instruments.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function setup({buyers, records}) {
  const fields = ["buyer", "family", "vendor", "kind", "year"];
  const rows = records.map(r => ({
    ...r, year: r.date.slice(0, 4),
    search: [r.ref, r.vendor, r.family, r.buyer, buyers[r.buyer], r.stage, r.title, r.note,
      ...(r.lines || []).map(([label]) => label)].map(normalize)
  })).sort((a,b) => b.date.localeCompare(a.date));
  for (const field of fields) {
    const values = unique(rows.map(row => row[field]));
    if (field === "year") values.reverse();
    for (const value of values) get(field).add(new Option(value, value));
    get(field).onchange = draw;
  }
  let measure = "systems";
  function draw() {
    const terms = get("query").value.split(/\s+/).map(normalize).filter(Boolean);
    const subset = rows.filter(r => fields.every(key => !get(key).value || get(key).value === r[key])
      && terms.every(term => r.search.some(field => field.includes(term))));
    get("counts").textContent = [
      numberOf(sumSystems(subset), "new system"), numberOf(subset.length, "supplier record"),
      numberOf(unique(subset.map(r => r.buyer)).length, "agency", "agencies")
    ].join(" · ");
    compare(subset, buyers, measure, (axis, group, vendor) => {
      get(axis).value = group;
      get("vendor").value = vendor;
      showEvidence();
    });
    get("entries").replaceChildren(...subset.map(r => showRecord(r, buyers[r.buyer], subset.length === 1)));
    if (!subset.length) get("entries").append(el("p", "No matching records."));
    get("download").disabled = !subset.length;
    get("download").onclick = () => download(subset, buyers);
  }
  function showEvidence() {
    draw();
    get("sources").focus({preventScroll: true});
    get("evidence").scrollIntoView({block: "start"});
  }
  get("filters").onsubmit = event => event.preventDefault();
  get("filters").onreset = event => {
    event.preventDefault();
    for (const field of [...fields, "query"]) get(field).value = "";
    draw();
  };
  get("query").oninput = draw;
  get("axis").onchange = draw;
  for (const id of ["systems", "records"]) {
    get(id).onclick = () => {
      measure = id;
      get("systems").setAttribute("aria-pressed", String(id === "systems"));
      get("records").setAttribute("aria-pressed", String(id === "records"));
      draw();
    };
  }
  get("example").onclick = () => {
    for (const field of fields) get(field).value = "";
    get("query").value = "LCMS-8060";
    showEvidence();
  };
  draw();
  get("status").hidden = true;
  get("explorer").hidden = false;
}
try {
  const response = await fetch("data/lab/local-procurement.json");
  if (!response.ok) throw Error(response.status);
  setup(await response.json());
} catch {
  get("status").textContent = "Local records could not be loaded. Reload to try again.";
}
