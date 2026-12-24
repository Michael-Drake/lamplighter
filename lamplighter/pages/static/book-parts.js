// What the Light Book is made of: its rows, its day's cards and its search. None of it plays or changes anything, so the
// read-only page (tools/page/) is made of the same.
import { el, q, setText } from "./common.js";
import { addPic, dropPics, swatchBox } from "./lights.js";

// ---- lists that keep what did not change ----
// Makes `box` hold one node for each item, in order: the node it had when the item is the same, else build(item).
export function sync(box, items, key, build) {
  const had = box.kept || new Map(), kept = new Map();
  items.forEach(function (item) {
    const k = key(item), sig = JSON.stringify(item), old = had.get(k), same = old && old.sig === sig;
    if (same) had.delete(k);
    kept.set(k, { sig: sig, node: same ? old.node : build(item) });
  });
  const hand = document.activeElement, lost = [];             // a control being used that is made again is given the focus back
  had.forEach(function (o, k) { if (o.node.contains(hand) && kept.has(k)) lost.push(kept.get(k).node); dropPics(o.node); o.node.remove(); });
  let at = box.firstChild;
  kept.forEach(function (o) { if (at === o.node) at = at.nextSibling; else box.insertBefore(o.node, at); });
  lost.forEach(function (n) {
    const like = Array.from(n.querySelectorAll("button, a")).find(function (b) { return b.getAttribute("aria-label") === hand.getAttribute("aria-label"); });
    if (like) like.focus({ preventScroll: true });
  });
  box.kept = kept;
}
export function emph(p, text) {                  // *word* -> <b>word</b>, the rest as text
  p.textContent = "";
  (text || "").split(/(\*[^*]+\*)/).forEach(function (part) { p.append(/^\*[^*]+\*$/.test(part) ? el("b", null, part.slice(1, -1)) : part); });
}

// ---- the rows ----
function row(x, home) {                   // {name, small, look, v, clear, number, swatches}, its pictures on the tree `home`
  const r = el("div", "row"), n = el("div", "name"), h = el("h4"), d = el("div", "desc"), tv = el("canvas", "tree dark-ground"), cv = el("canvas", "strip");
  if (x.number != null) h.appendChild(el("span", "num", String(x.number)));   // the look's number, which the search finds too
  h.append(x.name); n.append(h, el("small", null, x.small));
  if (x.swatches && x.look) n.appendChild(swatchBox(home, x.look, x.v));
  r.append(n, d, tv, cv);
  addPic(tv, "tree", home, x.look, x.v, x.clear); addPic(cv, "strip", home, x.look, x.v, false);
  r.desc = d; return r;
}
// {look: a look of book.json, group, home}
export function lookRow(item) {
  const lk = item.look, r = row({ name: lk.name, small: lk.style, look: lk.name, v: lk.v, clear: lk.clear_on, number: lk.number, swatches: true }, item.home), m = el("div", "meta");
  m.appendChild(el("span", "pill" + (lk.clear === "on" ? " on" : ""), lk.pill));
  if (lk.note) m.appendChild(el("span", "note", lk.note));
  r.desc.appendChild(m);
  r.words = [lk.name, lk.style, lk.note || "", item.group || ""].join(" ").toLowerCase(); r.called = lk.name.toLowerCase().split(" "); r.number = lk.number;
  return r;
}
// {style, home}
export function styleRow(item) {
  const s = item.style, r = row({ name: s.name, small: s.settings, look: s.look, v: s.v, clear: s.clear_on }, item.home), b = el("span", "say", "In words: ");
  b.appendChild(el("b", null, s.say)); r.desc.append(s.does, b);
  return r;
}

// ---- the day ----
// {slot, date, scales: {tree: its height beside the tallest's}, many: more than one tree}. The card's `figs` are its pictures.
export function dayCard(item) {
  const s = item.slot, card = el("div", "slot" + (s.trees ? "" : " dark")); card.figs = []; card.appendChild(el("h4", "time", s.time));
  if (!s.trees) { card.appendChild(el("div", "note", item.many ? "All trees off for the night." : "The tree is off for the night.")); return card; }
  const pair = el("div", "pair");
  s.trees.forEach(function (e) {
    const f = el("figure"), bx = el("div", "box dark-ground"), cap = el("figcaption"), line = el("div", "nowline");
    if (e.look) { const tv = el("canvas", "tree"); bx.appendChild(tv); addPic(tv, "tree", e.tree, e.look, e.v, e.clear_on, item.scales[e.tree]); }
    cap.appendChild(el("span", "who", e.who));
    if (e.look && e.number != null) cap.appendChild(el("span", "num", String(e.number)));
    cap.append(e.look || "Off", el("small", null, e.own || "")); f.append(bx, cap);
    if (e.look) { f.appendChild(line); card.figs.push({ fig: f, line: line, tree: e.tree, look: e.look, date: item.date, minute: s.minute }); }
    pair.appendChild(f);
  });
  card.appendChild(pair); return card;
}

// ---- the search ----
// Shows of `list` only the rows that fit the words, and says how many in `found`.
export function search(input, list, found) {
  const want = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  let n = 0, group = null, some = false;
  const close = function () { if (group) group.hidden = !some; };
  Array.from(list.children).forEach(function (r) {
    if (r.classList.contains("group")) { close(); group = r; some = false; return; }
    const yes = want.every(function (w) { return /^\d+$/.test(w) ? String(r.number).startsWith(w) || r.called.indexOf(w) >= 0 : r.words.indexOf(w) >= 0; });
    r.hidden = !yes; if (yes) { some = true; n++; }
  });
  close(); list.hidden = !n;
  setText(found, !want.length ? "" : n === 0 ? "No saved look has that name, number or style." : n === 1 ? "1 look" : n + " looks");
}

// ---- the words around them, which every book has ----
export function fillWords(B, home) {
  emph(q("intro"), B.intro);
  setText(q("day-h"), B.day.heading); setText(q("day-sub"), B.day.sub);
  setText(q("styles-h"), B.styles.heading); setText(q("styles-sub"), B.styles.sub);
  sync(q("style-list"), B.styles.rows.map(function (s) { return { style: s, home: home }; }), function (i) { return i.style.name; }, styleRow);
  setText(q("combine-h"), B.combine.heading || "Ways to combine");
  sync(q("ways"), B.combine.ways || [], function (w) { return w.name; }, function (w) { const d = el("div"); d.append(el("b", null, w.name), el("span", "note", w.text)); return d; });
  setText(q("saved-h"), B.saved.heading); setText(q("saved-sub"), B.saved.sub); setText(q("tried"), B.saved.tried);
}
// The saved looks under the names of their groups. `more` goes into each look's item, build(item) makes its row.
export function fillLooks(B, more, build) {
  const items = [];
  B.saved.groups.forEach(function (g) { items.push({ group: g.name, head: true }); g.looks.forEach(function (lk) { items.push(Object.assign({ look: lk, group: g.name }, more)); }); });
  sync(q("look-list"), items, function (i) { return i.head ? "group " + i.group : "look " + i.look.name; }, function (i) { return i.head ? el("h3", "group", i.group) : build(i); });
}
