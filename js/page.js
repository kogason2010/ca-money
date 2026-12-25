// Shared behavior for the standalone analytical chemistry pages.
import { setupTheme } from "./theme.js";

setupTheme();
// On a phone the menu scrolls sideways: bring the current page into view.
const menu = document.querySelector(".subnav"), here = menu?.querySelector("[aria-current]");
if (here) menu.scrollLeft = Math.max(0, here.offsetLeft - (menu.clientWidth - here.offsetWidth) / 2);
