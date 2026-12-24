// Controls that save by themselves, for every section of the settings page.
//
//   import { setting, original, isChanged } from "./settings-common.js";
//
// A SECTION is a module with `title`, `id`, `build(section, data)` and `update(data)`; data is the answer of
// settings.json. settings.js has put the <h2> with `title` in the section already: build adds what goes under it, once.
// Never call settings.json yourself: after every change, here or on another device, settings.js reads it and calls update.
//
// setting(options) makes one labelled control and gives back its element: put it on the page, and hand it the news with
// element.update(data). The control saves when the person is done changing it, says "Saved", and when the change is refused
// it shows the old value again with the reason under it. News never touches a control the person is using.
//
//   One value of the settings. `key` is where it is inside the item: a word, a list of words, or left out for the whole.
//     const first = setting({ kind: "day", name: "slots", key: "shortest", data, type: "number", min: 15, max: 720, step: 15,
//                             unit: "minutes", label: "Shortest", note: "How long one look plays at least." });
//     section.appendChild(first);            // in build
//     first.update(data);                    // in update
//   It carries its own "Changed · Back to the original" (marker: false leaves that out).
//
//   Anything else: say how it is read and saved.
//     setting({ data, type: "slider", min: 0, max: 100, unit: "%", label: "Brightness",
//               read: (data) => 80, save: (value) => act("fir", "brightness", { level: value }) });
//
//   type      "text", "number", "time" ("07:30"), "checkbox", "select" or "slider"
//   choices   select: [[value, words], ...]; the values may be numbers, true/false or null
//   min, max, step, unit      number and slider
//   optional  number, text and time may be empty, which is null
//   maxlength, placeholder    text
//   show, put a value on its way to the control and back, when the two differ
//   done(value)   called after a save that worked
//   element.input is the control itself; element.fail(words) shows a reason under it.
//
// original(kind, name, data, more) is only the marker: "Changed" and a button "Back to the original" while the item differs
// from the starter set's, "Hidden" and "Bring it back" for a hidden one, nothing for the rest. It has update(data) too.
//   more: { key: one value inside the item, what: "Shortest" (said to screen readers) }
// isChanged(data, kind, name, key)   whether it differs from the starter set's
// stateOf(data, kind, name)          "changed", "added" (the person's own), "hidden" or ""
// valueOf(data, kind, name, key)     the value in effect
// saveItem(kind, name, edit)         saves one item: edit(a copy of it as it is now) returns the new one. One at a time, each
//                                    from the newest settings, so two quick changes to one item never undo each other.
import { el, get, change, say, busy, field, check, select } from "./common.js";

const PLACES = { day: "day", transition: "transition", season: "seasons", rule: "rules", tag: "tags", color: "colors", palette: "palettes", look: "looks" };
const LISTED = { rule: "id", look: "name" };                 // the kinds that are lists, and what names an entry
const WAIT_MS = { number: 700, time: 900, slider: 250 };     // arrow keys and half-typed times change many times in a row

function path(key) { return key == null ? [] : Array.isArray(key) ? key : [key]; }
function at(value, key) { return path(key).reduce(function (v, k) { return v == null ? undefined : v[k]; }, value); }
function same(a, b) {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) !== Array.isArray(b)) return false;
  const k = Object.keys(a); return k.length === Object.keys(b).length && k.every(function (n) { return n in b && same(a[n], b[n]); });
}
function copy(v) { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); }
function withValue(item, key, value) {
  const keys = path(key); if (!keys.length) return value;
  const out = copy(item) || {}; let o = out;
  keys.slice(0, -1).forEach(function (k) { o = o[k] = o[k] || {}; });
  o[keys[keys.length - 1]] = value; return out;
}
function rowOf(data, kind, name) { return ((data && data.changes) || []).find(function (c) { return c.kind === kind && c.name === name; }); }

export function valueOf(data, kind, name, key) {
  const values = (data && data.values) || {};
  if (kind === "families") return at(values.families, key);
  const all = values[PLACES[kind]] || {};
  return at(LISTED[kind] ? Array.from(all).find(function (e) { return e[LISTED[kind]] === name; }) : all[name], key);
}
export function stateOf(data, kind, name) { const r = rowOf(data, kind, name); return r ? r.state : ""; }
export function isChanged(data, kind, name, key) {
  const r = rowOf(data, kind, name);
  return !!r && r.state === "changed" && (key == null || !same(at(r.mine, key), at(r.original, key)));
}

let line = Promise.resolve();                                // the changes wait for each other here
export function saveItem(kind, name, edit) {
  const mine = line.then(async function () {
    const was = valueOf(await get("settings.json"), kind, name);
    return change("save", { kind: kind, name: name, value: edit(copy(was)) });
  });
  line = mine.catch(function () { /* told to the one who asked */ });
  return mine;
}

export function original(kind, name, data, more) {
  const m = more || {}, box = el("div", "marker"), word = el("span", "marker-word"), b = el("button", "plain"); b.type = "button";
  let latest = data;
  box.append(word, b);
  b.onclick = function () {
    busy(b, async function () {
      const r = rowOf(latest, kind, name), keys = path(m.key);
      if (!r) return;
      // one value inside an item goes back alone: the item's other changes stay
      const rest = keys.length && r.mine && !same(withValue(r.mine, keys, at(r.original, keys)), r.original);
      if (rest) await saveItem(kind, name, function (item) { return withValue(item, keys, copy(at(r.original, keys))); });
      else await change("back", { kind: kind, name: name });
      say(r.state === "hidden" ? "It is back" : "Back to the original");
    });
  };
  box.update = function (d) {
    latest = d;
    const hidden = stateOf(d, kind, name) === "hidden" && m.key == null;
    box.hidden = !hidden && !isChanged(d, kind, name, m.key);
    word.textContent = hidden ? "Hidden" : "Changed"; b.textContent = hidden ? "Bring it back" : "Back to the original";
    if (m.what) b.setAttribute("aria-label", b.textContent + ": " + m.what);
  };
  box.update(data); return box;
}

function control(o) {
  if (o.type === "checkbox") return check(o.label, false).input;
  if (o.type === "select") return select(o.choices.map(function (c, i) { return [i, c[1]]; }));
  const i = el("input"); i.type = o.type === "slider" ? "range" : o.type || "text";
  ["min", "max", "step", "placeholder"].forEach(function (k) { if (o[k] != null) i[k] = o[k]; });
  if (o.maxlength) i.maxLength = o.maxlength;
  if (o.type === "number") { if (o.step == null) i.step = "any"; i.inputMode = Number.isInteger(o.step) && !(o.min < 0) ? "numeric" : "decimal"; }
  if (!o.type || o.type === "text") i.autocomplete = "off";
  return i;
}

export function setting(o) {
  const input = control(o), wait = WAIT_MS[o.type] || 0, own = !o.save && o.kind;
  const read = o.read || function (d) { return valueOf(d, o.kind, o.name, o.key); };
  const save = o.save || function (v) { return saveItem(o.kind, o.name, function (item) { return withValue(item, o.key, v); }); };
  let box, out = null;
  if (o.type === "checkbox") {
    box = el("div", "field"); box.appendChild(input.parentElement);
    if (o.note) { const p = el("p", "note", o.note); p.id = "n" + Math.random().toString(36).slice(2); input.setAttribute("aria-describedby", p.id); box.appendChild(p); }
  } else box = field(o.label, input, o.note);
  box.classList.add("setting", "setting-" + (o.type || "text"));
  if (o.unit || o.type === "slider") {                       // the unit, or the slider's number, beside the control
    const row = el("div", "setting-row"); input.before(row); out = el(o.type === "slider" ? "output" : "span", "setting-unit"); row.append(input, out);
    if (o.type === "slider") out.htmlFor = input.id; else { out.textContent = o.unit; out.id = input.id + "-unit"; }
    if (o.type !== "slider") input.setAttribute("aria-describedby", [out.id, input.getAttribute("aria-describedby")].filter(Boolean).join(" "));
  }
  const why = el("p", "bad setting-why"); why.setAttribute("role", "alert"); why.hidden = true; box.appendChild(why);
  const mark = own && o.marker !== false ? original(o.kind, o.name, o.data, { key: o.key, what: o.label }) : null;
  if (mark) box.appendChild(mark);

  let known = read(o.data), next = known;                    // what is saved; what the latest news says is saved
  let timer = null, saving = 0, held = false;
  function told() { if (o.type === "slider") { out.textContent = input.value + (o.unit === "%" ? "%" : o.unit ? " " + o.unit : ""); input.setAttribute("aria-valuetext", out.textContent); } }
  function show(value) {
    const v = o.show ? o.show(value) : value;
    if (o.type === "checkbox") input.checked = !!v;
    else if (o.type === "select") input.selectedIndex = o.choices.findIndex(function (c) { return same(c[0], v == null ? null : v); });
    else { const text = v == null ? "" : String(v); if (input.value !== text) input.value = text; }
    told();
  }
  function taken() {                                         // the control's value; throws what is wrong with it in words
    let v;
    if (o.type === "checkbox") v = input.checked;
    else if (o.type === "select") v = input.selectedIndex < 0 ? null : o.choices[input.selectedIndex][0];
    else if (o.type === "number" || o.type === "slider") {
      if (input.value === "" && !(o.optional && !input.validity.badInput)) throw new Error("Type a number" + span() + ".");
      v = input.value === "" ? null : Number(input.value);
      if (v != null && ((o.min != null && v < o.min) || (o.max != null && v > o.max))) throw new Error("It must be a number" + span() + ".");
    } else {
      v = input.value.trim();
      if (v === "" && o.type === "time" && !o.optional) throw new Error("Choose a time.");
      if (v === "" && o.optional) v = null;
    }
    return o.put ? o.put(v) : v;
  }
  function span() { return o.min != null && o.max != null ? " from " + o.min + " to " + o.max : o.min != null ? ", " + o.min + " or more" : ""; }
  function fail(words) { why.textContent = words || ""; why.hidden = !words; if (words) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid"); }
  function inUse() { return held || timer != null || saving > 0 || (document.activeElement === input && o.type !== "checkbox"); }
  function settle() { if (!inUse() && !same(known, next)) { known = next; show(known); } }

  async function commit() {
    clearTimeout(timer); timer = null;
    let v; try { v = taken(); } catch (e) { show(known); fail(e.message); return; }
    if (same(v, known)) { fail(""); return; }
    const was = known; known = v; saving++;
    fail("");
    try { await save(v); next = v; say("Saved"); if (o.done) o.done(v); }
    catch (e) {
      if (same(known, v)) { known = was; if (timer == null) show(was); fail(e.message); }      // else a newer change is on its way
    }
    saving--; settle();
  }
  input.addEventListener("input", function () { told(); fail(""); });
  input.addEventListener("change", function () { clearTimeout(timer); if (wait) timer = setTimeout(commit, wait); else commit(); });
  input.addEventListener("blur", function () { if (timer != null) commit(); setTimeout(settle); });
  if (o.type === "slider") {                                 // a drag is not a focus in Safari
    input.addEventListener("pointerdown", function () { held = true; });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach(function (n) { addEventListener(n, function () { if (held) { held = false; setTimeout(settle); } }); });
  }
  box.input = input; box.fail = fail;
  box.update = function (d) { next = read(d); settle(); if (mark) mark.update(d); };
  show(known); return box;
}
