// Light/dark switch, shared by every page. Follows the system until the person
// picks one; the head of each page applies a saved choice before first paint.
export function setupTheme() {
  const system = matchMedia("(prefers-color-scheme: dark)");
  const announce = () => window.dispatchEvent(new Event("themechange"));
  document.querySelector(".theme-toggle").addEventListener("click", () => {
    const root = document.documentElement;
    const current = root.dataset.theme || (system.matches ? "dark" : "light");
    const next = current === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    try { localStorage.setItem("ca-money-theme", next); } catch (e) { /* private mode */ }
    announce();
  });
  system.addEventListener("change", announce);
}
