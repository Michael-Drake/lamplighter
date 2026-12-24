// The settings' section Looks: every look with what can be done to it, and the named colors and palettes looks are made of.
import { el, get, change, say, sure, field } from "./common.js";
import { saveItem, stateOf } from "./settings-common.js";
import { button, count, form, join, redraw, same } from "./settings-parts.js";
import { book, dots, first, fromHex, hex, palette } from "./look-colors.js";

export const title = "Looks";
export const id = "looks";
const FEW = 8, COLORS_MAX = 16;            // looks shown before "Show all"; colors in a palette (settings.PALETTE_MAX)
let latest = null, styles = {}, all = false;
let list, find, none, more, colorList, paletteList;

function link(words, to, cls) { const a = el("a", cls, words); a.href = to; return a; }
function placed(b, place, label) { b.dataset.place = place; b.setAttribute("aria-label", label); return b; }
function hiddenOf(kind) { return latest.values.hidden.filter(function (h) { return h.kind === kind; }).map(function (h) { return h.name; }); }
function back(kind, name, words) { return change("back", { kind: kind, name: name }).then(function () { say(words); }); }
function row(what, buttons) { const r = el("div", "looks-row"), b = el("div", "buttons"); b.append.apply(b, buttons); r.append(what, b); return r; }
async function original(kind, name) {
  if (await sure("Back to the original?", "Your changes to “" + name + "” go away.", "Back to the original")) await back(kind, name, "Back to the original");
}

// ---- looks ----
function styleName(e) { return (styles[e.style] || {}).name || first(e.style); }
function sort(e) {                         // what a person should know of it, in a word or two
  const s = stateOf(latest, "look", e.name), out = [];
  if (s === "changed") out.push("changed"); if (s === "added") out.push("yours");
  if (e.status === "draft") out.push("draft"); else if (e.status && e.status !== "kept") out.push("not in the schedule");
  if (!s) out.unshift("starter");
  return out;
}
function rows() {
  const seen = latest.values.looks.map(function (e) { return { name: e.name, number: e.number, style: styleName(e), sort: sort(e), state: stateOf(latest, "look", e.name) }; });
  seen.sort(function (a, b) { return (a.number || 1e9) - (b.number || 1e9); });
  return seen.concat(hiddenOf("look").map(function (n) { return { name: n, number: null, style: "", sort: ["hidden"], state: "hidden" }; }));
}
async function drop(e) {
  const own = e.state === "added";
  if (!await sure((own ? "Delete “" : "Hide “") + e.name + "”?", own ? "It leaves the schedule, the Light Book and every list it is in. This cannot be undone."
    : "It leaves the schedule and the Light Book. You can bring it back here.", own ? "Delete" : "Hide")) return;
  await change("look-remove", { name: e.name }); say(own ? "Deleted" : "Hidden");
}
function lookRow(e) {
  const what = el("div", "looks-what"), b = [], place = "look " + e.name + " "; what.appendChild(el("strong", null, e.name));
  if (e.number) what.append(" ", el("span", "looks-number", String(e.number)));
  what.appendChild(el("span", "note", first((e.style ? [e.style] : []).concat(e.sort).join(" · "))));
  if (e.state === "hidden") b.push(placed(button("Bring back", "plain", function () { return back("look", e.name, "It is back"); }), place + "back", "Bring back " + e.name));
  else {
    b.push(placed(link("Change", "look?name=" + encodeURIComponent(e.name), "button"), place + "change", "Change " + e.name));
    if (e.state === "changed") b.push(placed(button("Back to the original", "plain", function () { return original("look", e.name); }), place + "back", "Back to the original: " + e.name));
    b.push(placed(button(e.state === "added" ? "Delete" : "Hide", "bad", function () { return drop(e); }), place + "drop", (e.state === "added" ? "Delete " : "Hide ") + e.name));
  }
  return row(what, b);
}
function showLooks() {
  const words = find.value.toLowerCase().split(/\s+/).filter(Boolean), known = rows();
  const hits = known.filter(function (e) { const text = [e.name, e.number, e.style].concat(e.sort).join(" ").toLowerCase(); return words.every(function (w) { return text.indexOf(w) >= 0; }); });
  const some = all || words.length || hits.length <= FEW + 2 ? hits : hits.slice(0, FEW);
  redraw(list, some, function () { return some.map(lookRow); });
  list.hidden = !some.length; none.hidden = some.length > 0;
  more.hidden = some.length === hits.length; more.textContent = "Show all " + known.length;
}

// ---- colors and palettes ----
function uses(name) {                      // the looks and palettes that say this name
  const v = latest.values, t = v.transition || {}, out = { looks: [], palettes: [], change: false };
  v.looks.forEach(function (e) {
    const kinds = {}, s = styles[e.style]; if (s) s.settings.forEach(function (x) { kinds[x.name] = x.kind; });
    if (Object.keys(e.settings).some(function (k) {
      const x = e.settings[k]; if (["choice", "look", "on_off"].indexOf(kinds[k]) >= 0) return false;
      return x === name || (Array.isArray(x) && x.indexOf(name) >= 0);
    })) out.looks.push(e.name);
  });
  Object.keys(v.palettes).forEach(function (p) { if (v.palettes[p].indexOf(name) >= 0) out.palettes.push(p); });
  out.change = !!((t.ring && t.ring.color === name) || (t.two_rings && t.two_rings.between_color === name));
  return out;
}
function usedWords(u) {
  const w = [u.looks.length ? count(u.looks.length, "look", "looks") : "", u.palettes.length ? count(u.palettes.length, "palette", "palettes") : "", u.change ? "the change between looks" : ""].filter(Boolean);
  return w.length ? "Used by " + join(w) : "Not used";
}
function named(u) {
  const some = function (l) { return l.length > 6 ? l.slice(0, 5).join(", ") + " and " + (l.length - 5) + " more" : join(l); };
  return [u.looks.length ? (u.looks.length === 1 ? "The look " : "The looks ") + some(u.looks) : "", u.palettes.length ? (u.palettes.length === 1 ? "the palette " : "the palettes ") + some(u.palettes) : "",
    u.change ? "the change between looks" : ""].filter(Boolean);
}
async function dropColor(kind, name) {
  const u = uses(name), who = named(u), several = u.looks.length + u.palettes.length + (u.change ? 1 : 0) > 1;
  const text = who.length ? first(join(who)) + (several ? " use it. They keep their colors as they are now." : " uses it. It keeps its colors as they are now.") : "Nothing uses it.";
  if (!await sure("Remove “" + name + "”?", text + (stateOf(latest, kind, name) === "added" ? "" : " You can bring it back here" + (who.length ? "; what used it stays as it is then." : ".")), "Remove")) return;
  await change("color-remove", { name: name }); say("Removed");
}
function editColor(kind, name) {           // name: null for a new one
  const b = book(latest), values = latest.values[kind === "color" ? "colors" : "palettes"], was = name ? values[name] : null; let called = null, value, touched = !name;
  form(name ? first(name) : kind === "color" ? "A new color" : "A new palette", function (body) {
    if (!name) { called = el("input"); called.type = "text"; called.maxLength = 24; called.autocomplete = "off"; called.autocapitalize = "none"; body.appendChild(field("Name", called, "Small letters, like “dark red”.")); }
    else if (uses(name).looks.length) body.appendChild(el("p", "note", "A change here changes " + (uses(name).looks.length === 1 ? "the look " : "the looks ") + named({ looks: uses(name).looks, palettes: [] }).join("").replace(/^The looks? /, "") + "."));
    if (kind === "color") {
      const well = el("input"); well.type = "color"; value = was ? was.slice() : [255, 200, 140]; well.value = hex(value);
      well.addEventListener("input", function () { touched = true; value = fromHex(well.value); }); body.appendChild(field("Color", well, "Shown as it looks on the tree."));
    } else {
      value = was ? was.slice() : ["red", "green"].filter(function (n) { return b.names.indexOf(n) >= 0; }); if (!value.length) value = [[255, 0, 0]];
      body.appendChild(palette({ label: "Colors", value: value, book: b, min: 1, max: COLORS_MAX, palettes: false, changed: function (v) { touched = true; value = v; } }));
    }
  }, async function () {
    if (!touched) return;
    const to = name || called.value.trim().toLowerCase().replace(/\s+/g, " ");
    if (!to) throw new Error("Give it a name.");
    if (!name && (latest.values.colors[to] || latest.values.palettes[to])) throw new Error("There is already a color or palette called “" + to + "”.");
    if (!name && hiddenOf(kind).concat(hiddenOf(kind === "color" ? "palette" : "color")).indexOf(to) >= 0) throw new Error("“" + to + "” is one you removed. Bring it back instead, or choose another name.");
    if (name) {
      const now = (await get("settings.json")).values[kind === "color" ? "colors" : "palettes"][name];
      if (!same(now, was)) throw new Error("Somebody changed “" + name + "” while you had it open. Close this and look at it again.");
    }
    await saveItem(kind, to, function () { return value; });
  });
}
function colorRow(kind, name, state) {
  const what = el("div", "looks-what"), b = [], place = kind + " " + name + " ", bk = book(latest); what.appendChild(el("strong", null, first(name)));
  if (state === "hidden") {
    what.appendChild(el("span", "note", "Removed"));
    b.push(placed(button("Bring back", "plain", function () { return back(kind, name, "It is back"); }), place + "back", "Bring back " + name));
  } else {
    what.append(" ", dots(kind === "color" ? [bk.rgb(name)] : bk.list(name)));
    what.appendChild(el("span", "note", usedWords(uses(name)) + (state === "changed" ? " · changed" : state === "added" ? " · yours" : "")));
    b.push(placed(button("Change", "plain", function () { editColor(kind, name); }), place + "change", "Change " + name));
    if (state === "changed") b.push(placed(button("Back to the original", "plain", function () { return original(kind, name); }), place + "back", "Back to the original: " + name));
    b.push(placed(button("Remove", "bad", function () { return dropColor(kind, name); }), place + "drop", "Remove " + name));
  }
  return row(what, b);
}
function showColors() {
  [["color", colorList, "colors"], ["palette", paletteList, "palettes"]].forEach(function (k) {
    const names = Object.keys(latest.values[k[2]]), gone = hiddenOf(k[0]);
    redraw(k[1], [names.map(function (n) { return [n, latest.values[k[2]][n], uses(n), stateOf(latest, k[0], n)]; }), gone, k[0] === "palette" ? latest.values.colors : 0], function () {
      return names.map(function (n) { return colorRow(k[0], n, stateOf(latest, k[0], n)); }).concat(gone.map(function (n) { return colorRow(k[0], n, "hidden"); }));
    });
  });
}
function fold(section, words, note, make, kind) {
  const d = el("details", "looks-fold"), inner = el("div", "looks-inner"), l = el("div", "list"); d.appendChild(el("summary", null, words));
  inner.append(el("p", "sub", note), button(make, "", function () { editColor(kind, null); }), l); d.appendChild(inner); section.appendChild(d); return l;
}

export function build(section, data) {
  latest = data;
  const css = el("link"); css.rel = "stylesheet"; css.href = "static/look-colors.css"; document.head.appendChild(css);
  section.appendChild(el("p", "sub", "Every look there is. Hide one that you do not want to see, change one, or make your own."));
  const top = el("div", "buttons"); top.appendChild(link("Make a look", "look", "button main")); section.appendChild(top);
  find = el("input"); find.type = "search"; find.autocomplete = "off"; find.addEventListener("input", showLooks);
  const f = field("Find a look", find, "By its name, number or style, or a word like “draft”, “yours” or “hidden”."); f.classList.add("looks-find"); section.appendChild(f);
  list = el("div", "list"); none = el("p", "note", "No look has these words."); none.setAttribute("role", "status");
  more = button("Show all", "", function () { all = true; showLooks(); const b = list.children[FEW]; if (b) b.querySelector("a, button").focus({ preventScroll: true }); }); const m = el("div", "buttons"); m.appendChild(more);
  section.append(list, none, m);
  colorList = fold(section, "Named colors", "Looks can ask for a color by its name. Change it here, and every look that uses it changes with it.", "Add a color", "color");
  paletteList = fold(section, "Palettes", "Several colors in order, under one name.", "Add a palette", "palette");
  update(data);
  get("styles.json").then(function (d) { d.styles.forEach(function (s) { styles[s.style] = s; }); list.drawn = null; update(latest); }).catch(function () { /* the styles are called by their own names */ });
}
export function update(data) { latest = data; showLooks(); showColors(); }
