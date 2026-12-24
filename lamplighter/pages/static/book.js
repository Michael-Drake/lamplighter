// The Light Book. Its contents are book.json, asked for again when `now` says a setting or the day changed; every picture
// plays a look's real frames (lights.js). A row or card whose contents did not change is never made again.
import { el, q, get, act, post, readNow, watch, bar, busy, sheet, setText } from "./common.js";
import { opensAt, forget } from "./lights.js";
import * as parts from "./book-parts.js";
import { listOf, setOff, playing, changingTo, stateOf, treeButtons, treeWords, openTree } from "./tree.js";

const FEW = 4;                            // up to this many trees, each has its own button everywhere
const AGAIN_MS = 60000;                   // the book is read again this often even when nothing seems to have changed
const WORDS = { now_heading: "On the trees now", fig_now: "On now" };

let book = null, words = WORDS, trees = [], byName = {}, home = "";
let cards = [], figs = [], dayLines = [];  // what fillNow keeps up to date; each has the node it belongs to
let clock = null;                         // the trees' own {date, minute} as last read, and when

// ---- playing a look ----
function label(name) { return byName[name] ? byName[name].label : name; }
function on(look) { return trees.filter(function (t) { return t.look === look && !changingTo(t); }); }
function coming(look) { return trees.filter(function (t) { return changingTo(t) === look; }); }
function labels(list) { return list.length > FEW && list.length === trees.length ? "all trees" : listOf(list.map(function (t) { return t.label; })); }

// `action` on every tree of `names` at once; what failed is said tree by tree.
async function each(names, action, more) {
  if (names.length === 1) return act(names[0], action, more);
  const got = await Promise.allSettled(names.map(function (n) { return post("tree/" + encodeURIComponent(n) + "/" + action, more); }));
  await readNow();
  const bad = names.filter(function (n, i) { return got[i].status === "rejected"; });
  if (bad.length === names.length) throw got[0].reason;
  if (bad.length) throw new Error(listOf(bad.map(label)) + ": " + got.find(function (g) { return g.status === "rejected"; }).reason.message);
}
function playButton(look, name, text) {
  const b = el("button", null, text); b.type = "button"; b.dataset.tree = name;
  b.setAttribute("aria-label", "Play " + look + " on " + (name ? text : "all trees"));
  b.onclick = function () { busy(b, function () { return each(name ? [name] : trees.map(function (t) { return t.name; }), "pick", { look: look }); }); };
  return b;
}
function markButton(b, look) {
  const mine = b.dataset.tree ? trees.filter(function (t) { return t.name === b.dataset.tree; }) : trees;
  b.setAttribute("aria-pressed", mine.length && mine.every(function (t) { return (t.wanted || t.look) === look; }) ? "true" : "false");
}
// "Playing on Fir", with Hold beside it: the line a look's row and its sheet both have.
function playingLine(look) {
  const box = el("div", "playing"), text = el("p", "nowline"), hold = el("button", null, "Hold"); hold.type = "button"; box.append(text, hold);
  const mine = function () { return on(look).concat(coming(look)); };
  hold.onclick = function () {
    busy(hold, function () {
      const held = mine().every(function (t) { return t.state === "held"; });
      return each(mine().map(function (t) { return t.name; }), held ? "program" : "hold", held ? {} : { look: look });
    });
  };
  function update() {
    const here = on(look), soon = coming(look), all = here.concat(soon), out = [];
    const held = here.filter(function (t) { return t.state === "held"; }), free = here.filter(function (t) { return t.state !== "held"; });
    if (free.length) out.push("Playing on " + labels(free));
    if (held.length) out.push("Held on " + labels(held));
    if (soon.length) out.push("Coming up on " + labels(soon) + "…");
    setText(text, out.join(" · ")); box.hidden = !all.length;
    const pressed = all.length > 0 && all.every(function (t) { return t.state === "held"; });
    hold.setAttribute("aria-pressed", pressed ? "true" : "false");
    hold.setAttribute("aria-label", pressed ? "Hold " + look + ". Press to go back to the schedule" : "Hold " + look + " on " + labels(all));
    return here.length > 0;
  }
  return { box: box, update: update };
}
function playSheet(look) {
  const d = sheet("Play " + look), list = el("div", "pick"), line = playingLine(look), done = el("button", null, "Done"), rows = [];
  d.classList.add("playsheet"); done.type = "button"; done.onclick = function () { d.close(); };
  [{ name: "", label: "All trees" }].concat(trees).forEach(function (t) {
    const b = playButton(look, t.name, t.label), small = el("small"); b.appendChild(small); list.appendChild(b); rows.push({ b: b, small: small, name: t.name });
  });
  d.append(line.box, list, done);
  const end = watch(function () {
    line.update();
    rows.forEach(function (r) { markButton(r.b, look); const t = byName[r.name]; setText(r.small, t ? changingTo(t) ? "Changing…" : playing(t) : ""); if (r.name) setOff(r.b, !t); });
  });
  d.addEventListener("close", end); d.showModal();
}
function playPart(look, row) {
  const p = el("div", "play"), bs = el("div", "buttons"), line = playingLine(look), buttons = [];
  if (trees.length && trees.length <= FEW) {
    bs.appendChild(el("span", "note", "Play on"));
    trees.forEach(function (t) { buttons.push(playButton(look, t.name, t.label)); });
    if (trees.length > 1) buttons.push(playButton(look, "", "All trees"));
    buttons.forEach(function (b) { bs.appendChild(b); });
  } else if (trees.length) {
    const b = el("button", null, "Play on…"); b.type = "button"; b.setAttribute("aria-haspopup", "dialog"); b.setAttribute("aria-label", "Play " + look + " on…");
    b.onclick = function () { playSheet(look); }; bs.appendChild(b);
  }
  const a = el("a", "change", "Change"); a.href = "look?name=" + encodeURIComponent(look); a.setAttribute("aria-label", "Change " + look);
  bs.appendChild(a); p.appendChild(bs); if (trees.length) p.appendChild(line.box); row.appendChild(p); row.classList.add("plays");
  cards.push({ look: look, row: row, buttons: buttons, line: line });
}

// ---- the rows and cards, with what plays them ----
const sync = parts.sync;
function lookRow(item) { const r = parts.lookRow(item); playPart(item.look.name, r); return r; }
function dayCard(item) { const card = parts.dayCard(item); figs = figs.concat(card.figs); return card; }
function find() { parts.search(q("find"), q("look-list"), q("found")); }
function dayPart(one) {
  const sec = el("div", "oneday"), about = el("p", "note"), line = el("p", "nowline daynow"), day = el("div", "day"), ul = el("ul", "problems note");
  sec.append(el("h3"), about, line, day, ul); line.hidden = true;
  sec.fill = function (d) {
    setText(sec.firstChild, d.title); setText(about, d.about); ul.textContent = ""; ul.hidden = !d.problems.length;
    d.problems.forEach(function (p) { ul.appendChild(el("li", null, p)); });
    day.classList.toggle("many", trees.length > FEW);
    const scales = {}; book.trees.forEach(function (t) { scales[t.name] = t.scale; });
    sync(day, d.slots.map(function (s) { return { slot: s, date: d.date, scales: scales, many: trees.length > 1 }; }), function (i) { return d.date + i.slot.minute; }, dayCard);
  };
  dayLines.push(line); return sec;
}

// ---- what each tree plays now ----
function nowRow(item) {
  const t = byName[item.name], r = el("div", "tree1"), who = el("div", "who", t.label), what = el("div", "what"), name = el("span"), state = el("small");
  r.setAttribute("role", "group"); r.setAttribute("aria-label", t.label);
  if (t.height_ft) who.append(" ", el("small", null, t.height_ft + " ft"));
  what.append(name, state); r.append(who, what);
  let parts = [treeWords(t)];
  if (item.few) { const b = treeButtons(t); r.appendChild(b.box); parts.push(b); }
  else {
    const bs = el("div", "buttons"), b = el("button", null, "Open"); b.type = "button"; b.setAttribute("aria-label", "Open " + t.label); b.setAttribute("aria-haspopup", "dialog");
    b.onclick = function () { openTree(byName[item.name]); }; bs.appendChild(b); r.appendChild(bs);
  }
  r.appendChild(parts[0].box);
  r.update = function (d) { setText(name, playing(d)); setText(state, stateOf(d)); parts.forEach(function (p) { p.update(d); }); };
  return r;
}
// The pictures playing right now, one per tree at most: its picture in the slot the clock is in, or, while the tree is
// still changing over to that slot, its picture in the slot before. A look picked by hand that the slot does not have
// marks nothing in the day; its own row is marked.
function playingFigs() {
  if (!clock) return [];
  const minute = clock.minute + (Date.now() - clock.at) / 60000, out = [];
  trees.forEach(function (t) {
    const past = figs.filter(function (f) { return f.tree === t.name && f.date === clock.date && f.minute <= minute; }).sort(function (a, b) { return a.minute - b.minute; });
    const cur = past[past.length - 1], was = past[past.length - 2];
    if (!t.look || !cur) return;
    if (cur.look === t.look) out.push(cur);
    else if (was && was.look === t.look && t.state === "schedule" && t.wanted !== t.look) out.push(was);
  });
  return out;
}
function fillNow() {
  sync(q("now-trees"), trees.map(function (t) { return { name: t.name, label: t.label, ft: t.height_ft, few: trees.length <= FEW }; }), function (i) { return i.name; }, nowRow);
  q("now-trees").classList.toggle("many", trees.length > FEW);
  trees.forEach(function (t) { q("now-trees").kept.get(t.name).node.update(t); });
  cards.forEach(function (c) { c.row.classList.toggle("onnow", c.line.update()); c.buttons.forEach(function (b) { markButton(b, c.look); }); });
  dayLines.forEach(function (p) {
    p.hidden = !trees.length || trees.length > FEW;
    if (!p.hidden) setText(p, words.now_heading + ": " + trees.map(function (t) { return t.label + " " + playing(t); }).join(" · "));
  });
  const live = playingFigs();
  figs.forEach(function (f) { const yes = live.indexOf(f) >= 0; f.fig.classList.toggle("onnow", yes); setText(f.line, yes ? words.fig_now : ""); });
}

// The page keeps still while lines above the one being read come and go.
function keepStill(change) {
  let at = null, top = 0;
  if (scrollY > 0) for (const n of document.querySelectorAll(".tree1, .slot, .ways > div, .row, .group")) {
    const b = n.getBoundingClientRect(); if (b.height && b.bottom > 0) { at = n; top = b.top; break; }
  }
  change();
  if (at && at.isConnected && top < innerHeight) { const moved = at.getBoundingClientRect().top - top; if (Math.abs(moved) >= 1) scrollBy(0, moved); }
}

// ---- the book ----
function render() {
  const B = book, about = trees.map(function (t) { return [t.name, t.label]; });       // a row's buttons are these
  words = Object.assign({}, WORDS, B.words); home = B.trees.length ? B.trees[0].name : "";
  const opens = function (name, x) { opensAt(name, x.start); };
  B.day.days.forEach(function (one) { one.slots.forEach(function (s) { (s.trees || []).forEach(function (e) { opens(e.look, e); }); }); });
  B.styles.rows.forEach(function (s) { opens(s.look, s); });
  B.saved.groups.forEach(function (g) { g.looks.forEach(function (lk) { opens(lk.name, lk); }); });
  B.drafts.looks.forEach(function (lk) { opens(lk.name, lk); });

  document.title = B.title; setText(q("title"), B.title); parts.fillWords(B, home); setText(q("now-h"), words.now_heading);
  sync(q("day-list"), trees.length ? B.day.days.map(function (d) { return { date: d.date }; }) : [], function (d) { return d.date; }, dayPart);
  if (trees.length) B.day.days.forEach(function (d) { q("day-list").kept.get(d.date).node.fill(d); });

  parts.fillLooks(B, { trees: about, home: home }, lookRow);

  setText(q("drafts-h"), B.drafts.heading); setText(q("drafts-sub"), B.drafts.sub);
  sync(q("draft-list"), B.drafts.looks.map(function (lk) { return { look: lk, trees: about, home: home }; }), function (i) { return i.look.name; }, lookRow);
  q("draft-list").hidden = !B.drafts.looks.length;
  const errors = q("draft-errors"); errors.textContent = "";
  (B.drafts.looks.length ? [] : [B.drafts.none]).concat(B.drafts.errors).forEach(function (x) { errors.appendChild(el("li", null, x)); });

  const here = function (x) { return (x.row || x.fig || x).isConnected; };
  cards = cards.filter(here); figs = figs.filter(here); dayLines = dayLines.filter(here);
  q("jumps").hidden = false; find(); fillNow();
}

let shown = "", readAt = -Infinity, reading = false, was = "";
async function readBook(sig) {
  if (reading) return;
  reading = true;
  try {
    const B = await get("book.json"), text = JSON.stringify([B, trees.map(function (t) { return [t.name, t.label]; })]), first = !book;
    was = sig; readAt = performance.now(); setText(q("status"), "");
    if (text !== shown) { shown = text; book = B; keepStill(render); }
    if (first && location.hash) { const t = document.getElementById(location.hash.slice(1)); if (t) t.scrollIntoView(); }   // book#looks: once the book is drawn
  } catch (e) {
    if (!book) setText(q("status"), "The book could not be read: " + e.message);
    readAt = performance.now() - AGAIN_MS + 5000;           // sooner than usual
  }
  reading = false;
}

bar("book");
q("find").addEventListener("input", find);
watch(function (d) {
  const before = byName;
  trees = d.trees; byName = {}; trees.forEach(function (t) { byName[t.name] = t; });
  trees.forEach(function (t) { const b = before[t.name]; if (b && (b.leds !== t.leds || b.address !== t.address)) forget(t.name); });
  if (d.clock) clock = { date: d.clock.date, minute: d.clock.minute, at: Date.now() };
  q("now").hidden = !trees.length; q("jumps").firstElementChild.hidden = !trees.length; q("no-trees").hidden = !d.setup; q("making").hidden = !d.making || !!d.setup;
  sync(q("now-problems"), d.problems || [], function (p) { return p; }, function (p) { return el("li", null, p); });
  q("now-problems").hidden = !(d.problems || []).length;
  if (book) keepStill(fillNow);
  const sig = [d.version, d.clock && d.clock.date, d.making].join("|");
  if (sig !== was || performance.now() - readAt > AGAIN_MS) readBook(sig);
});
