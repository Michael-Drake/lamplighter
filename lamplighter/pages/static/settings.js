// The settings page: its sections in order, each a module of its own, and the news brought to all of them.
// settings-common.js says what a module is. One that cannot be loaded, or fails, leaves the others as they are.
import { el, q, get, watch, bar } from "./common.js";

const PARTS = [["trees", "Trees"], ["looks", "Looks"], ["day", "The day"], ["seasons", "Seasons"], ["transitions", "Transitions"],
  ["rules", "Built-in lights"], ["tastes", "Example tastes"], ["home", "Home Assistant"], ["about", "About"]];

const coming = PARTS.map(function (p) {
  return import("./settings-" + p[0] + ".js").catch(function (e) { console.error(e); return null; });
});
let parts = null;                            // [module] that were built
let loaded = null, loading = false, wanted = null;     // versions: what is shown, what to show

function broken(section) { section.appendChild(el("p", "bad", "This part of the settings did not load. Load the page again to try once more.")); }

async function build(data) {
  const modules = await Promise.all(coming); parts = [];
  q("loading").remove();
  PARTS.forEach(function (p, i) {
    const m = modules[i], title = (m && m.title) || p[1], section = el("section", "part"), h = el("h2", null, title);
    section.id = (m && m.id) || p[0]; h.id = section.id + "-title"; section.setAttribute("aria-labelledby", h.id);
    section.appendChild(h); q("parts").appendChild(section);
    const li = el("li"), a = el("a", null, title); a.href = "#" + section.id; li.appendChild(a); q("jump").appendChild(li);
    if (!m) { broken(section); return; }
    try { m.build(section, data); parts.push(m); } catch (e) { console.error(e); broken(section); }
  });
  const at = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (at) at.scrollIntoView();               // the sections were not there yet when the page opened
}

async function load() {
  if (loading) return;
  loading = true;
  try {
    while (loaded !== wanted) {
      const version = wanted, data = await get("settings.json");
      if (!parts) await build(data);
      else parts.forEach(function (m) { try { m.update(data); } catch (e) { console.error(e); } });
      loaded = version;
    }
  } catch (e) { if (!parts) q("loading").textContent = e.message; }      // asked again with the next news
  loading = false;
}

bar("settings");
watch(function (d) { wanted = d.version; load(); });
