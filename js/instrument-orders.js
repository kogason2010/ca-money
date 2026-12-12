const get = id => document.getElementById(id);
const num = new Intl.NumberFormat("en-US");
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const pct = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const node = (tag, text) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  return e;
};
// Open FI$Cal is independent of the historical DGS download.
const paymentVendors = ["Shimadzu", "Agilent Technologies", "Thermo Fisher Scientific", "Waters", "PerkinElmer", "Bruker"];
const isSingle = family => family !== "Multiple families" && family !== "Unclassified";
let data, selection;
function options(id, values) {
  for (const value of [...new Set(values)].sort()) get(id).add(new Option(value, value));
}
function render() {
  const year = get("year").value, dept = get("dept").value, metric = get("metric").value;
  const rows = data.cells.filter(([, , y, d]) => (!year || y === year) && (!dept || d === dept));
  const cells = new Map(), totals = new Map();
  let all = 0, classified = 0, max = 0, net = 0, singleNet = 0, missing = 0;
  for (const [vendor, family, y, d, record] of rows) {
    const key = [vendor, family].join("|");
    const cell = cells.get(key) || { lines: 0, cents: 0, unpriced: 0, examples: [] };
    for (const field of ["lines", "cents", "unpriced"]) cell[field] += record[field];
    if (record.example) cell.examples.push([y, d, ...record.example]);
    cells.set(key, cell);
    totals.set(family, (totals.get(family) || 0) + record.lines);
    all += record.lines;
    net += record.cents;
    missing += record.unpriced;
    if (isSingle(family)) {
      classified += record.lines;
      singleNet += record.cents;
    }
  }
  const table = get("matrix");
  table.replaceChildren();
  if (!all) {
    get("coverage").textContent = "No supplier lines match these filters.";
    get("legend").textContent = "";
    get("detail").replaceChildren();
    selection = null;
    return;
  }
  const counts = num.format(classified) + " of " + num.format(all) + " matched supplier lines (" +
    pct.format(classified / all) + ") with one family · " + (totals.get("Multiple families") || 0) +
    " with multiple families · " + (totals.get("Unclassified") || 0) + " unclassified";
  // Net credits can put a percentage outside 0–100%. Always show both dollar totals.
  const amounts = all === missing ? "No prices reported." :
    usd.format(singleNet / 100) + " in single-family lines out of " + usd.format(net / 100) +
    " in net priced lines" + (net > 0 && singleNet >= 0 && singleNet <= net ? " (" + pct.format(singleNet / net) + ")" : "") +
    "." + (missing ? " Missing prices on " + missing + " lines." : "");
  get("coverage").replaceChildren(node("strong", counts), node("span", amounts));
  get("legend").textContent = (metric === "share"
    ? "Each share uses the supplier’s lines divided by all six suppliers’ lines in that row."
    : "Darker cells indicate a larger " + (metric === "lines" ? "line count." : "absolute net order amount. Orange indicates a credit.")) +
    " Only single-family rows use the color scale. Select a cell for order examples.";
  const head = table.createTHead().insertRow();
  for (const label of ["Instrument family", ...data.vendors]) {
    const th = node("th", label); th.scope = "col"; head.append(th);
  }
  const body = table.createTBody();
  for (const [key, cell] of cells) {
    if (isSingle(key.split("|")[1])) max = Math.max(max, metric === "amount" ? Math.abs(cell.cents) : cell.lines);
  }
  for (const family of data.families) {
    if (!totals.has(family)) continue;
    const tr = body.insertRow(), th = node("th", family); th.scope = "row"; tr.append(th);
    for (const vendor of data.vendors) {
      const td = tr.insertCell(), key = [vendor, family].join("|"), c = cells.get(key);
      if (!c) { td.textContent = "—"; td.title = "No matching order lines"; continue; }
      const share = c.lines / totals.get(family);
      const priced = c.lines > c.unpriced;
      const value = metric === "share" ? pct.format(share) : metric === "lines" ? num.format(c.lines) : priced ? usd.format(c.cents / 100) : "Unpriced";
      const strength = metric === "share" ? share : (metric === "lines" ? c.lines : Math.abs(c.cents)) / (max || 1);
      const button = node("button", value);
      if (isSingle(family)) {
        const hue = metric === "amount" && c.cents < 0 ? 26 : 175;
        button.style.backgroundColor = "hsl(" + hue + " 42% " + (96 - 48 * strength) + "%)";
      } else {
        button.className = "unassigned";
      }
      const fraction = num.format(c.lines) + " of " + num.format(totals.get(family));
      if (metric === "share") button.append(node("small", fraction));
      button.setAttribute("aria-label", vendor + ", " + family + ", " + value +
        (metric === "share" ? ", " + fraction + " lines" : ""));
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
async function loadOrders() {
  data = await readJSON("data/lab/instrument-orders.json");
  options("year", data.cells.map(c => c[2]));
  options("dept", data.cells.map(c => c[3]));
  for (const id of ["year", "dept", "metric"]) get(id).onchange = render;
  render();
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
      const groups = new Map(), total = paymentVendors.map(() => null);
      for (const [di, ci, ti, cents] of d.flows) {
        const vi = paymentVendors.indexOf(d.companies[ci][0]);
        if (vi < 0 || (type.value && type.value !== index.purchaseTypes[ti][0])) continue;
        if (!groups.has(di)) groups.set(di, paymentVendors.map(() => null));
        const values = groups.get(di);
        values[vi] = (values[vi] || 0) + cents;
        total[vi] = (total[vi] ?? 0) + cents;
      }
      const sum = a => a.reduce((x, y) => x + (y || 0), 0);
      const peak = Math.max(1, ...[...groups.values()].flat().map(Math.abs));
      const table = get("pay-table");
      const header = table.createTHead().insertRow();
      for (const label of ["Paying department", ...paymentVendors]) header.append(node("th", label));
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
      for (const cents of total) footer.insertCell().textContent = cents === null ? "—" : usd.format(cents / 100);
      get("pay-status").textContent = groups.size
        ? usd.format(sum(total) / 100) + " in net payments across " + groups.size +
          " reporting departments. Darker cells show larger amounts. Orange indicates net credits. A dash means no matching payment group."
        : "No matching payment groups for this year and category.";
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
loadOrders().catch(() => { get("coverage").textContent = "The historical purchase-order data could not be loaded."; });
loadPayments().catch(() => { get("pay-status").textContent = "The payment index could not be loaded."; });
