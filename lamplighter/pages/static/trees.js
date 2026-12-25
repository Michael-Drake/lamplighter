// The trees on screen: every tree as it stands, showing what its lights really show now. The server gives the frames it
// sent (`live`) about once a second; they are played a moment late, so the picture moves evenly between two answers.
import { el, q, act, watch, bar, busy, setText, now as last } from "./common.js";
import { addSource, dropPics, forget, onScreen, still } from "./lights.js";
import { named, setOff, playing, stateOf, onSchedule, openTree } from "./tree.js";

const ASK_MS = 1000, STILL_MS = 3000;     // between two questions; and when the person asked for less motion
const BEHIND_S = 1.5;                     // how far behind the lights the picture plays
const JUMP_S = 2;                         // further off than this it jumps to where it should be, else it drifts there
const WAIT_MS = 8000, WORST_MS = 10000;   // an answer that hangs; the longest pause after failures
const GONE_S = 1;                         // a tree that sends nothing for this long, played out, is dark

const standing = new Map();               // tree name -> {node, more, frames: [{tick, data}], shown, update}

// ---- the clock of the picture: a place in the server's ticks that moves at its frame rate ----
let fps = 20, place = null, placeAt = 0, speed = 1, newest = null;
function placeNow(t) { return place == null ? null : place + (t - placeAt) / 1000 * fps * speed; }
function setClock(tick, t) {
  const aim = tick - BEHIND_S * fps, at = placeNow(t);
  const off = at == null ? Infinity : aim - at;
  if (Math.abs(off) > JUMP_S * fps) { place = aim; speed = 1; }
  else { place = at; speed = 1 + Math.max(-0.1, Math.min(0.1, off / (fps * 8))); }    // too slight to see
  placeAt = t;
}
function forgetFrames() { place = null; newest = null; standing.forEach(function (s) { s.frames = []; }); }

// The frame a tree shows at time t, or null when its lights are off.
function frameAt(s, t) {
  if (!s.frames.length) return null;
  if (still()) return s.frames[s.frames.length - 1].data;
  const at = placeNow(t);
  if (at == null) return null;
  while (s.frames.length > 1 && s.frames[1].tick <= at) s.frames.shift();
  if (newest != null && s.frames.length === 1 && newest - s.frames[0].tick > GONE_S * fps && at - s.frames[0].tick > GONE_S * fps) { s.frames = []; return null; }
  return s.frames[0].data;
}

// ---- asking ----
let timer = null, turn = 0, fails = 0;
function read(buf) {
  const view = new DataView(buf), n = view.getUint32(0), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  let at = 4 + n;
  if (newest != null && head.tick < newest) forgetFrames();                          // Lamplighter was started again: its count begins anew
  fps = head.fps || fps;
  head.trees.forEach(function (d) {
    const s = standing.get(d.name), size = d.leds * 3;
    d.ticks.forEach(function (tick) {
      if (s && !(s.frames.length && tick <= s.frames[s.frames.length - 1].tick)) s.frames.push({ tick: tick, data: new Uint8Array(buf, at, size) });
      at += size;
    });
    if (s && s.frames.length > 12 * fps) s.frames.splice(0, s.frames.length - 12 * fps);
  });
  newest = head.tick; setClock(head.tick, performance.now());
}
async function ask() {
  const mine = ++turn, began = performance.now(), calm = still();
  clearTimeout(timer);
  const names = Array.from(standing.keys()).filter(function (n) { return onScreen(standing.get(n).cv, 300); });
  if (names.length) {
    try {
      const after = newest != null && !calm ? "after=" + newest + "&" : "";
      const r = await fetch("live?" + after + "trees=" + names.map(encodeURIComponent).join(","), { cache: "no-store", signal: AbortSignal.timeout(WAIT_MS) });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const buf = await r.arrayBuffer();
      if (mine !== turn) return;
      read(buf); fails = 0;
    } catch (e) { if (mine !== turn) return; fails++; }                               // the line at the top says when Lamplighter is not answering
  }
  if (document.hidden) return;
  const pause = fails ? Math.min(WORST_MS, ASK_MS * Math.pow(2, fails - 1)) : calm ? STILL_MS : Math.max(100, ASK_MS - (performance.now() - began));
  timer = setTimeout(ask, pause);
}
function stop() { turn++; clearTimeout(timer); }
document.addEventListener("visibilitychange", function () { if (document.hidden) stop(); else { forgetFrames(); ask(); } });
let scrolled = null;                      // a tree that scrolls in is asked for at once
addEventListener("scroll", function () { clearTimeout(scrolled); scrolled = setTimeout(function () { if (!document.hidden && !fails) ask(); }, 120); }, { passive: true });

// ---- the trees ----
function stand(t) {
  const node = el("button", "standing"), cv = el("canvas"), who = el("span", "who"), what = el("span", "what"), state = el("span", "state"), lights = el("span", "lights"), trouble = el("span", "trouble");
  const s = { node: node, cv: cv, frames: [], more: { scene: true } };
  node.type = "button"; node.setAttribute("aria-haspopup", "dialog"); node.append(cv, who, what, state, lights, trouble);
  node.onclick = function () { const at = named(last, t.name); if (at) openTree(at); };
  addSource(cv, "tree", t.name, function (at) { return frameAt(s, at); }, s.more);
  s.update = function (d) {
    if (s.leds !== undefined && (s.leds !== d.leds || s.address !== d.address)) { forget(d.name); s.frames = []; }
    s.leds = d.leds; s.address = d.address;
    s.more.scale = d.scale; s.more.clearOn = !!d.clear_on;
    s.more.dim = Math.max(0.3, Math.pow((d.brightness == null ? 100 : d.brightness) / 100, 0.6));   // a tree turned low is drawn lower, never lost
    setText(who, d.label); setText(what, playing(d)); setText(state, stateOf(d)); node.classList.toggle("off", !d.on);
    setText(lights, d.built_in || ""); lights.hidden = !d.built_in;
    setText(trouble, d.problem || (d.connected === false && d.on ? "Its lights are not answering." : "")); trouble.hidden = !trouble.textContent;
  };
  return s;
}
function arrange(trees) {
  const scene = q("scene"), names = trees.map(function (t) { return t.name; });
  standing.forEach(function (s, name) { if (names.indexOf(name) < 0) { dropPics(s.node); s.node.remove(); standing.delete(name); } });
  let at = scene.firstChild, added = false;
  trees.forEach(function (t) {
    let s = standing.get(t.name);
    if (!s) { s = stand(t); standing.set(t.name, s); added = true; }
    if (at === s.node) at = at.nextSibling; else scene.insertBefore(s.node, at);
    s.update(t);
  });
  scene.className = "scene " + (trees.length === 1 ? "one" : trees.length <= 4 ? "few" + ["", "", " two", " three", ""][trees.length] : "many");
  if (added && !document.hidden) ask();
}

bar("./");
const back = q("all-back"), staples = q("all-staples");
back.onclick = function () { busy(back, function () { return act("all", "program"); }); };
staples.onclick = function () { busy(staples, function () { return act("all", staples.getAttribute("aria-pressed") === "true" ? "program" : "staples"); }); };
watch(function (d) {
  if (d.setup) { location.replace("setup"); return; }
  arrange(d.trees);
  const problems = d.problems || [], box = q("problems"), some = d.trees.filter(function (t) { return t.has_staples; });
  if (box.dataset.said !== JSON.stringify(problems)) { box.dataset.said = JSON.stringify(problems); box.textContent = ""; problems.forEach(function (p) { box.appendChild(el("li", null, p)); }); }
  box.hidden = !problems.length; q("making").hidden = !d.making;
  q("all").hidden = !d.trees.length; staples.hidden = q("staples-note").hidden = !some.length;
  staples.setAttribute("aria-pressed", some.length && some.every(function (t) { return t.state === "staples"; }) ? "true" : "false");
  setText(back, d.trees.length > 1 ? "All trees: back to schedule" : "Back to schedule");
  setOff(back, d.trees.every(onSchedule));
});
