// Routing between the views, theme toggle.
import { readHash, loadJSON } from "./util.js";
import { showState } from "./state-view.js";
import { showLocal } from "./local-view.js";
import { showLab } from "./lab-view.js";

const VIEWS = ["state", "local", "lab"];

async function route() {
  const view = VIEWS.includes(readHash().view) ? readHash().view : "state";
  for (const v of VIEWS) document.getElementById(`${v}-view`).hidden = view !== v;
  document.querySelectorAll(".tabs a").forEach((a) => {
    if (a.dataset.view === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  document.title = view === "local" ? "City and county spending per resident · Where California's money goes"
    : view === "lab" ? "Analytical chemistry purchases · Where California's money goes"
      : "Where California's money goes";
  updateFooter(view);
  try {
    if (view === "local") await showLocal();
    else if (view === "lab") await showLab();
    else await showState();
  } catch (err) {
    console.error(err);
    const h = document.querySelector(`#${view}-view h1`);
    if (h) h.textContent = "Something went wrong loading this data.";
    const sub = document.querySelector(`#${view}-view .sub`);
    if (sub) sub.textContent = `${err.message}. Try reloading the page.`;
  }
}

// Footer: when this view's data was last processed.
async function updateFooter(view) {
  const foot = document.getElementById("foot-updated");
  try {
    const idx = await loadJSON(`data/${view}/index.json`);
    const when = new Date(idx.generatedAt).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
    foot.textContent = `This page's data was last processed on ${when}.`;
  } catch (e) {
    foot.textContent = "";
  }
}

// Tabs: switching views starts each view fresh from its own defaults.
document.querySelectorAll(".tabs a").forEach((a) => a.addEventListener("click", (e) => {
  e.preventDefault();
  if (readHash().view === a.dataset.view || (!readHash().view && a.dataset.view === "state")) return;
  history.pushState(null, "", `#view=${a.dataset.view}`);
  route();
}));
// Back/forward and edited URLs can fire both events; route once.
let pending = false;
const scheduleRoute = () => { if (pending) return; pending = true; setTimeout(() => { pending = false; route(); }, 0); };
window.addEventListener("popstate", scheduleRoute);
window.addEventListener("hashchange", scheduleRoute);

// Theme: follows the system until the person picks one.
document.querySelector(".theme-toggle").addEventListener("click", () => {
  const root = document.documentElement;
  const current = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = current === "dark" ? "light" : "dark";
  root.dataset.theme = next;
  try { localStorage.setItem("ca-money-theme", next); } catch (e) { /* private mode */ }
  window.dispatchEvent(new Event("themechange"));
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => window.dispatchEvent(new Event("themechange")));

route();
