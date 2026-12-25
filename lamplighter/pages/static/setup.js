// From nothing to playing trees: find the strings, name them, start. The same page adds a tree later.
import { el, q, post, act, change, watch, readNow, bar, busy, field, check } from "./common.js";
import { addSource, still } from "./lights.js";
import { empty, fill, lights, linked } from "./own-lights.js";
import { taken, tickTheOnly, toTick } from "./setup-choose.js";

const LABEL_MAX = 40, TALLEST_FT = 40;       // engine/trees.py LABEL_MAX, HEIGHT_FT_MAX
const KEPT = "lamplighter-setup";            // the trees asked for in this tab, so a reload goes on where it was
const LIVE_MS = 400, BEHIND = 16, FAR = 60;  // ask for new frames this often; show them this many frames late, at most this many

let first = null;                            // whether this is the first run: known from the first `now`, then fixed
let trees = [];                              // the trees there are now
let cards = [];                              // {row, box, use, chosen, show, name, named, height} for each string that can be a tree
let starting = false;
let adding = "";                             // the name of the tree being added now
let failed = 0;                              // how many of the last Start could not be added
let mine = [];                               // what was asked for each tree added here: {label, host, height_ft}
const visit = performance.getEntriesByType("navigation")[0];
try { if (visit && visit.type === "reload") mine = JSON.parse(sessionStorage.getItem(KEPT)) || []; } catch (e) { /* no storage: only a reload is poorer */ }
function keep() { try { sessionStorage.setItem(KEPT, JSON.stringify(mine)); } catch (e) { /* the same */ } }
function treeOf(asked) { return trees.find(function (t) { return fold(t.label) === fold(asked.label); }); }
function fold(name) { return name.trim().replace(/\s+/g, " ").toLowerCase(); }

// ---------------------------------------------------------------- the strings ----
// The string's own name when a person gave it one; "Tree 1" for the name it left the factory with ("Twinkly_" and six letters or digits).
function decent(name) { return !!name && name.length <= LABEL_MAX && !/^(twinkly|tw[a-z]*\d)/i.test(name) && /\p{L}/u.test(name) && fold(name) !== "all"; }
function suggest(row) {                      // counted among the trees and the strings that are ticked
  const names = trees.map(function (t) { return fold(t.label); }).concat(taken(cards).filter(function (c) { return c.row !== row; }).map(function (c) { return fold(c.name.value); }));
  if (decent(row.name) && !names.includes(fold(row.name))) return row.name;
  let n = trees.length + 1; while (names.includes("tree " + n)) n++;
  return "Tree " + n;
}
function facts(row) { return [row.leds + " bulbs", row.model, row.host].filter(Boolean).join(" · "); }

// Which built-in lights this string's tree has, from Home Assistant's list. Without Home Assistant there is nothing to choose.
function builtInLights() {
  const pick = empty(), box = field("The tree’s built-in lights", pick, "Optional. Lamplighter turns them on and off, or changes their mode, to go with each look.");
  box.classList.add("own-lights");
  const own = { box: box, values: function () { return pick.value ? { clear_entity: pick.value } : {}; },
    news: function (list, hidden) { fill(pick, list, pick.value); box.hidden = hidden || !list.length; } };
  fill(pick, [], ""); box.hidden = true;
  return own;
}
let toChoose = [], wasLinked = null;
function tellCards() { cards.forEach(function (c) { c.own.news(toChoose, !c.use.checked); }); }
function homeAssistant(d) {                  // one plain line about it, and its lights once it is there
  const h = d.home_assistant || {}, is = linked(d);
  if (is !== wasLinked) { wasLinked = is; if (is) lights(true).then(function (list) { toChoose = list; tellCards(); }); else { toChoose = []; tellCards(); } }
  q("home").hidden = false; q("home-link").hidden = is || !!h.addon;
  put(q("home-said"), is ? (h.state === "starting" || h.state === "ok" ? "Home Assistant is connected. Controls for your trees appear there by themselves." : h.said)
    : h.state === "none" ? "Using Home Assistant? It is optional: connect it to have controls for your trees there, and to use the trees’ built-in lights." : h.said);
}

function card(row, open) {
  const box = el("section", "panel string"), use = check("", false), fields = el("div", "string-fields"); fields.hidden = true;
  const c = { row: row, box: box, use: use.input, own: builtInLights(), why: el("p", "bad") };
  use.lastChild.append(el("b", null, row.name || "A Twinkly string"), el("span", "note", facts(row)));
  use.input.setAttribute("aria-label", "Use the string " + (row.name || row.host));
  c.name = el("input"); c.name.type = "text"; c.name.maxLength = LABEL_MAX; c.name.autocomplete = "off";
  c.height = el("input"); c.height.type = "number"; c.height.min = 1; c.height.max = TALLEST_FT; c.height.step = "any"; c.height.inputMode = "decimal";
  c.why.setAttribute("role", "alert"); c.why.hidden = true;
  fields.append(field("Name", c.name), field("Height in feet", c.height));
  c.height.setAttribute("aria-describedby", "height-note");
  box.append(use, fields);
  box.appendChild(c.own.box);
  if ((row.notes || []).length) {
    const d = el("details"); d.open = open; d.appendChild(el("summary", null, "Good to know"));
    row.notes.forEach(function (n) { d.appendChild(el("p", "note", n)); }); box.appendChild(d);
  }
  box.appendChild(c.why);
  c.show = function () {
    if (fields.hidden && use.input.checked && !c.named) c.name.value = suggest(c.row);
    fields.hidden = !use.input.checked; c.own.news(toChoose, fields.hidden);
  };
  use.input.onchange = function () { c.chosen = true; c.show(); fail(c, ""); ready(); };
  c.name.oninput = c.height.oninput = function () { c.chosen = true; c.named = c.named || this === c.name; fail(c, ""); };
  c.own.box.addEventListener("change", function () { c.chosen = true; });
  c.show(); return c;
}
function choose(c) { c.chosen = c.use.checked = true; c.show(); }
function fail(c, words) { c.why.textContent = words; c.why.hidden = !words; }

let silent = [];                             // {row, box}: strings that answered but could not be read
function broken(row) {
  const box = el("section", "panel string"), b = el("button", null, "Try again"), line = el("div", "buttons"); b.type = "button";
  const s = { row: row, box: box };
  b.setAttribute("aria-label", "Try the string at " + row.host + " again"); line.appendChild(b);
  box.append(el("h3", null, "A string at " + row.host), el("p", "bad", row.problem), line);
  b.onclick = function () { busy(b, async function () { take(await post("strings/look", { host: row.host })); }); };
  return s;
}

// What a search or an address brought: new strings get a card, those with one keep it and what was typed in it.
function take(found) {
  const got = { added: [], trees: [], problems: [] };
  found.strings.forEach(function (row) {
    silent = silent.filter(function (s) { if (s.row.host !== row.host) return true; s.box.remove(); return false; });
    if (row.problem) { const s = broken(row); silent.push(s); q("strings").appendChild(s.box); got.problems.push(row); return; }
    const have = cards.find(function (c) { return c.row.id && row.id ? c.row.id === row.id : c.row.host === row.host; });
    if (row.tree) { got.trees.push(row); if (have && !starting) drop(have); return; }
    if (have) { have.row = row; got.added.push(have); return; }
    const c = card(row, found.strings.length <= 2); cards.push(c); got.added.push(c);
    q("strings").insertBefore(c.box, silent.length ? silent[0].box : null);
  });
  if (!starting) { tickTheOnly(cards, silent.length); cards.forEach(function (c) { c.show(); }); }
  ready(); return got;
}
function drop(c) { cards = cards.filter(function (o) { return o !== c; }); c.box.remove(); }
function ready() {
  const n = taken(cards).length;
  q("start").hidden = !cards.length; q("height-note").hidden = !n;
  q("start").disabled = !n && !starting;
  // with strings to start, the address is the lesser way and comes last; without, it is the main thing
  const form = q("typed"), late = cards.length > 0;
  if (late !== (form.previousElementSibling === q("go"))) { if (late) q("go").after(form); else q("strings").after(form); }
}

let searching = false;
async function search() {
  if (searching) return;
  searching = true; q("again").hidden = true; q("search").textContent = "Looking for your light strings…";
  try {
    const found = await post("strings/find", {}), got = take(found);
    const old = got.trees.map(function (r) { return r.tree; });
    let words = !found.strings.length ? found.said || "No string answered."
      : got.added.length ? (got.added.length === 1 ? "Found one string." : "Found " + got.added.length + " strings.")
      : got.problems.length ? "A string answered, but it could not be read." : "Every string that answered is a tree already.";
    if (got.added.length) words = [words, toTick(cards, silent.length)].filter(Boolean).join(" ");
    if (old.length && got.added.length) words += " Already a tree: " + old.join(", ") + ".";
    if (!found.strings.length && canFind) words += " If Lamplighter runs in a container, searching often cannot work there; typing the address does.";
    q("search").textContent = words;
    if (!cards.length) q("address-label").textContent = "Type your string’s address";
  } catch (e) { q("search").textContent = e.message; }
  q("typed").hidden = q("before").hidden = false;            // not before: they would move when the strings come in
  searching = false; q("again").hidden = canFind === false;
}
let canFind = null;

// An address typed by hand. True when it brought a string that can be a tree.
function wrong(words) { const p = q("address-why"); p.textContent = words; p.hidden = !words; if (words) q("address").setAttribute("aria-invalid", "true"); else q("address").removeAttribute("aria-invalid"); }
async function lookThere() {
  const box = q("address"), typed = box.value.trim();
  wrong("");
  if (!typed) { wrong("Type the string’s address, like 192.0.2.10."); box.focus(); return false; }
  try {
    const found = await post("strings/look", { host: typed }), row = found.strings[0];
    if (!row) throw new Error("Nothing answered at " + typed + ".");
    if (row.problem) throw new Error(row.problem);
    if (row.tree) throw new Error("That string is already the tree “" + row.tree + "”.");
    const c = take(found).added[0];
    choose(c); ready();
    q("search").textContent = toTick(cards, silent.length);      // "No string answered" is not so any more
    box.value = ""; q("address-label").textContent = "Another one? Type its address";
    c.name.focus({ preventScroll: true }); c.box.scrollIntoView({ block: "nearest" });
    return true;
  } catch (e) { wrong(e.message); box.focus(); return false; }
}
q("typed").onsubmit = function (e) { e.preventDefault(); busy(q("look"), lookThere); };
q("again").onclick = search;

// ---------------------------------------------------------------- start ----
function checked(list) {                     // the first thing wrong with what was typed gets the focus
  const names = trees.map(function (t) { return fold(t.label); });
  let bad = null;
  list.forEach(function (c) {
    const name = fold(c.name.value), ft = c.height.value; let words = "", at = c.name;
    if (!name) words = "Give this tree a name.";
    else if (names.includes(name)) words = "Another tree has this name. Give this one its own.";
    else if (c.height.validity.badInput || (ft !== "" && !(+ft >= 1 && +ft <= TALLEST_FT))) { words = "The height is a number of feet from 1 to " + TALLEST_FT + ", or empty."; at = c.height; }
    names.push(name); fail(c, words);
    if (words && !bad) bad = at;
  });
  if (bad) bad.focus();
  return !bad;
}
async function start() {
  if (starting) return;
  if (q("address").value.trim()) { await lookThere(); return; }      // an address still in its box is meant too: show what is there first
  const list = taken(cards);
  if (!list.length || !checked(list)) return;
  await addAll(list.map(function (c) {
    const ft = c.height.value;
    return Object.assign({ label: c.name.value.trim().replace(/\s+/g, " "), host: c.row.host }, ft === "" ? {} : { height_ft: +ft }, c.own.values());
  }));
}
// Add the trees, one after the other so they keep the order of the page. One that fails does not stop the rest.
async function addAll(list) {
  const why = [];
  starting = true; failed = 0;
  list.forEach(function (a) { if (!mine.some(function (m) { return fold(m.label) === fold(a.label); })) mine.push(a); }); keep();
  show(); q("playing").scrollIntoView({ block: "start" });
  await ourZone();
  for (const a of list) {
    adding = a.label; q("starting").textContent = "Adding " + a.label + "…"; show();
    try { await add(a); const c = cardAt(a.host); if (c) drop(c); }
    catch (e) { why.push([a, e.message]); mine = mine.filter(function (m) { return m.label !== a.label; }); keep(); }
  }
  adding = ""; q("starting").textContent = "";
  if (why.some(function (w) { return !cardAt(w[0].host); })) await search();       // begun before a reload: its card is gone
  why.forEach(function (w) { const c = cardAt(w[0].host); if (c) { choose(c); c.named = true; c.name.value = w[0].label; if (w[0].height_ft) c.height.value = w[0].height_ft; fail(c, w[1]); } });
  starting = false; failed = why.length;
  if (failed) {
    q("start").textContent = "Try again"; q("choose").hidden = false;
    q("choose-title").textContent = failed === 1 ? "One string could not be added" : failed + " strings could not be added";
  } else { cards.slice().forEach(drop); silent.forEach(function (s) { s.box.remove(); }); silent = []; }
  ready(); show();
  if (failed) q("choose").scrollIntoView({ block: "start" }); else q("playing-title").focus({ preventScroll: true });
}
// A container does not know what time it is at home, so the schedule would be hours off. This device does.
async function ourZone() {
  if (!latest || latest.zone_known !== false) return;
  try { await change("zone-found", { zone: Intl.DateTimeFormat().resolvedOptions().timeZone }); }
  catch (e) { /* it can be chosen under Settings */ }
}
function cardAt(host) { return cards.find(function (c) { return c.row.host === host; }); }
async function add(asked) {
  try { await change("tree-add", asked); }
  catch (e) { await readNow(); if (!treeOf(asked)) throw e; }        // the answer was lost, or it was added just before a reload
}
q("start").onclick = function () { busy(q("start"), start); };
q("another").onclick = function () { mine = []; keep(); location.reload(); };

// ---------------------------------------------------------------- how the new trees are doing ----
const tiles = {};                            // tree name -> what shows it
let latest = null, since = 0;
function tile(t) {
  const box = el("section", "lit"), cv = el("canvas", "dark-ground"), said = el("p", "now-playing"), lights = el("p", "note"), on = el("button", null, "Turn it on now");
  on.type = "button"; on.hidden = true; on.onclick = function () { busy(on, function () { return act(t.name, "on"); }); };
  const more = { clearOn: false, scale: 1 }, name = el("h3", null, t.label);
  box.append(cv, name, said, lights, on); addSource(cv, "tree", t.name, function (now) { return frame(t.name, now); }, more);
  return { box: box, name: name, said: said, lights: lights, on: on, more: more, played: false };
}
function put(node, text) { if (node.textContent !== text) node.textContent = text; }

function show() {
  const list = trees.filter(function (t) { return mine.some(function (m) { return treeOf(m) === t; }); });
  if (!latest || (!list.length && !starting)) { q("playing").hidden = true; return; }
  const begun = q("playing").hidden;
  q("playing").hidden = false;
  if (begun) { since = performance.now(); if (!asking) live(); }
  if (!starting && !cards.length && !silent.length) { q("choose").hidden = true; put(q("intro"), "Light shows for your Christmas trees, fresh every day."); }
  let settled = !starting, lit = 0;
  list.forEach(function (t) {
    const s = tiles[t.name] || (tiles[t.name] = tile(t));
    if (!s.box.parentElement) q("stage").appendChild(s.box);
    s.more.clearOn = t.clear_on; s.more.scale = t.scale;
    const off = t.state === "off" || (!t.on && !t.problem && t.state !== "waiting");
    const plays = !off && !!t.look && !!(lives[t.name] && lives[t.name].frames.length);
    put(s.name, t.label);
    put(s.said, t.problem ? t.problem : off ? "Off at this hour, by the schedule. It comes on by itself." : plays ? "Playing " + t.look : t.look ? "Starting " + t.look + "…" : "Getting its first look ready…");
    put(s.lights, t.built_in || ""); s.lights.hidden = !t.built_in;
    s.said.className = "now-playing" + (t.problem ? " bad" : "");
    s.on.hidden = !(off && !t.problem);
    if (plays) lit++;
    if (!plays && !off && !t.problem) settled = false;
  });
  put(q("playing-title"), lit && lit === list.length && !starting ? (lit === 1 ? "Your tree is on" : "Your trees are on") : lit ? "Your lights are coming on" : settled ? (list.length === 1 ? "Your tree is added" : "Your trees are added") : "Starting your lights");
  put(q("making"), adding ? "Adding " + adding + "…" : latest.making ? "Your day is being made: a schedule of looks for each tree. The first time takes a little while." :
    settled ? "Lamplighter changes the looks through the day by itself." : "The first look is on its way.");
  // the way on, once something plays; never held back for long by a string that does not
  if (lit || settled || performance.now() - since > 30000) q("onward").hidden = false;
}

// The frames each tree shows, as they come: the same ones the strings get, a moment later.
const lives = {};                            // tree name -> {frames: [[tick, bytes]], shown, look}
let asking = false, tick = null, fps = 20, zero = 0;         // zero: when tick 0 is shown on this page
async function live() {
  asking = true;
  const names = Object.keys(tiles).length ? Object.keys(tiles) : trees.map(function (t) { return t.name; });
  try {
    if (!document.hidden && names.length) {
      const r = await fetch("live?" + (tick == null ? "" : "after=" + tick + "&") + "trees=" + names.map(encodeURIComponent).join(","), { cache: "no-store" });
      if (r.ok) read(await r.arrayBuffer());
    }
  } catch (e) { tick = null; }               // the line at the top says that Lamplighter does not answer
  setTimeout(live, LIVE_MS);
}
function read(buf) {
  const size = new DataView(buf).getUint32(0), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, size)));
  let at = 4 + size; const now = performance.now();
  if (tick == null || head.tick < tick) { Object.keys(lives).forEach(function (n) { delete lives[n]; }); zero = 0; }
  fps = head.fps || 20; tick = head.tick;
  head.trees.forEach(function (t) {
    const s = lives[t.name] || (lives[t.name] = { frames: [], shown: null });
    const had = s.frames.length ? s.frames[s.frames.length - 1][0] : -1;
    if (!t.ticks.length && tick - had > fps) s.frames = [];                    // off
    t.ticks.forEach(function (k) { if (k > had) s.frames.push([k, new Uint8Array(buf, at, t.leds * 3)]); at += t.leds * 3; });
    if (s.frames.length > 10 * FAR) s.frames.splice(0, s.frames.length - 10 * FAR);
  });
  const late = tick - (now - zero) / 1000 * fps;
  if (!zero || late < 0 || late > FAR) zero = now - (tick - BEHIND) / fps * 1000;
}
function frame(name, now) {
  const s = lives[name]; if (!s || !s.frames.length) return null;
  const look = (trees.find(function (t) { return t.name === name; }) || {}).look;
  if (still() && s.shown && s.look === look) return s.shown;          // less motion: one picture for each look
  const want = (now - zero) / 1000 * fps;
  while (s.frames.length > 1 && s.frames[1][0] <= want) s.frames.shift();
  s.look = look; return (s.shown = s.frames[0][1]);
}

// ---------------------------------------------------------------- begin ----
let begun = false;
bar("setup");
watch(function (d) {
  latest = d; trees = d.trees;
  if (first === null) {
    first = d.setup;
    if (first) document.querySelector("nav.bar").hidden = true;       // nowhere to go yet
    else if (!mine.length) { q("title").textContent = "Add a tree"; q("intro").textContent = "Lamplighter looks for strings that are not trees yet."; document.title = "Add a tree · Lamplighter"; }
  }
  canFind = d.finding;
  homeAssistant(d);
  if (!begun) { begun = true; begin(); }
  show();
});
function begin() {
  const left = mine.filter(function (m) { return !treeOf(m); });
  if (mine.length) q("choose").hidden = true;                         // loaded again after Start: go on, and show how they are doing
  if (left.length) { addAll(left); return; }
  if (mine.length) return;
  search();
}
