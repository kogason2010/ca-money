const get = id => document.getElementById(id);
const num = new Intl.NumberFormat("en-US");
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const pct = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const node = (tag, text) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  return e;
};
let data, selection;
function options(id, values) {
  for (const value of [...new Set(values)].sort()) get(id).add(new Option(value, value));
}
function render() {
  const year = get("year").value, dept = get("dept").value, metric = get("metric").value;
  const rows = data.cells.filter(([, , y, d]) => (!year || y === year) && (!dept || d === dept));
  const cells = new Map(), totals = new Map();
  let all = 0, classified = 0, max = 0;
  for (const [vendor, family, y, d, record] of rows) {
    const key = [vendor, family].join("|");
    const cell = cells.get(key) || { lines: 0, cents: 0, unpriced: 0, examples: [] };
    for (const field of ["lines", "cents", "unpriced"]) cell[field] += record[field];
    if (record.example) cell.examples.push([y, d, ...record.example]);
    cells.set(key, cell);
    totals.set(family, (totals.get(family) || 0) + record.lines);
    all += record.lines;
    if (!["Multiple families", "Unclassified"].includes(family)) classified += record.lines;
  }
  get("coverage").textContent = num.format(all) + " matched supplier lines. " + num.format(classified) + " identify one instrument family" + (all ? " (" + pct.format(classified / all) + ")." : ".");
  get("legend").textContent = metric === "share" ? "Percent of each row’s lines supplied by each of the six vendors. Darker cells indicate a larger share. Select a cell to inspect the evidence." : "Darker cells indicate a larger " + (metric === "lines" ? "line count" : "absolute dollar value") + " in this selection. Select a cell for purchase-order examples.";
  const table = get("matrix");
  table.replaceChildren();
  const head = table.createTHead().insertRow();
  for (const label of ["Instrument family", ...data.vendors]) {
    const th = node("th", label); th.scope = "col"; head.append(th);
  }
  const body = table.createTBody();
  for (const cell of cells.values()) max = Math.max(max, metric === "amount" ? Math.abs(cell.cents) : cell.lines);
  for (const family of data.families) {
    const tr = body.insertRow(), th = node("th", family); th.scope = "row"; tr.append(th);
    for (const vendor of data.vendors) {
      const td = tr.insertCell(), key = [vendor, family].join("|"), c = cells.get(key);
      if (!c) { td.textContent = "—"; td.title = "No matching order lines"; continue; }
      const share = c.lines / totals.get(family);
      const priced = c.lines > c.unpriced;
      const value = metric === "share" ? pct.format(share) : metric === "lines" ? num.format(c.lines) : priced ? usd.format(c.cents / 100) : "Unpriced";
      const strength = metric === "share" ? share : (metric === "lines" ? c.lines : Math.abs(c.cents)) / (max || 1);
      const button = node("button", value);
      button.style.backgroundColor = "hsl(175 42% " + (96 - 57 * strength) + "%)";
      button.setAttribute("aria-label", vendor + ", " + family + ", " + value);
      button.setAttribute("aria-pressed", String(key === selection));
      button.onclick = () => {
        selection = key;
        for (const b of table.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === button));
        showDetails(vendor, family, c);
      };
      td.append(button);
    }
  }
  if (cells.has(selection)) showDetails(...selection.split("|"), cells.get(selection));
  else { selection = null; get("detail").replaceChildren(); }
}
function showDetails(vendor, family, c) {
  const host = get("detail"), ul = node("ul");
  host.replaceChildren(node("h2", vendor + " · " + family),
    node("p", num.format(c.lines) + " reported lines. " + (c.lines > c.unpriced ? usd.format(c.cents / 100) + " across priced lines." : "No priced lines.") + " Missing prices: " + c.unpriced + "."));
  host.append(node("h3", "Example order descriptions"), ul);
  for (const [year, department, po, description] of c.examples.slice(0, 8))
    ul.append(node("li", [year, department, "PO " + (po || "unavailable"), description].join(" · ")));
}
try {
  const response = await fetch("data/lab/instrument-orders.json");
  if (!response.ok) throw Error(response.status);
  data = await response.json();
  options("year", data.cells.map(c => c[2]));
  options("dept", data.cells.map(c => c[3]));
  for (const id of ["year", "dept", "metric"]) get(id).onchange = render;
  render();
} catch {
  get("coverage").textContent = "The historical purchase-order data could not be loaded.";
}

async function loadPayments() {
  const index = await readJSON("data/lab/index.json");
  const year = get("pay-year"), type = get("pay-type");
  for (const y of index.years) year.add(new Option(y.fiscalYear + (y.complete ? "" : " (through " + y.through + ")"), y.fiscalYear));
  for (const [key, label] of index.purchaseTypes) type.add(new Option(label, key));
  year.value = index.default;
  let generation = 0;
  async function draw() {
    const request = ++generation;
    get("pay-table").replaceChildren();
    get("pay-status").textContent = "Loading department payments…";
    const entry = index.years.find(y => y.fiscalYear === year.value);
    try {
      const d = await readJSON("data/lab/" + entry.file);
      if (request !== generation) return;
      const groups = new Map(), total = data.vendors.map(() => 0);
      for (const [di, ci, ti, cents] of d.flows) {
        const vi = data.vendors.indexOf(d.companies[ci][0]);
        if (vi < 0 || (type.value && type.value !== index.purchaseTypes[ti][0])) continue;
        if (!groups.has(di)) groups.set(di, data.vendors.map(() => null));
        const values = groups.get(di);
        values[vi] = (values[vi] || 0) + cents;
        total[vi] += cents;
      }
      const sum = a => a.reduce((x, y) => x + (y || 0), 0);
      const peak = Math.max(1, ...[...groups.values()].flat().map(Math.abs));
      const table = get("pay-table");
      const header = table.createTHead().insertRow();
      for (const label of ["Paying department", ...data.vendors]) header.append(node("th", label));
      const body = table.createTBody();
      for (const [di, amounts] of [...groups].sort((a, b) => sum(b[1]) - sum(a[1]))) {
        const tr = body.insertRow();
        tr.append(node("th", d.departments[di][1] + " (" + d.departments[di][0] + ")"));
        for (const cents of amounts) {
          const td = tr.insertCell();
          td.textContent = cents === null ? "—" : usd.format(cents / 100);
          if (cents !== null) {
            td.style.backgroundColor = "hsl(" + (cents < 0 ? 26 : 175) + " 42% " + (96 - 50 * Math.abs(cents) / peak) + "%)";
            td.style.color = "#13282b";
          }
        }
      }
      const footer = table.createTFoot().insertRow();
      footer.append(node("th", "Total across departments"));
      for (const cents of total) footer.insertCell().textContent = usd.format(cents / 100);
      get("pay-status").textContent = usd.format(sum(total) / 100) + " in net payments across " + groups.size + " reporting departments. Darker cells show larger amounts. Orange indicates net credits. A dash means no matching payment group.";
    } catch {
      if (request === generation) get("pay-status").textContent = "The selected fiscal year could not be loaded.";
    }
  }
  year.onchange = type.onchange = draw;
  await draw();
}
const cache = new Map();
function readJSON(path) {
  if (!cache.has(path)) cache.set(path, fetch(path).then(r => {
    if (!r.ok) throw Error(r.status);
    return r.json();
  }).catch(err => { cache.delete(path); throw err; }));
  return cache.get(path);
}
if (data) loadPayments().catch(() => { get("pay-status").textContent = "The payment index could not be loaded."; });
