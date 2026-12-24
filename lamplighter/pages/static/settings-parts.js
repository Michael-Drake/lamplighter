// What the sections The day, Seasons, Transitions, Built-in lights and Example tastes share: words for values, a list
// that is drawn again without losing the person's place, a select whose choices may change, and a sheet to pick looks in.
import { el, say, busy, sheet, field } from "./common.js";
import { setting } from "./settings-common.js";

export function copy(v) { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); }
export function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

// ---- words ----
export function join(words, last) {
  if (words.length < 2) return words.join("");
  return words.slice(0, -1).join(", ") + " " + (last || "and") + " " + words[words.length - 1];
}
export function first(text) { return text.charAt(0).toUpperCase() + text.slice(1); }
export function called(name) { return name.split(/[-_]/).map(first).join(" "); }            // "before-christmas": Before Christmas
export function count(n, one, many) { return n + " " + (n === 1 ? one : many); }
export function clock(minute) {
  const h = Math.floor(minute / 60) % 24, m = minute % 60;
  return (h % 12 || 12) + ":" + String(m).padStart(2, "0") + (h < 12 ? " am" : " pm");
}
export function minuteOf(text) { const p = String(text).split(":"); return +p[0] * 60 + +p[1]; }
export function long(minutes) {
  const h = Math.floor(minutes / 60), m = minutes % 60;
  return [h ? count(h, "hour", "hours") : "", m || !h ? count(m, "minute", "minutes") : ""].filter(Boolean).join(" ");
}

// ---- what the settings hold ----
export function trees(data) { return (data.trees && data.trees.trees) || []; }
export function values(data, kind) { return (data.values && data.values[kind]) || {}; }
export function kept(data) {
  return Array.from(values(data, "looks")).filter(function (e) { return (e.status || "kept") === "kept"; })
    .sort(function (a, b) { return a.name.localeCompare(b.name); });
}

// ---- pieces of a page ----
export function button(words, cls, fn) {
  const b = el("button", cls || null, words); b.type = "button";
  b.onclick = function () { busy(b, async function () { await fn(b); }); };
  return b;
}
export function heading(section, title, words) {
  section.appendChild(el("h3", "parts-heading", title));
  if (words) section.appendChild(el("p", "note", words));
}
// Fill `box` with what draw() returns, only when `about` (all that the drawing shows) changed. A button in it with a
// data-place keeps the focus.
export function redraw(box, about, draw) {
  const text = JSON.stringify(about); if (box.drawn === text) return;
  box.drawn = text;
  const at = box.contains(document.activeElement) ? document.activeElement.dataset.place : null;
  box.replaceChildren.apply(box, draw());
  if (at == null) return;
  const back = Array.from(box.querySelectorAll("[data-place]")).find(function (b) { return b.dataset.place === at && !b.disabled; });
  if (back) back.focus(); else { box.tabIndex = -1; box.focus({ preventScroll: true }); }
}
// setting() with a select whose choices follow the settings: choicesOf(data) -> [[value, words]]
export function listed(options, choicesOf) {
  const o = Object.assign({}, options, { type: "select", choices: choicesOf(options.data) }), box = setting(o), update = box.update;
  let latest = options.data;
  function choices() {
    const c = choicesOf(latest);
    if (same(c, o.choices) || document.activeElement === box.input) return;            // never under an open list
    const was = (o.choices[box.input.selectedIndex] || [null])[0];
    o.choices.splice.apply(o.choices, [0, o.choices.length].concat(c));
    box.input.replaceChildren.apply(box.input, c.map(function (p, i) { const e = el("option", null, p[1]); e.value = i; return e; }));
    box.input.selectedIndex = c.findIndex(function (p) { return same(p[0], was); });
  }
  box.input.addEventListener("blur", function () { setTimeout(choices); });
  box.update = function (d) { latest = d; choices(); update(d); };
  return box;
}
// Choices of plain values, with the one in effect among them whatever it is.
export function withValue(choices, value, words) {
  return choices.some(function (c) { return same(c[0], value); }) ? choices : choices.concat([[value, words(value)]]);
}

// ---- a sheet with a form ----
// form(title, fill, save): fill(sheet) puts the controls in; save() saves, and throws what is wrong in words.
export function form(title, fill, save, words) {
  const d = sheet(title), body = el("div", "parts-form"), why = el("p", "bad"), row = el("div", "buttons");
  why.setAttribute("role", "alert"); why.hidden = true; d.classList.add("parts-sheet");
  const yes = button(words || "Save", "main", async function () {
    why.hidden = true;
    try { await save(); } catch (e) { why.textContent = e.message; why.hidden = false; why.scrollIntoView({ block: "nearest" }); return; }
    d.close(); say("Saved");
  });
  const no = el("button", null, "Cancel"); no.type = "button"; no.onclick = function () { d.close(); };
  d.append(body, why, row); row.append(yes, no); fill(body); d.showModal(); return d;
}
// A group of ticks: ticks("Kinds of looks", [[value, words, note, fixed]], [chosen]). fixed: shown, not to be changed.
export function ticks(label, choices, chosen, changed) {
  const box = el("fieldset", "parts-ticks"), all = []; box.appendChild(el("legend", null, label));
  choices.forEach(function (c) {
    const l = el("label", "check"), i = el("input"), t = el("span"); i.type = "checkbox"; i.checked = chosen.indexOf(c[0]) >= 0;
    t.appendChild(el("span", "parts-name", c[1])); if (c[2]) t.appendChild(el("span", "note", c[2]));
    if (c[3]) i.disabled = true;
    if (changed) i.addEventListener("change", changed);
    l.append(i, t); l.about = (c[1] + " " + (c[2] || "")).toLowerCase(); all.push([c[0], i, l]); box.appendChild(l);
  });
  box.chosen = function () { return all.filter(function (a) { return a[1].checked && !a[1].disabled; }).map(function (a) { return a[0]; }); };
  box.find = function (text) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean); let n = 0;
    all.forEach(function (a) { const hit = words.every(function (w) { return a[2].about.indexOf(w) >= 0; }); a[2].hidden = !hit; if (hit) n++; });
    return n;
  };
  return box;
}
// Pick looks: rows [[name, note, fixed]], the names chosen now, and save(names). The order they were chosen in stays.
export function pickLooks(title, note, rows, chosen, save) {
  let list, none;
  return form(title, function (body) {
    if (note) body.appendChild(el("p", "note", note));
    const find = el("input"); find.type = "search"; find.autocomplete = "off";
    list = ticks("Looks", rows.map(function (r) { return [r[0], r[0], r[1], r[2]]; }), chosen);
    none = el("p", "note", rows.length ? "No look has these words." : "There are no looks to choose from."); none.hidden = rows.length > 0;
    find.addEventListener("input", function () { none.hidden = list.find(find.value) > 0; });
    list.classList.add("parts-scroll"); body.append(field("Find a look", find), list, none);
  }, function () {
    const now = list.chosen();
    return save(chosen.filter(function (n) { return now.indexOf(n) >= 0; }).concat(now.filter(function (n) { return chosen.indexOf(n) < 0; })));
  });
}
