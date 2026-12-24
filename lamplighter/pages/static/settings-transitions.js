// How looks change over: the settings of a change, tried on a picture of a tree before they are saved. The picture plays
// real frames of the change (`transition?...`), drawn by the code that draws it on the trees (engine/transitions.py).
import { el, change, say, field, select } from "./common.js";
import { setting, original } from "./settings-common.js";
import { addSource, dropPics, still } from "./lights.js";
import { button, copy, first, kept, same, trees, values } from "./settings-parts.js";

export const title = "How looks change over";
export const id = "transitions";

const FPS = 20, LONGEST_S = 120, WIDTH_MAX = 200;         // the engine's: a whole change may take 120 s, a band is 1 to 200 steps
const KEYS = ["type", "seconds", "rings", "ring", "two_rings"];
const TYPES = [[1, "Wave"], [2, "Ring of light"], [3, "Two rings"]];
const EDGES = [["plain", "No light"], ["ring", "A ring of light"]];
const OWN = [["clear", "Steady warm white"], ["on", "On"], ["off", "Off"], ["steady-multi", "Steady multicolor"], ["twinkle-warm-white", "Twinkling warm white"],
  ["slow-fade-warm-white", "Slowly fading warm white"], ["slow-fade-multi", "Slowly fading multicolor"], ["slow-switch", "Flipping slowly"], ["fast-switch", "Flipping fast"],
  ["slow-color-change", "Changing colors slowly"], ["slow-fade", "Slowly fading"]];
let latest = null, saved = {}, draft = {}, onBox, rest, fields = [], ringPart, twoPart, two = [], why, buttons, marks = [], film, long_;

function takes(d) {                        // the longest of the three kinds of change with these settings, in seconds
  const w = d.ring.thickness, t = d.two_rings, two_ = t.gap + (t.ring_one === "ring" ? w : 0) + (t.ring_two === "ring" ? w : 0);
  return function (kind) { const all = d.rings + (kind === 1 ? 0 : kind === 2 ? w : two_); return Math.ceil(all * d.seconds * FPS / d.rings - 1e-9) / FPS; };
}
function longest(d) { const t = takes(d); return Math.max(t(1), t(2), t(3)); }
// The engine fills in what the settings leave out; so do we.
function whole(data) {
  const v = values(data, "transition"), ring = v.ring || {}, t = v.two_rings || {}, rings = v.rings == null ? 40 : v.rings;
  return { type: v.type || 2, seconds: v.seconds == null ? 4 : v.seconds, rings: rings,
    ring: Object.assign({ color: "white", brightness: 100, thickness: 4 }, ring),
    two_rings: Object.assign({ between_color: "candle", base_look: null, base_own_lights: "clear", gap: Math.max(1, Math.round(rings / 3)), ring_one: "plain", ring_two: "plain" }, t) };
}
function dirty() { return KEYS.filter(function (k) { return !same(draft[k], saved[k]); }); }

export function build(section, data) {
  latest = data; saved = whole(data); draft = copy(saved); fields = []; marks = []; two = [];
  onBox = setting({ kind: "transition", name: "on", data: data, type: "checkbox", label: "Change from look to look little by little", note: "Off, a tree changes to its next look at once." });
  section.appendChild(onBox);
  rest = el("div", "parts-change"); section.appendChild(rest);
  film = player(); rest.appendChild(film.box);
  const form = el("div", "parts-form"); rest.appendChild(form);

  pick(form, "What it looks like", function () { return TYPES; }, ["type"], "The new look comes down the tree: by itself, behind a ring of light, or in two steps with a plain color between them.");
  slide(form, "How long it takes from top to bottom", ["seconds"], 0.5, 60, 0.5, function (v) { return v + (v === 1 ? " second" : " seconds"); });
  slide(form, "Steps from top to bottom", ["rings"], 4, 200, 1, String, "Fewer steps move in jumps; more steps move smoothly.");
  mark(form, "type", "What it looks like"); mark(form, "seconds", "How long it takes"); mark(form, "rings", "Steps");

  ringPart = part(form, "The ring of light");
  color(ringPart, "Color", ["ring", "color"], false);
  slide(ringPart, "Brightness", ["ring", "brightness"], 0, 100, 1, function (v) { return v + "%"; });
  slide(ringPart, "Thickness", ["ring", "thickness"], 1, WIDTH_MAX, 1, function (v) { return v === 1 ? "1 step" : v + " steps"; });
  mark(ringPart, "ring", "The ring of light");

  twoPart = part(form, "Between the two rings");
  pick(twoPart, "What shows there", function (d) {
    return [[null, "A plain color"]].concat(kept(d).map(function (e) { return [e.name, "The look " + e.name]; }));
  }, ["two_rings", "base_look"]);
  two.color = color(twoPart, "Its color", ["two_rings", "between_color"], true);
  slide(twoPart, "How much shows between the rings", ["two_rings", "gap"], 1, WIDTH_MAX, 1, function (v) { return v === 1 ? "1 step" : v + " steps"; });
  pick(twoPart, "Edge of the first ring", function () { return EDGES; }, ["two_rings", "ring_one"]);
  pick(twoPart, "Edge of the second ring", function () { return EDGES; }, ["two_rings", "ring_two"]);
  two.own = pick(twoPart, "The tree's built-in lights meanwhile", function () { return OWN; }, ["two_rings", "base_own_lights"]);
  mark(twoPart, "two_rings", "Between the two rings");

  long_ = el("p", "note"); why = el("p", "bad"); why.setAttribute("role", "alert"); why.hidden = true;
  buttons = el("div", "buttons");
  buttons.append(button("Save these", "main", save), button("Undo", null, function () { draft = copy(saved); why.hidden = true; show(true); }));
  form.append(long_, why, buttons);
  update(data);
}

export function update(data) {
  const before = saved; latest = data; saved = whole(data);
  KEYS.forEach(function (k) { if (same(draft[k], before[k])) draft[k] = copy(saved[k]); });     // what is being tried stays
  onBox.update(data); marks.forEach(function (m) { m.update(data); }); film.looks(); show(false);
}

// ---- the controls, on the values being tried ----
function at(d, path) { return path.reduce(function (o, k) { return o[k]; }, d); }
function tried(path, value) {
  if (path.length === 1) draft[path[0]] = value; else draft[path[0]][path[1]] = value;
  why.hidden = true; show(false);
}
function part(form, name) { const f = el("fieldset", "parts-end"); f.appendChild(el("legend", null, name)); form.appendChild(f); return f; }
function mark(box, key, what) { const m = original("transition", key, latest, { what: what }); marks.push(m); box.appendChild(m); }
function slide(box, label, path, lo, hi, step, words, note) {
  const i = el("input"), out = el("output"), row = el("div", "setting-row"); i.type = "range"; i.min = lo; i.max = hi; i.step = step;
  const f = field(label, i, note); i.before(row); row.append(i, out); out.htmlFor = i.id; out.className = "parts-value"; box.appendChild(f);
  function told() { out.textContent = words(at(draft, path)); i.setAttribute("aria-valuetext", out.textContent); }
  i.addEventListener("input", function () { tried(path, Number(i.value)); });
  fields.push(function () { const v = at(draft, path); if (Number(i.value) !== v) i.value = v; told(); });
}
function pick(box, label, choicesOf, path, note) {
  const s = select([], null), f = field(label, s, note); let choices = []; box.appendChild(f);
  s.addEventListener("change", function () { tried(path, choices[s.selectedIndex][0]); });
  fields.push(function (force) {
    const v = at(draft, path); let c = choicesOf(latest);
    if (!c.some(function (x) { return same(x[0], v); })) c = c.concat([[v, String(v)]]);
    if (!same(c, choices) && (force || document.activeElement !== s)) {
      choices = c; s.replaceChildren.apply(s, c.map(function (x, i) { const o = el("option", null, x[1]); o.value = i; return o; }));
    }
    const n = choices.findIndex(function (x) { return same(x[0], v); }); if (s.selectedIndex !== n) s.selectedIndex = n;
  });
  return f;
}
// A bulb reads brighter than its numbers, so a color is shown, and chosen, as it looks (as lights.js draws it).
function seen(rgb) { return rgb.map(function (v) { return Math.round(255 * Math.pow(v / 255, 0.6)); }); }
function sent(rgb) { return rgb.map(function (v) { return Math.round(255 * Math.pow(v / 255, 1 / 0.6)); }); }
function hex(rgb) { return "#" + seen(rgb).map(function (v) { return v.toString(16).padStart(2, "0"); }).join(""); }
function plainRgb(v) { return Array.isArray(v) && v.length === 3 && v.every(function (n) { return typeof n === "number"; }); }
function color(box, label, path, palettes) {
  const s = select([], null), well = el("input"), dots = el("span", "parts-dots"), row = el("div", "parts-color"), f = field(label, s); let choices = [];
  well.type = "color"; well.setAttribute("aria-label", label + ": your own color"); s.before(row); row.append(s, dots, well); box.appendChild(f);
  const OWN_COLOR = "own";
  function rgbs(v) { const c = values(latest, "colors"), p = values(latest, "palettes"); return plainRgb(v) ? [v] : c[v] ? [c[v]] : Array.isArray(v) || p[v] ? (p[v] || v).map(function (x) { return plainRgb(x) ? x : c[x] || [0, 0, 0]; }) : [[255, 200, 140]]; }
  s.addEventListener("change", function () { const c = choices[s.selectedIndex][0]; tried(path, c === OWN_COLOR ? rgbs(at(draft, path))[0].slice() : c); });
  well.addEventListener("input", function () { const h = well.value; tried(path, sent([1, 3, 5].map(function (n) { return parseInt(h.slice(n, n + 2), 16); }))); });
  fields.push(function (force) {
    const v = at(draft, path), c = Object.keys(values(latest, "colors")).map(function (n) { return [n, first(n)]; });
    if (palettes) Object.keys(values(latest, "palettes")).forEach(function (n) { c.push([n, first(n) + " (several colors)"]); });
    c.push([OWN_COLOR, "A color of your own"]);
    if (!plainRgb(v) && !c.some(function (x) { return same(x[0], v); })) c.push([v, Array.isArray(v) ? "Several colors of your own" : first(String(v))]);
    if (!same(c, choices) && (force || document.activeElement !== s)) {
      choices = c; s.replaceChildren.apply(s, c.map(function (x, i) { const o = el("option", null, x[1]); o.value = i; return o; }));
    }
    const n = choices.findIndex(function (x) { return same(x[0], plainRgb(v) ? OWN_COLOR : v); }); if (s.selectedIndex !== n) s.selectedIndex = n;
    well.hidden = !plainRgb(v); if (!well.hidden && document.activeElement !== well) well.value = hex(v);
    const show_ = rgbs(v).map(hex); dots.hidden = !well.hidden;
    if (dots.about !== show_.join()) { dots.about = show_.join(); dots.replaceChildren.apply(dots, show_.map(function (h) { const d = el("span", "parts-dot"); d.style.background = h; return d; })); }
  });
  return f;
}
function show(force) {
  fields.forEach(function (f) { f(force); });
  const t = draft.two_rings, two_ = draft.type === 3;
  rest.hidden = values(latest, "transition").on === false;
  twoPart.hidden = !two_; two.color.hidden = !!t.base_look;
  ringPart.hidden = !(draft.type === 2 || (two_ && (t.ring_one === "ring" || t.ring_two === "ring")));
  two.own.hidden = !trees(latest).some(function (x) { return x.clear_entity; });
  const n = dirty().length, s = takes(draft)(draft.type), words = "A whole change takes " + (Math.round(s * 10) / 10) + " seconds.";
  if (long_.textContent !== words) long_.textContent = words;
  buttons.hidden = !n; marks.forEach(function (m) { m.classList.toggle("parts-wait", !!n); });      // first save or undo what is tried
  film.play();
}
const TOO_LONG = "With these settings a change would take more than 2 minutes, the most there can be. Take fewer seconds, more steps, or a thinner ring.";
// Each part is saved by itself and must be playable with the others, so those that make a change shorter go first.
async function save() {
  if (longest(draft) > LONGEST_S) { why.textContent = TOO_LONG; why.hidden = false; return; }
  const want = copy(draft), have = copy(saved); let left = dirty();
  try {
    while (left.length) {
      const k = left.find(function (key) { const t = copy(have); t[key] = want[key]; return longest(t) <= LONGEST_S; }) || left[0];
      await change("save", { kind: "transition", name: k, value: want[k] });
      have[k] = want[k]; saved[k] = copy(want[k]); left = left.filter(function (x) { return x !== k; });
    }
    say("Saved");
  } catch (e) { why.textContent = e.message; why.hidden = false; }
  show(false);
}

// ---- the picture: the change between two looks, over and over ----
function player() {
  const box = el("div", "parts-film"), ground = el("div", "dark-ground"), cv = el("canvas", "parts-tree"), line = el("p", "note"), picks = el("div", "parts-pair");
  const from = select([], null), to = select([], null), tree = select([], null), fTree = field("On", tree); line.setAttribute("role", "status");
  const again = button("Play it again", null, function () { asked_ = true; t0 = performance.now(); });
  const row = el("div", "buttons"); row.appendChild(again);
  picks.append(field("From", from), field("To", to)); ground.appendChild(cv); box.append(ground, line, row, picks, fTree);
  let clip = null, t0 = 0, asked_ = false, url = "", timer = null, stop = null, seen_ = false, frames = [];
  function frame(t) {
    if (!clip) return null;
    let i = Math.floor((t - t0) / 1000 * clip.fps);
    if (still()) { if (!asked_ || i >= clip.n) { asked_ = false; i = Math.floor(clip.n / 2); } } else i = i % clip.n;
    i = Math.max(0, i); return frames[i] || (frames[i] = clip.data.subarray(i * clip.size, (i + 1) * clip.size));
  }
  function looks() {
    const names = kept(latest).map(function (e) { return e.name; }), all = trees(latest);
    [[from, "All Red", 0], [to, "Classic 4", 1]].forEach(function (p) {
      if (document.activeElement === p[0] || same(p[0].about, names)) return;
      const was = p[0].value; p[0].about = names;
      p[0].replaceChildren.apply(p[0], names.map(function (n) { const o = el("option", null, n); o.value = n; return o; }));
      p[0].value = names.indexOf(was) >= 0 ? was : names.indexOf(p[1]) >= 0 ? p[1] : names[Math.min(p[2], names.length - 1)] || "";
    });
    const t = all.map(function (x) { return [x.name, x.label]; });
    if (!same(tree.about, t) && document.activeElement !== tree) {
      const was = tree.value; tree.about = t; tree.replaceChildren.apply(tree, t.map(function (x) { const o = el("option", null, x[1]); o.value = x[0]; return o; }));
      if (t.some(function (x) { return x[0] === was; })) tree.value = was; else tree.selectedIndex = 0;
    }
    fTree.hidden = all.length < 2;
  }
  function address() {
    if (!from.value || !to.value || !tree.value) return "";
    const p = new URLSearchParams({ from: from.value, to: to.value, tree: tree.value, type: draft.type, seconds: draft.seconds, rings: draft.rings });
    function put(o, keys) { keys.forEach(function (k) { const v = o[k]; p.set(k, v == null ? "" : Array.isArray(v) ? JSON.stringify(v) : v); }); }
    put(draft.ring, ["color", "brightness", "thickness"]);
    put(draft.two_rings, ["between_color", "base_look", "base_own_lights", "gap", "ring_one", "ring_two"]);
    return "transition?" + p;
  }
  // Asked for a moment after the last change of a control, and only once the picture is near the screen.
  function play() {
    const a = seen_ && !rest.hidden ? address() : ""; if (a === url) return;
    url = a; clearTimeout(timer); if (stop) stop.abort();
    if (!a) return;
    if (longest(draft) > LONGEST_S) { line.textContent = TOO_LONG; return; }
    timer = setTimeout(function () { load(a); }, clip ? 350 : 0);
  }
  async function load(a) {
    stop = new AbortController(); line.textContent = clip ? line.textContent : "Drawing it…";
    try {
      const r = await fetch(a, { signal: stop.signal, cache: "no-store" });
      if (!r.ok) { const d = await r.json().catch(function () { return {}; }); throw new Error(d.error || "The change could not be drawn."); }
      const bulbs = +r.headers.get("X-Look-Bulbs"), data = new Uint8Array(await r.arrayBuffer()); if (a !== url) return;
      frames = []; clip = { fps: +r.headers.get("X-Look-FPS") || FPS, size: bulbs * 3, n: Math.floor(data.length / (bulbs * 3)), data: data };
      if (cv.about !== tree.value) { cv.about = tree.value; dropPics(ground); addSource(cv, "tree", tree.value, frame); }
      t0 = performance.now(); line.textContent = still() ? "The middle of the change. Press Play it again to see it move." : "From " + from.value + " to " + to.value + ", over and over.";
    } catch (e) { if (e.name !== "AbortError" && a === url) { line.textContent = e instanceof TypeError ? "Lamplighter is not answering. Check that it is running." : e.message; url = ""; } }
  }
  [from, to, tree].forEach(function (s) { s.addEventListener("change", play); s.addEventListener("blur", function () { setTimeout(function () { looks(); play(); }); }); });
  new IntersectionObserver(function (e) { if (e.some(function (x) { return x.isIntersecting; })) { seen_ = true; play(); } }, { rootMargin: "400px" }).observe(ground);
  return { box: box, looks: looks, play: play };
}
