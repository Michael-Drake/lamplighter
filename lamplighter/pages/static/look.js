// The look editor: make a look, change one or copy one, and see it as you do.
//   look             a new look
//   look?name=X      change the look X
//   look?from=X      a copy of it; &general=1 begins from the general style nearest to a look of its own kind
// styles.json (styles.py) says which settings each style has, with their limits; nothing about a style is written here.
import { el, q, get, act, change, watch, bar, say, busy, sheet, sure, field, check, select } from "./common.js";
import { addSource, clearPics, still } from "./lights.js";
import { stateOf } from "./settings-common.js";
import { called } from "./settings-parts.js";
import { book, pick, palette, first, hex, isRgb } from "./look-colors.js";

const DEBOUNCE_MS = 300, RETRY_MS = 3000, AHEAD_S = 4;
const ask = new URLSearchParams(location.search);
let styles = null, data = null, colors = null, version = null, reading = false;
let opened = null;                 // the look being changed, by the name it has now; null for a new one
let was = null;                    // its entry when it was opened
let entry = null;                  // the look as it is on the page
let saved = "";                    // entry when there was nothing to save
let suggested = "";                // the name this page made up, until the person types one
let kept = {};                     // style -> its settings, for a person who looks at another style and comes back
let form = {};                     // the parts of the form that the page comes back to
let blocks = [];                   // [fn()] run after every change: what one setting means for another

function copy(v) { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); }
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
function styleOf(name) { return styles.styles.find(function (s) { return s.style === name; }); }
function lookOf(name) { return data.values.looks.find(function (e) { return e.name === name; }); }
function bare(e) { const c = copy(e); delete c.mine; return c; }
function dirty() { return !!entry && JSON.stringify(entry) !== saved; }
function clean() { saved = JSON.stringify(entry); }
function button(words, cls, fn) { const b = el("button", cls || null, words); b.type = "button"; b.onclick = function () { busy(b, async function () { await fn(b); }); }; return b; }

// ---- names ----
function free(base, max) {
  const taken = data.values.looks.map(function (e) { return e.name.toLowerCase(); });
  for (let n = 1; ; n++) {
    const end = n === 1 ? "" : " " + n, name = base.slice(0, max - end.length).trim() + end;
    if (taken.indexOf(name.toLowerCase()) < 0) return name;
  }
}
function badName(name) {
  const text = name.trim().replace(/\s+/g, " "), max = styleOf(entry.style).name_max, long = Array.from(text).length;
  if (!text) return "Give the look a name.";
  if (long > max) return "This name has " + long + " characters. A look in this style can have " + max + ".";
  if (/^#?\d+$/.test(text)) return "A name needs more than digits: looks have numbers too.";
  if (text[0] === "-") return "A name cannot begin with a dash.";
  const other = data.values.looks.find(function (e) { return e.name.toLowerCase() === text.toLowerCase() && e.name !== opened; });
  return other ? "There is already a look called “" + other.name + "”." : "";
}
function tellName() {
  const why = badName(entry.name); form.nameWhy.textContent = why; form.nameWhy.hidden = !why;
  if (why) form.name.setAttribute("aria-invalid", "true"); else form.name.removeAttribute("aria-invalid");
  return !why;
}

// ---- the picture ----
let where = null, clip = null, coming = null, asking = false, again = false, timer = null, wantedFor = "";
function treesNow() { return data.trees.trees || []; }
function shown() { return JSON.stringify([where, entry.style, entry.settings]); }
function redraw(at_once) {
  if (shown() === wantedFor && !at_once) return;
  clearTimeout(timer); timer = setTimeout(draw, at_once ? 0 : DEBOUNCE_MS);
}
async function fetchPart(from) {
  const body = { tree: where, entry: { name: "Preview", style: entry.style, settings: entry.settings, status: "draft" }, start: from };
  let r;
  try { r = await fetch("preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); }
  catch (e) { throw Object.assign(new Error("Lamplighter is not answering. Check that it is running."), { away: true }); }
  if (!r.ok) {
    let d = null; try { d = await r.json(); } catch (e) { /* said below */ }
    throw Object.assign(new Error((d && d.error) || "The picture did not come."), { away: r.status !== 400 });
  }
  const h = r.headers, bytes = new Uint8Array(await r.arrayBuffer()), size = 3 * +h.get("X-Look-Bulbs");
  return { bytes: bytes, size: size, frames: Math.floor(bytes.length / size), fps: +h.get("X-Look-FPS") || 20,
    stream: h.get("X-Look-Stream") === "1", start: +h.get("X-Look-Start") || 0, ended: h.get("X-Look-Ended") === "1" };
}
async function draw() {                    // one request at a time; what changed meanwhile is asked for next
  if (asking) { again = shown() !== wantedFor; return; }
  asking = true; again = false;
  const mine = wantedFor = shown();
  try {
    const part = await fetchPart(0);
    if (mine === shown()) { clip = { key: mine, parts: [part], t0: performance.now(), last: null, at: -1 }; tell(""); }
  } catch (e) {
    if (mine === shown()) { tell(e.message, true); if (e.away) { wantedFor = ""; clearTimeout(timer); timer = setTimeout(draw, RETRY_MS); } }
  }
  asking = false;
  if (again || mine !== shown()) draw();
}
async function next(c) {                   // the next part of a look that never repeats
  const end = c.parts[c.parts.length - 1]; coming = c; asking = true;
  try {
    const part = await fetchPart(end.ended ? 0 : end.start + end.frames);
    if (clip === c && c.key === shown()) { c.parts.push(part); if (c.parts.length > 2) { const gone = c.parts.shift(); c.t0 += gone.frames / gone.fps * 1000; c.at -= gone.frames; } }
  } catch (e) { c.waitUntil = performance.now() + RETRY_MS; }
  asking = false; coming = null; if (again || (c.key !== shown() && wantedFor !== shown())) draw();
}
function frame(now) {
  const c = clip; if (!c) return null;
  const fps = c.parts[0].fps, total = c.parts.reduce(function (n, p) { return n + p.frames; }, 0), stream = c.parts[0].stream;
  let i = Math.max(0, Math.floor((now - c.t0) / 1000 * fps));
  if (still()) i = Math.floor(c.parts[0].frames / 2);
  else if (stream) {
    if (total - i < AHEAD_S * fps && !asking && now > (c.waitUntil || 0)) next(c);
    if (i >= total) { i = total - 1; c.t0 = now - i / fps * 1000; }         // it waits for the next part
  } else i %= total;
  if (i === c.at && c.last) return c.last;
  let p = 0, k = i; while (k >= c.parts[p].frames) { k -= c.parts[p].frames; p++; }
  const part = c.parts[p];
  c.at = i; c.last = part.bytes.subarray(k * part.size, (k + 1) * part.size); return c.last;
}
let words = "";
function tell(text, bad) {
  words = text; const p = q("picture-words");
  p.className = bad ? "bad" : "note";
  p.textContent = text ? text + (clip ? " The picture shows the look before that." : "") : data.trees.example ? "Shown on an example tree. Your own take its place when you add them." : "";
}
function pictures() {
  clearPics(); clip = null;
  addSource(q("tree"), "tree", where, frame, { scene: true }); addSource(q("strip"), "strip", where, frame);
}
function whichTree() {
  const all = treesNow(), box = q("which"), list = JSON.stringify(all.map(function (t) { return [t.name, t.label]; }));
  if (!all.some(function (t) { return t.name === where; })) { where = all.length ? all[0].name : null; if (where) pictures(); }
  if (box.shown === list || box.contains(document.activeElement)) return;
  box.shown = list; box.replaceChildren(); if (all.length < 2) return;
  const s = select(all.map(function (t) { return [t.name, t.label]; }), where);
  s.addEventListener("change", function () { where = s.value; pictures(); redraw(true); });
  box.appendChild(field("Shown on", s));
}

// ---- one setting ----
function has(x) { return entry.settings[x.name] !== undefined && entry.settings[x.name] !== null; }
function valueOf(x) { return has(x) ? entry.settings[x.name] : x.default; }
function set(x, value) {
  if (value == null) delete entry.settings[x.name]; else entry.settings[x.name] = value;
  changed();
}
function places(step) { const t = String(step); return t.indexOf(".") < 0 ? 0 : t.length - t.indexOf(".") - 1; }
function round(v, d) { return +v.toFixed(d); }

// A slider with its number: shows value x scale, gives back the value.
function numbered(x, label, value, give) {
  const scale = x.kind === "share" || x.percent ? 100 : x.scale || 1, whole = x.kind === "whole" || x.whole, row = el("div", "numbered");
  const step = scale === 100 ? 1 : (x.step || 1) * scale, d = scale === 100 ? 0 : places(round(step, 4)), s = el("input"), n = el("input"), why = el("p", "bad");
  const lo = round(x.min * scale, d), hi = round(x.max * scale, d), unit = scale === 100 ? "%" : x.unit || "";
  s.type = "range"; n.type = "number"; n.inputMode = d || lo < 0 ? "decimal" : "numeric";
  [s, n].forEach(function (i) { i.min = lo; i.max = hi; }); s.step = round(step, 4); n.step = "any";
  s.setAttribute("aria-label", label); row.append(s, n);
  if (unit) { const u = el("span", "unit", unit); u.id = "u" + Math.random().toString(36).slice(2); n.setAttribute("aria-describedby", u.id); row.appendChild(u); }
  const f = field(label, n); n.before(row); row.insertBefore(n, s.nextSibling); why.setAttribute("role", "alert"); why.hidden = true; f.appendChild(why);
  function stored(shownValue) { const v = shownValue / scale; return whole ? Math.round(v) : round(v, 6); }
  function put(v, from) {
    const t = round(v * scale, scale === 100 ? 1 : Math.max(d, 2));
    if (from !== s) s.value = t; if (from !== n) n.value = t;
    s.setAttribute("aria-valuetext", t + (unit === "%" ? "%" : unit ? " " + unit : ""));
  }
  function wrong(text) { why.textContent = text; why.hidden = !text; if (text) n.setAttribute("aria-invalid", "true"); else n.removeAttribute("aria-invalid"); }
  s.addEventListener("input", function () { wrong(""); const v = stored(+s.value); put(v, s); give(v); });
  n.addEventListener("input", function () {
    const v = +n.value;
    if (n.value === "" || v < lo || v > hi) return;
    wrong(""); put(stored(v), n); give(stored(v));
  });
  n.addEventListener("change", function () {
    const v = +n.value, bad = n.value === "" || v < lo || v > hi;
    if (bad) { wrong("It goes from " + lo + " to " + hi + "."); put(f.value); } else { wrong(""); put(stored(v)); }
  });
  f.put = function (v) { f.value = v; put(v, document.activeElement === n ? n : null); };
  f.value = value; put(value);
  const tellAll = give; give = function (v) { f.value = v; tellAll(v); };
  return f;
}

function group(label) { const f = el("fieldset", "group"); f.appendChild(el("legend", null, label)); return f; }

function control(x) {                      // the control of one setting, without its help
  const value = valueOf(x);
  if (x.kind === "color") {
    const g = group(x.label);
    g.appendChild(pick({ label: x.label, value: value, book: colors, none: x.none, or: x.or, changed: function (v) { set(x, v); } })); return g;
  }
  if (x.kind === "colors") {
    const g = group(x.label);
    g.appendChild(palette({ label: x.label, value: value, book: colors, min: x.min, max: x.max, one: x.one, changed: function (v) {
      const old = colors.items(valueOf(x)); follow(x, old, colors.items(v)); set(x, v);
    } })); return g;
  }
  if (x.kind === "number" || x.kind === "share" || (x.kind === "whole" && !x.again)) return numbered(x, x.label, value, function (v) { set(x, v); });
  if (x.kind === "whole") {
    const f = numbered(x, x.label, value, function (v) { set(x, v); });
    const b = el("button", "again", "Another one"); b.type = "button"; b.setAttribute("aria-label", x.label + ": another one");
    b.onclick = function () { const v = x.min + Math.floor(Math.random() * (x.max - x.min + 1)); f.put(v); set(x, v); };
    f.appendChild(b); return f;
  }
  if (x.kind === "range") {
    const g = group(x.label), now = value.slice();
    const lo = numbered(x, "At least", now[0], function (v) { now[0] = v; if (now[1] < v) { now[1] = v; hi.put(v); } set(x, now.slice()); });
    const hi = numbered(x, "At most", now[1], function (v) { now[1] = v; if (now[0] > v) { now[0] = v; lo.put(v); } set(x, now.slice()); });
    g.append(lo, hi); return g;
  }
  if (x.kind === "choice") {
    const all = x.options.slice(); if (!all.some(function (o) { return same(o[0], value); })) all.push([value, "As it is now"]);
    const s = select(all.map(function (o, i) { return [i, o[1]]; }), all.findIndex(function (o) { return same(o[0], value); }));
    s.addEventListener("change", function () { set(x, copy(all[+s.value][0])); }); return field(x.label, s);
  }
  if (x.kind === "on_off") { const c = check(x.label, value), f = el("div", "field"); c.input.addEventListener("change", function () { set(x, c.input.checked); }); f.appendChild(c); return f; }
  if (x.kind === "look") {
    const fit = data.values.looks.filter(function (e) { return e.style !== entry.style && e.name !== opened; }).map(function (e) { return e.name; }).sort(function (a, b) { return a.localeCompare(b); });
    if (value && fit.indexOf(value) < 0) fit.unshift(value);
    const s = select(fit.map(function (n) { return [n, n]; }), value); s.addEventListener("change", function () { set(x, s.value); }); return field(x.label, s);
  }
  if (x.kind === "accent") {
    const g = group(x.label), now = copy(value), part = { kind: "share", min: 0, max: 1, step: 0.01 };
    function give() { set(x, copy(now)); }
    g.append(pick({ label: x.label, value: now[0], book: colors, changed: function (v) { now[0] = v; give(); } }));
    ["Bulbs in the accent", "Dimmest", "Brightest"].forEach(function (t, i) { g.appendChild(numbered(part, t, now[i + 1], function (v) { now[i + 1] = v; give(); })); });
    return g;
  }
  if (x.kind === "colors_of") {
    const g = group(x.label), of = styleOf(entry.style).settings.find(function (y) { return y.name === x.of; }), ticks = el("div", "ticks"); let about = null;
    g.appendChild(ticks);
    function list() { const seen = []; return colors.items(valueOf(of)).filter(function (c) { const k = JSON.stringify(colors.rgb(c)); if (seen.indexOf(k) >= 0) return false; seen.push(k); return true; }); }
    function show() {
      const all = list(), key = JSON.stringify(all); if (key === about) return; about = key;
      const on = colors.list(valueOf(x)).map(function (c) { return JSON.stringify(c); });
      ticks.replaceChildren.apply(ticks, all.map(function (c, i) {
        const l = check(first(colors.called(c)) + (typeof c === "string" ? "" : " " + (i + 1)), on.indexOf(JSON.stringify(colors.rgb(c))) >= 0), d = el("span", "dot-one"); d.setAttribute("aria-hidden", "true");
        d.style.background = hex(colors.rgb(c)); l.input.after(d);
        l.input.addEventListener("change", function () {
          const chosen = all.filter(function (c, j) { return ticks.children[j].input.checked; });
          if (!chosen.length) { l.input.checked = true; say("At least one color blinks. To let any bulb blink, use the switch above.", true); return; }
          set(x, chosen);
        });
        return l;
      }));
    }
    show(); blocks.push(show); return g;
  }
  return el("div");
}
// A color that changed in a list changes for the setting that picks from that list too.
function follow(x, old, now) {
  styleOf(entry.style).settings.forEach(function (y) {
    if (y.kind !== "colors_of" || y.of !== x.name || !has(y)) return;
    const left = colors.items(entry.settings[y.name]).map(function (c) {
      const i = old.findIndex(function (o) { return same(colors.rgb(o), colors.rgb(c)); });
      return old.length === now.length && i >= 0 && !now.some(function (o) { return same(colors.rgb(o), colors.rgb(c)); }) ? now[i] : c;
    }).filter(function (c) { return now.some(function (o) { return same(colors.rgb(o), colors.rgb(c)); }); });
    if (left.length) entry.settings[y.name] = left; else { delete entry.settings[y.name]; setTimeout(settings); }
  });
}
function begin(x) {                        // what a setting that was left out starts from
  if (x.start) return copy(x.start);
  if (x.default != null) return copy(x.default);
  if (x.kind === "colors_of") return colors.items(valueOf(styleOf(entry.style).settings.find(function (y) { return y.name === x.of; }))).slice(0, 1);
  if (x.kind === "colors") return [[255, 0, 0], [255, 200, 140]].slice(0, Math.max(x.min, 2));
  return x.kind === "color" ? [255, 200, 140] : Math.max(x.min, Math.min(x.max, 4));
}
function helped(f, x) {
  if (!x.help) return f;
  const p = el("p", "note", x.help); const h = f.querySelector("legend, label"); if (f.tagName === "FIELDSET") h.after(p); else f.appendChild(p); return f;
}
function one(x) {
  // a color says "none" among its choices; the others have a switch above them
  if (!x.none || x.kind === "color") return helped(control(x), x);
  const box = el("div", "maybe"), c = check(x.label + ": " + x.none.charAt(0).toLowerCase() + x.none.slice(1), !has(x)), inner = el("div"); box.append(c, inner);
  function show() { inner.replaceChildren(); if (!c.input.checked) inner.appendChild(helped(control(x), x)); }
  c.input.addEventListener("change", function () { if (c.input.checked) set(x, null); else set(x, begin(x)); show(); });
  show(); return box;
}
function grouped(all) {                    // of these a look has one
  const box = el("div", "maybe"), inner = el("div"), now = all.find(has) || all.find(function (x) { return x.default != null; }) || all[0];
  const s = select(all.map(function (x) { return [x.name, x.label]; }), now.name);
  function show(x) { const f = helped(control(x), x); f.querySelector("legend, label").classList.add("unseen"); inner.replaceChildren(f); }      // the choice above says it
  s.addEventListener("change", function () {
    const x = all.find(function (y) { return y.name === s.value; }), old = all.find(has), list = old && old.kind === "colors" ? colors.items(entry.settings[old.name]) : [];
    all.forEach(function (y) { delete entry.settings[y.name]; });
    set(x, x.kind === "colors" && list.length >= x.min ? list.slice(0, x.max) : begin(x)); show(x);
  });
  box.append(field(all[0].group_label, s), inner); show(now); return box;
}
function settings() {                      // the settings of the style
  const s = styleOf(entry.style), box = form.settings, more = form.more; blocks = [];
  const plain = [], fine = [], done = [];
  s.settings.forEach(function (x) {
    if (x.group) { if (done.indexOf(x.group) < 0) { done.push(x.group); plain.push(grouped(s.settings.filter(function (y) { return y.group === x.group; }))); } return; }
    (x.fine ? fine : plain).push(one(x));
  });
  box.replaceChildren.apply(box, plain); more.hidden = !fine.length; if (!plain.length) more.open = true; more.lastChild.replaceChildren.apply(more.lastChild, fine);
}

// ---- the style ----
function flat(style, given) {              // the colors a look has, in order
  const out = [];
  styleOf(style).settings.forEach(function (x) {
    const v = given[x.name]; if (v == null) return;
    if (x.kind === "colors") out.push.apply(out, colors.items(v)); else if (x.kind === "color" && !(x.or && v === x.or[0])) out.push(v);
  });
  return out;
}
function byName(given) {                   // the colors that have a name, by it
  function named(c) { return colors.names.find(function (n) { return same(colors.rgb(n), c); }) || c; }
  Object.keys(given).forEach(function (k) { const v = given[k]; if (isRgb(v)) given[k] = named(v); else if (Array.isArray(v) && v.every(isRgb)) given[k] = v.map(named); });
  return given;
}
function starting(style, from) {           // a style's first settings, in the colors the look has now
  const s = styleOf(style), out = byName(copy(s.start)), singles = s.settings.filter(function (x) { return x.kind === "color" && x.name in out; });
  s.settings.forEach(function (x) {
    if (x.kind === "colors" && x.name in out && from.length >= Math.max(x.min, x.one ? 1 : 2)) out[x.name] = x.one ? copy(from[0]) : copy(from.slice(0, x.max));
    if (x.kind === "look" && !out[x.name]) out[x.name] = (data.values.looks.find(function (e) { return e.style === "repeat" && (e.status || "kept") === "kept"; }) || data.values.looks.find(function (e) { return e.style !== style; }) || {}).name;
    if (x.required && out[x.name] == null && x.default != null) out[x.name] = copy(x.default);
  });
  if (singles.length && from.length >= singles.length && !s.settings.some(function (x) { return x.kind === "colors" && x.name in out; })) singles.forEach(function (x, i) { out[x.name] = copy(from[i]); });
  Object.keys(out).forEach(function (k) { if (out[k] == null) delete out[k]; });
  return out;
}
function toStyle(name) {
  const from = flat(entry.style, entry.settings); kept[entry.style] = entry.settings;
  entry.style = name; entry.settings = kept[name] || starting(name, from);
  if (suggested && entry.name === suggested) { suggested = entry.name = free(styleOf(name).name, styleOf(name).name_max); form.name.value = entry.name; }
  about(); settings(); tellName(); changed();
}
function about() {
  const s = styleOf(entry.style);
  form.does.textContent = s.does || ""; form.does.hidden = !s.does;
  form.special.hidden = s.offered;
  if (!s.offered && s.near) form.general.textContent = "Start a new look from " + styleOf(s.near.style).name;
}

// ---- the page ----
function changed() {
  blocks.forEach(function (fn) { fn(); });
  redraw(); state();
}
function state() {
  if (!form.save) return;
  const mine = opened ? stateOf(data, "look", opened) : "", old = opened && !dirty();
  form.save.setAttribute("aria-disabled", String(!!old)); form.save.textContent = old ? "Saved" : "Save";
  form.back.hidden = mine !== "changed"; form.gone.hidden = !opened; form.gone.textContent = mine === "added" ? "Delete" : "Hide"; form.copy.hidden = !opened;
  const real = !data.trees.example && treesNow().length > 0; form.play.hidden = !real;
  form.play.textContent = real && treesNow().length === 1 ? "Play it on " + treesNow()[0].label : "Play it on…";
  if (opened) form.copy.href = "look?from=" + encodeURIComponent(opened);
}
function part(title, note) { const s = el("section", "piece"); s.appendChild(el("h2", null, title)); if (note) s.appendChild(el("p", "note", note)); form.box.appendChild(s); return s; }

function build() {                         // the whole form, from `entry`
  const box = q("form"); form = { box: box }; box.replaceChildren(); kept = {};
  box.onsubmit = function (e) { e.preventDefault(); };
  form.news = el("div", "panel news"); form.news.hidden = true; box.appendChild(form.news);

  const who = part("Name"); form.name = el("input"); form.name.type = "text"; form.name.value = entry.name; form.name.autocomplete = "off";
  const f = field("Name", form.name); f.querySelector("label").className = "unseen"; form.nameWhy = el("p", "bad"); form.nameWhy.id = "name-why"; form.nameWhy.setAttribute("role", "alert"); form.nameWhy.hidden = true;
  form.name.setAttribute("aria-describedby", "name-why"); f.appendChild(form.nameWhy); who.appendChild(f);
  form.name.addEventListener("input", function () { entry.name = form.name.value; suggested = ""; if (!form.nameWhy.hidden || badName(entry.name).indexOf("Give") !== 0) tellName(); state(); });
  form.name.addEventListener("change", tellName);

  const kind = part("Style"), own = styleOf(entry.style), offered = styles.styles.filter(function (s) { return s.offered; });
  form.special = el("div", "special"); form.special.append(el("p", null, "This look is one of a kind, so only what is below can be changed. A new look in a general style can be changed in every way."));
  form.general = el("a", "button"); if (opened) form.general.href = "look?from=" + encodeURIComponent(opened) + "&general=1"; form.special.appendChild(form.general);
  const pairs = offered.map(function (s) { return [s.style, s.name]; }); if (!own.offered) pairs.unshift([own.style, "Its own"]);
  const s = select(pairs, entry.style), sf = field("Style", s); sf.querySelector("label").className = "unseen"; s.addEventListener("change", function () { toStyle(s.value); });
  form.does = el("p", "note"); if (own.offered) kind.append(sf, form.does); else kind.append(form.does); kind.appendChild(form.special);
  form.settings = el("div", "settings"); form.more = el("details", "more"); form.more.append(el("summary", null, "More settings"), el("div", "settings")); kind.append(form.settings, form.more);

  const when = part("When it plays"), now = entry.status || "kept", all = [["kept", "Kept: it joins the schedule"], ["draft", "A draft: to try out, not in the schedule"]];
  if (!all.some(function (a) { return a[0] === now; })) all.push([now, "As it is now: not in the schedule"]);
  const st = select(all, now); st.addEventListener("change", function () { entry.status = st.value; state(); }); when.appendChild(field("Kept or a draft", st));
  const names = Object.keys(data.values.seasons || {}); [entry.season].concat(entry.skips || []).forEach(function (n) { if (n && names.indexOf(n) < 0) names.push(n); });
  if (names.length) {
    const se = select([["", "All year"]].concat(names.map(function (n) { return [n, called(n)]; })), entry.season || "");
    se.addEventListener("change", function () { if (se.value) entry.season = se.value; else delete entry.season; state(); }); when.appendChild(field("Season", se));
    const out = group("Leave it out in"), ticks = el("div", "ticks"); out.appendChild(ticks); when.appendChild(out);
    names.forEach(function (n) {
      const c = check(called(n), (entry.skips || []).indexOf(n) >= 0); ticks.appendChild(c);
      c.input.addEventListener("change", function () { const l = names.filter(function (m, i) { return ticks.children[i].input.checked; }); if (l.length) entry.skips = l; else delete entry.skips; state(); });
    });
  }
  const cl = select(styles.clear_lights, entry.clear_lights || "either"); cl.addEventListener("change", function () { entry.clear_lights = cl.value; state(); });
  when.appendChild(field("The tree’s built-in lights", cl, "For a tree with lights of its own besides the string."));
  const no = el("textarea"); no.rows = 2; no.maxLength = styles.note_max; no.value = entry.note || ""; no.addEventListener("input", function () { if (no.value.trim()) entry.note = no.value; else delete entry.note; state(); });
  when.appendChild(field("Note", no, "Any words you like. The Light Book shows them."));

  const end = el("div", "ending"); form.why = el("p", "bad"); form.why.setAttribute("role", "alert"); form.why.hidden = true;
  form.save = button("Save", "main", function () { return save(true); }); form.play = button("Play it on…", "", play); form.copy = el("a", "button", "Make a copy");
  form.back = button("Back to the original", "", original); form.gone = button("Delete", "bad", remove);
  const first_ = el("div", "buttons"), second = el("div", "buttons"); first_.append(form.save, form.play); second.append(form.copy, form.back, form.gone); end.append(form.why, first_); box.append(end, second); second.classList.add("rest");
  about(); settings(); headings(); state(); tell(words);
}
function headings() {
  q("title").textContent = opened || (ask.get("from") ? "A copy of " + ask.get("from") : "Make a look"); document.title = (opened || "Make a look") + " · Lamplighter";
  const e = opened && lookOf(opened); q("sub").textContent = e && e.number ? "Look " + e.number : ""; q("sub").hidden = !q("sub").textContent;
}
function fail(text) { form.why.textContent = text || ""; form.why.hidden = !text; }

function ready() {                         // the entry as it is saved
  const e = bare(entry); e.name = e.name.trim().replace(/\s+/g, " "); if (e.note) e.note = e.note.trim();
  return e;
}
async function save(aloud) {               // true when it is saved
  fail("");
  if (!tellName()) { form.name.focus(); return false; }
  const sent = JSON.stringify(entry); let got;
  try { got = (await change("look-save", opened ? { name: opened, value: ready(), was: was } : { name: null, value: ready() })).result; }
  catch (e) { fail(e.message); form.why.scrollIntoView({ block: "nearest" }); if (/^Somebody/.test(e.message)) read(); return false; }
  const typed = JSON.stringify(entry) !== sent;
  opened = got.name; was = bare(got); suggested = "";
  if (!typed) { entry = copy(was); clean(); if (document.activeElement !== form.name) form.name.value = entry.name; } else saved = JSON.stringify(was);
  history.replaceState(null, "", "look?name=" + encodeURIComponent(opened));
  data = await get("settings.json"); colors = book(data); form.news.hidden = true; headings(); state();
  if (aloud) say("Saved"); return true;
}
async function play() {
  const all = treesNow(), fresh = !opened;
  async function on(t) {
    if ((fresh || dirty()) && !await save(false)) return;
    await act(t.name, "pick", { look: opened }); say((fresh ? "Saved, and p" : "P") + "laying on " + t.label);
  }
  if (all.length === 1) return on(all[0]);
  const d = sheet("Play it on"), list = el("div", "buttons stack");
  if (fresh || dirty()) d.appendChild(el("p", "note", fresh && entry.status !== "kept" ? "It is saved as a draft first." : "It is saved first."));
  all.forEach(function (t) { list.appendChild(button(t.label, "", async function () { d.close(); await on(t); })); });
  const no = el("button", "plain", "Cancel"); no.type = "button"; no.onclick = function () { d.close(); }; list.appendChild(no); d.appendChild(list); d.showModal();
}
async function original() {
  if (!await sure("Back to the original?", "Your changes to “" + opened + "” go away, and it is again as it came with Lamplighter.", "Back to the original")) return;
  await change("back", { kind: "look", name: opened }); data = await get("settings.json"); colors = book(data); open(lookOf(opened)); say("Back to the original");
}
async function remove() {
  const own = stateOf(data, "look", opened) === "added";
  if (!await sure((own ? "Delete “" : "Hide “") + opened + "”?", own ? "It leaves the schedule, the Light Book and every list it is in. This cannot be undone." : "It leaves the schedule and the Light Book. You can bring it back in the settings, under Looks.", own ? "Delete" : "Hide")) return;
  try { await change("look-remove", { name: opened }); } catch (e) { fail(e.message); return; }
  clean(); location.href = "book";
}

// ---- opening, and what somebody else changes meanwhile ----
function open(e) { opened = e.name; was = bare(e); entry = bare(e); clean(); suggested = ""; build(); redraw(true); }
function fresh() {
  const from = ask.get("from"), source = from && lookOf(from); let e;
  if (source) {
    e = bare(source); ["number", "label", "tags"].forEach(function (k) { delete e[k]; }); const near = styleOf(e.style).near;
    if (ask.get("general") && near) { e.style = near.style; e.settings = byName(copy(near.settings)); }
    e.name = free(source.name, styleOf(e.style).name_max);
  } else { const s = styles.styles.find(function (x) { return x.offered; }); e = { name: free(s.name, s.name_max), style: s.style, settings: starting(s.style, []), clear_lights: "either" }; }
  e.status = "draft"; opened = was = null; entry = e; suggested = source ? "" : e.name; clean(); build(); redraw(true);
  if (from && !source) fail("There is no look called “" + from + "” any more. This is a new one.");
}
function news(text, choices) {
  const box = form.news; if (!box.hidden && box.text === text) return;
  box.text = text; const p = el("p", null, text), b = el("div", "buttons"); p.setAttribute("role", "alert");
  choices.forEach(function (c) { b.appendChild(button(c[0], "", async function () { box.hidden = true; await c[1](); })); }); box.replaceChildren(p, b); box.hidden = false;
}
function compare() {
  if (!opened) return;
  const theirs = lookOf(opened) || (was.number != null && data.values.looks.find(function (e) { return e.number === was.number; }));
  if (!theirs) {
    news("Somebody deleted or hid “" + opened + "” while you had it open. You can still save it as a new look.", [["Keep it as a new look", function () { opened = was = null; delete entry.number; saved = ""; entry.status = entry.status || "draft"; headings(); state(); tellName(); }]]);
    return;
  }
  if (same(bare(theirs), was)) { form.news.hidden = true; return; }
  if (!dirty() && !q("form").contains(document.activeElement)) { open(theirs); return; }
  news("Somebody changed this look while you had it open.", [["Show what is saved now", function () { open(theirs); }],
    ["Keep what is on this page", function () { opened = theirs.name; was = bare(theirs); headings(); state(); }]]);
}
async function read() {
  if (reading) return; reading = true;
  try {
    const d = await get("settings.json"); data = d; colors = book(d);
    if (!entry) return;
    whichTree(); compare(); state(); redraw();
  } catch (e) { version = null; } finally { reading = false; }
}

// ---- leaving with something unsaved ----
addEventListener("beforeunload", function (e) { if (dirty()) { e.preventDefault(); e.returnValue = ""; } });
document.addEventListener("click", function (e) {            // a phone does not ask by itself
  const a = e.target.closest && e.target.closest("a[href]"); if (!a || !dirty() || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
  e.preventDefault();
  sure("Leave without saving?", "What you changed here is lost.", "Leave").then(function (yes) { if (yes) { clean(); location.href = a.href; } });
});

async function start() {
  try { const got = await Promise.all([get("styles.json"), get("settings.json")]); styles = got[0]; data = got[1]; }
  catch (e) { q("loading").textContent = e.message; setTimeout(start, RETRY_MS); return; }
  colors = book(data); q("loading").remove(); q("work").hidden = false;
  const name = ask.get("name"), e = name && lookOf(name); whichTree();
  if (e) open(e); else { fresh(); if (name) fail("There is no look called “" + name + "” any more. This is a new one."); }
}
bar("look"); start();
watch(function (d) { if (d.version === version) return; const seen = version !== null; version = d.version; if (seen || entry) read(); });
