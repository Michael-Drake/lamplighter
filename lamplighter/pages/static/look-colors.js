// Choosing colors, on the look editor and in the settings.
//
// A color in a look is a named color ("candle") or [r, g, b] as the bulbs get it. A bulb reads brighter than its numbers, so
// a color is shown, and chosen, as it looks: as lights.js draws it. What is stored is the bulbs' own numbers, and they stay
// exactly as they are until somebody picks another color.
//
//   book(data)     the named colors and palettes of settings.json: {rgb(color), list(colors), called(color), names, palettes}
//   pick({ label, value, book, none, or, changed })                 one color: the browser's picker beside the named colors
//   palette({ label, value, book, min, max, one, changed })         several, in order: add, remove, move, or start from a palette
// Both give back an element with update(value, book). changed(value) is called at every change a person makes.
import { el, select } from "./common.js";

const SHOWN = 0.6;                         // the exponent of lights.js
const NEW = [255, 200, 140];
let n = 0;

export function lift(v) { return Math.round(255 * Math.pow(v / 255, SHOWN)); }
export function unlift(v) { return Math.round(255 * Math.pow(v / 255, 1 / SHOWN)); }
export function hex(rgb) { return "#" + rgb.map(function (v) { return lift(v).toString(16).padStart(2, "0"); }).join(""); }
export function fromHex(text) { return [1, 3, 5].map(function (i) { return unlift(parseInt(text.slice(i, i + 2), 16)); }); }
export function isRgb(v) { return Array.isArray(v) && v.length === 3 && v.every(function (x) { return typeof x === "number"; }); }
export function first(text) { return text.charAt(0).toUpperCase() + text.slice(1); }

export function book(data) {
  const v = (data && data.values) || {}, colors = v.colors || {}, palettes = v.palettes || {};
  const b = { names: Object.keys(colors), palettes: Object.keys(palettes) };
  b.rgb = function (c) { return isRgb(c) ? c : colors[c] || [0, 0, 0]; };
  b.items = function (value) {             // the colors of a list, a palette or one color, each as it is written
    if (value == null) return [];
    if (typeof value === "string") return palettes[value] ? palettes[value].slice() : [value];
    return isRgb(value) ? [value] : value.slice();
  };
  b.list = function (value) { return b.items(value).map(b.rgb); };
  b.called = function (c) { return typeof c === "string" ? c : "your own color"; };
  return b;
}

function button(words, fn) { const b = el("button", null, words); b.type = "button"; b.onclick = fn; return b; }
function off(b, yes) { if (yes) b.setAttribute("aria-disabled", "true"); else b.removeAttribute("aria-disabled"); }
function isOff(b) { return b.getAttribute("aria-disabled") === "true"; }

export function dots(list) {               // a small line of colors, for the eye only
  const box = el("span", "color-dots"); box.setAttribute("aria-hidden", "true");
  list.forEach(function (rgb) { const d = el("span"); d.style.background = hex(rgb); box.appendChild(d); });
  return box;
}

export function pick(o) {
  const box = el("div", "color-line"), well = el("input"), extra = [];
  if (o.or) extra.push([o.or[0], o.or[1]]);
  if (o.none) extra.push([null, o.none]);
  let value = o.value, b = o.book, list = select([], null), names = "";
  well.type = "color"; box.append(well, list);
  box.name = function (label) { well.setAttribute("aria-label", label + ": pick a color"); list.setAttribute("aria-label", label + ": named color"); };
  box.name(o.label);
  function show() {
    const now = JSON.stringify(b.names);
    if (now !== names && document.activeElement !== list) {
      names = now;
      list.replaceChildren.apply(list, extra.map(function (e, i) { return ["x" + i, e[1]]; }).concat([["own", "A color of your own"]],
        b.names.map(function (name) { return ["n" + name, first(name)]; })).map(function (p) { const e = el("option", null, p[1]); e.value = p[0]; return e; }));
    }
    const x = extra.findIndex(function (e) { return e[0] === (value == null ? null : value); });
    const to = x >= 0 ? "x" + x : typeof value === "string" ? "n" + value : "own";
    if (list.value !== to) list.value = to;
    well.hidden = x >= 0;
    if (x < 0 && document.activeElement !== well) well.value = hex(b.rgb(value));
  }
  well.addEventListener("input", function () { value = fromHex(well.value); list.value = "own"; o.changed(value); });
  well.addEventListener("blur", show);
  list.addEventListener("change", function () {
    const to = list.value;
    if (to === "own") value = (value == null || extra.some(function (e) { return e[0] === value; }) ? NEW : b.rgb(value)).slice();
    else value = to[0] === "x" ? extra[+to.slice(1)][0] : to.slice(1);
    well.value = hex(b.rgb(value)); show(); o.changed(value);
  });
  box.update = function (v, newer) { value = v; b = newer || b; show(); };
  show(); return box;
}

export function palette(o) {
  const box = el("div", "palette"), row = el("div", "palette-row"), at = el("p", "palette-at note"), line = el("div", "palette-one"), moves = el("div", "buttons");
  const from = el("div", "field"), start = select([], null), more = o.max > o.min;
  let value = o.value, b = o.book, sel = 0, names = "";
  row.setAttribute("role", "group"); row.setAttribute("aria-label", o.label);
  at.setAttribute("role", "status");
  const one = pick({ label: o.label, value: null, book: b, changed: function (c) { edit(function (list) { list[sel] = c; }); } });
  const add = button("Add", function () { if (isOff(add)) return; edit(function (list) { list.splice(sel + 1, 0, list.length ? list[sel] : NEW.slice()); sel = Math.min(sel + 1, list.length - 1); }); });
  add.setAttribute("aria-label", "Add a color after this one");
  const before = button("Earlier", function () { if (!isOff(before)) move(-1); }), after = button("Later", function () { if (!isOff(after)) move(1); });
  const gone = button("Remove", function () { if (isOff(gone)) return; edit(function (list) { list.splice(sel, 1); sel = Math.max(0, Math.min(sel, list.length - 1)); }); });
  moves.append(before, after); if (more) moves.append(gone);
  line.append(one, moves);
  start.id = "palette-" + (++n); const label = el("label", null, "Start from a palette"); label.htmlFor = start.id; from.append(label, start);
  if (o.palettes === false) from.hidden = true;
  box.append(row, at, line, from);

  function edit(fn) {
    const list = b.items(value); fn(list);
    value = o.one && list.length === 1 ? list[0] : list; show(); o.changed(value);
  }
  function move(by) { edit(function (list) { const c = list.splice(sel, 1)[0]; sel += by; list.splice(sel, 0, c); }); }
  function show() {
    const list = b.items(value); sel = Math.max(0, Math.min(sel, list.length - 1));
    const had = Array.from(row.querySelectorAll(".swatch"));
    while (had.length > list.length) had.pop().remove();
    while (had.length < list.length) {
      const s = button("", function () { sel = Array.from(row.querySelectorAll(".swatch")).indexOf(s); show(); });
      s.className = "swatch"; s.appendChild(el("span")); had.push(s); if (add.parentNode) add.before(s); else row.appendChild(s);
    }
    if (more && !add.parentNode) row.appendChild(add);
    had.forEach(function (s, i) {
      s.firstChild.style.background = hex(b.rgb(list[i])); s.setAttribute("aria-pressed", String(i === sel));
      s.setAttribute("aria-label", "Color " + (i + 1) + " of " + list.length + ": " + b.called(list[i]));
    });
    const words = "Color " + (sel + 1) + " of " + list.length + (typeof value === "string" && b.palettes.indexOf(value) >= 0 ? ", from the palette “" + value + "”" : "");
    if (at.textContent !== words) at.textContent = words;
    one.name("Color " + (sel + 1)); one.update(list[sel], b); line.hidden = !list.length;
    moves.hidden = o.max < 2 || (list.length < 2 && !more);
    off(before, sel === 0); off(after, sel >= list.length - 1); off(gone, list.length <= o.min); off(add, list.length >= o.max);
    const fit = b.palettes.filter(function (p) { const k = b.items(p).length; return k >= o.min && k <= o.max; }), now = JSON.stringify(fit);
    if (now !== names && document.activeElement !== start) {
      names = now;
      start.replaceChildren.apply(start, [["", "Choose a palette…"]].concat(fit.map(function (p) { return [p, first(p)]; })).map(function (p) { const e = el("option", null, p[1]); e.value = p[0]; return e; }));
    }
    if (o.palettes !== false) from.hidden = !fit.length;
    start.value = typeof value === "string" && fit.indexOf(value) >= 0 ? value : "";
  }
  start.addEventListener("change", function () { if (!start.value) { show(); return; } value = start.value; sel = 0; show(); o.changed(value); });
  box.update = function (v, newer) { value = v; b = newer || b; show(); };
  show(); return box;
}
