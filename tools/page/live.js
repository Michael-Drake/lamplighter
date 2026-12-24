// The live page: the Light Book to look at, from files alone. book.json is what tools/page.py made of the starter set, and
// the pictures are drawn by the program's own lights.js from frames kept in files. There is nothing to play them on, so
// there are no buttons that would.
import { el, q, get, setText } from "./common.js";
import { addPic, readFrom } from "./lights.js";
import { dayCard, fillLooks, fillWords, lookRow, search, sync } from "./book-parts.js";

const WAIT_MS = 60000;
let book = null;

async function file(name) {
  const r = await fetch("data/" + name, { signal: AbortSignal.timeout(WAIT_MS) });
  if (!r.ok) throw new Error("HTTP " + r.status);
  return r;
}
// Frames are kept as gzip of the first frame and then, for each one, what changed since the one before (XOR).
async function frames(tree, look) {
  const pic = book.pictures[tree + "|" + look], bulbs = book.trees.find(function (t) { return t.name === tree; }).bulbs;
  const r = await file(pic), data = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
  for (let i = bulbs * 3; i < data.length; i++) data[i] ^= data[i - bulbs * 3];
  return { fps: book.fps, bulbs: bulbs, stream: false, ended: false, data: data };
}
readFrom({ layout: async function (tree) { return (await file("map-" + tree + ".json")).json(); }, frames: frames });

// Three trees at one time of the sample day, large.
function stage() {
  const slot = book.day.slots.find(function (s) { return s.minute === book.stage; });
  slot.trees.forEach(function (e) {
    const cv = el("canvas"), t = book.trees.find(function (x) { return x.name === e.tree; });
    addPic(cv, "tree", e.tree, e.look, e.v, e.clear_on, t.scale, true); q("stage").appendChild(cv);
  });
  setText(q("caption"), "The demo trees at " + slot.time + ": " + slot.trees.map(function (e) { return e.look; }).join(", "));
}

try {
  book = await get("data/book.json");
  const home = book.trees[0].name, scales = {}, day = book.day;
  book.trees.forEach(function (t) { scales[t.name] = t.scale; });
  stage(); fillWords(book, home);
  setText(q("day-title"), day.title); setText(q("day-about"), day.about);
  sync(q("day-list"), day.slots.map(function (s) { return { slot: s, date: day.date, scales: scales, many: true }; }), function (i) { return i.slot.minute; }, dayCard);
  fillLooks(book, { home: home }, lookRow);
  q("find").addEventListener("input", function () { search(q("find"), q("look-list"), q("found")); });
  if (location.hash) { const t = document.getElementById(location.hash.slice(1)); if (t) t.scrollIntoView({ behavior: "instant" }); }      // the page was short until now
} catch (e) {
  setText(q("status"), typeof DecompressionStream === "undefined" ? "This browser is too old to play the lights." : "The looks did not load. Reload the page to try again.");
  q("status").hidden = false; console.error(e);
}
