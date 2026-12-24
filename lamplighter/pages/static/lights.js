// Draws looks: fetches a look's real frames (or the live ones), and paints a tree or a strip of bulbs on every canvas
// given to addPic. Only what is near the screen is fetched, and only what is on it is painted.
import { el } from "./common.js";

var MAX_BYTES = 96 * 1024 * 1024;  // the most frame data the page holds; the least recently seen goes first
var MAX_FETCH = 3;                 // frame requests in flight at once
var NEAR_PX = 700;                 // a picture loads, and is painted once, when it is this close to the screen
var FAR_PX = 1600;                 // past this its canvas gives its memory back: a phone allows a page only so much
var MAX_DPR = 2;                   // finer than this only costs memory: bulbs are soft
var FETCH_MS = 60000;              // a request that hangs gives its place up after this
var KEEP_MS = 3000;                // frames wanted this lately are never dropped
var STRIP_BULBS = 28;
var RETRY_MS = 2000, RETRY_MAX_MS = 10000;   // a request that failed is made again after this, doubling up to the most

// When what failed (a dropped connection, Lamplighter restarting) may be asked for again; `o` counts its failures in a row.
function later(o) { o.fails = (o.fails || 0) + 1; o.retryAt = performance.now() + Math.min(RETRY_MAX_MS, RETRY_MS * Math.pow(2, o.fails - 1)); }

function lift(v) { return Math.round(255 * Math.pow(v / 255, 0.6)); }   // an LED reads brighter than its RGB value
function rnd(i, k) { var x = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return x - Math.floor(x); }

// ---------------------------------------------------------------- where the maps and frames come from ----
// layout(tree): its bulb map, [[x, y, z]]. frames(tree, look, start): {fps, bulbs, stream, ended, data: every frame's bytes}.
var SOURCE = {
  layout: function (tree) {
    return fetch("layout?tree=" + encodeURIComponent(tree), { signal: AbortSignal.timeout(FETCH_MS) }).then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (d) { return d.coordinates; });
  },
  frames: function (tree, look, start) {
    var url = "frames?tree=" + encodeURIComponent(tree) + "&look=" + encodeURIComponent(look) + (start ? "&start=" + start : "");
    return fetch(url, { signal: AbortSignal.timeout(FETCH_MS) }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      var h = r.headers;
      return r.arrayBuffer().then(function (buf) {
        return { fps: +h.get("X-Look-FPS") || 20, bulbs: +h.get("X-Look-Bulbs"), stream: h.get("X-Look-Stream") === "1", ended: h.get("X-Look-Ended") === "1", data: new Uint8Array(buf) };
      });
    });
  },
};
export function readFrom(source) { SOURCE = source; }       // a page without a server has them in files (tools/page/live.js)

// ---------------------------------------------------------------- the trees' bulb maps ----
var LAYOUTS = {}, LAYOUT_TRY = {}; // tree -> [{x, y, z}] or "loading"; tree -> its failures
function layout(tree) {
  if (LAYOUTS[tree]) return LAYOUTS[tree] === "loading" ? null : LAYOUTS[tree];
  var tries = LAYOUT_TRY[tree] || (LAYOUT_TRY[tree] = {});
  if (performance.now() < (tries.retryAt || 0)) return null;
  LAYOUTS[tree] = "loading";
  SOURCE.layout(tree).then(function (d) {
    LAYOUTS[tree] = d.map(function (p) { return { x: p[0], y: p[1], z: p[2] }; });
  }).catch(function () { delete LAYOUTS[tree]; later(tries); });
  return null;
}

// ---------------------------------------------------------------- frames, shared by every picture of a look ----
var STORE = new Map();             // tree|look|v -> clip
var OPENS = {};                    // look -> the frame its picture opens at, for a look that begins empty (book.json open_minutes)
var inflight = 0, queue = [], held = 0;   // held: bytes of frames in STORE, as last counted
function clipFor(tree, look, v) {
  var key = tree + "|" + look + "|" + v, c = STORE.get(key);
  if (!c) { c = { key: key, tree: tree, look: look, state: "idle", from: OPENS[look] || 0, chunks: [], bytes: 0, wantAt: 0, t0: 0 }; STORE.set(key, c); }
  return c;
}
function want(c, now, onScreen) {
  c.wantAt = now; c.onScreen = onScreen ? now : (c.onScreen || 0);
  if (c.state === "error" && now >= c.retryAt) c.state = "idle";       // a picture that did not come is asked for again
  if (c.state !== "idle" || (!onScreen && held > MAX_BYTES)) return;   // full: only what is on screen is fetched
  c.state = "queued"; queue.push(c);
}
function pump() {                  // on screen first, then nearest; a picture scrolled away is not fetched
  var now = performance.now();
  queue = queue.filter(function (c) { if (now - c.wantAt < 1500) return true; c.state = "idle"; return false; });
  queue.sort(function (a, b) { return b.onScreen - a.onScreen; });
  while (inflight < MAX_FETCH && queue.length) { var c = queue.shift(); if (c.state === "queued") load(c, c.from); }
}
function load(c, start) {
  inflight++; c.fetching = true;
  SOURCE.frames(c.tree, c.look, start).then(function (got) {
    c.fps = got.fps; c.bulbs = got.bulbs; c.stream = got.stream; c.ended = got.ended;
    var data = got.data, n = Math.floor(data.length / (c.bulbs * 3));
    if (!n && !c.chunks.length) {   // nothing to show: a look that ends before the frame it opens at is played from its start
      if (!start) throw new Error("no frames");
      c.from = 0; c.state = "idle"; return;
    }
    c.fails = 0; c.retryAt = 0;
    if (c.stream && n && start === c.from && c.chunks.length) { c.chunks = []; c.bytes = 0; c.t0 = performance.now() - start / c.fps * 1000; }   // a stream begun again
    if (n > 0) { c.chunks.push({ start: start, n: n, data: data }); c.bytes += data.length; }
    if (c.state !== "ready") { c.state = "ready"; c.t0 = performance.now() - c.from / c.fps * 1000; swatchesOf(c); }
    if (!n) c.ended = true;
    if (c.stream) {                 // keep only what is still ahead of the playhead
      var head = playhead(c, performance.now());
      while (c.chunks.length > 1 && !reduce && c.chunks[0].start + c.chunks[0].n < head - c.fps) { c.bytes -= c.chunks[0].data.length; c.chunks.shift(); }
    }
    trim();
  }).catch(function () { c.state = c.chunks.length ? "ready" : "error"; later(c); })
    .then(function () { inflight--; c.fetching = false; pump(); });
}
function trim() {                  // the least recently wanted goes first; what is near the screen stays, or it would only be asked for again
  held = 0; STORE.forEach(function (c) { held += c.bytes; });
  if (held <= MAX_BYTES) return;
  var now = performance.now(), old = Array.from(STORE.values()).filter(function (c) { return c.bytes && !c.fetching && now - c.wantAt > KEEP_MS; });
  old.sort(function (a, b) { return a.wantAt - b.wantAt; });
  for (var i = 0; i < old.length && held > MAX_BYTES; i++) { held -= old[i].bytes; STORE.delete(old[i].key); }
}
// The frame of a clip's first frames with the most light: the still shown when the person asked for less motion.
function brightest(c) {
  var a = c.chunks[0], fb = c.bulbs * 3, step = Math.max(1, Math.floor(a.n / 24)), best = 0, most = -1;
  for (var f = 0; f < a.n; f += step) { for (var i = 0, sum = 0; i < fb; i += 3) if (Math.max(a.data[f * fb + i], a.data[f * fb + i + 1], a.data[f * fb + i + 2]) > 40) sum++; if (sum > most) { most = sum; best = f; } }
  return best;
}
function playhead(c, now) { return Math.floor((now - c.t0) / 1000 * c.fps); }
function frameOf(c, now) {
  if (c.state !== "ready" || !c.chunks.length) return null;
  var fb = c.bulbs * 3;
  if (reduce) { if (c.still == null) c.still = brightest(c); return c.chunks[0].data.subarray(c.still * fb, (c.still + 1) * fb); }
  var last = c.chunks[c.chunks.length - 1], end = last.start + last.n;
  if (!c.stream) { var a = c.chunks[0], i = playhead(c, now) % a.n; return a.data.subarray(i * fb, (i + 1) * fb); }
  var h = playhead(c, now);
  if (h >= end) { h = end - 1; c.t0 = now - h / c.fps * 1000; }       // waiting for the next chunk, or ended: hold
  if (!c.fetching && now >= (c.retryAt || 0)) {
    if (c.ended ? h >= end - 1 : h > end - 3 * c.fps) load(c, c.ended ? c.from : end);   // the next chunk; a stream that ended begins again
  }
  for (var k = 0; k < c.chunks.length; k++) {
    var ch = c.chunks[k];
    if (h >= ch.start && h < ch.start + ch.n) { var j = h - ch.start; return ch.data.subarray(j * fb, (j + 1) * fb); }
  }
  return c.chunks[0].data.subarray(0, fb);
}
// the look's colors, measured from its frames: the share of lit bulbs nearest each color, the most common first
function swatchesOf(c) {
  var a = c.chunks[0], fb = c.bulbs * 3, step = Math.max(1, Math.floor(a.n / 16)), bins = {}, lit = 0;
  for (var f = 0; f < a.n; f += step) for (var i = 0; i < fb; i += 3) {
    var r = a.data[f * fb + i], g = a.data[f * fb + i + 1], b = a.data[f * fb + i + 2];
    if (Math.max(r, g, b) < 40) continue;
    var k = (r >> 4) + "," + (g >> 4) + "," + (b >> 4), e = bins[k] || (bins[k] = [0, 0, 0, 0]);
    e[0]++; e[1] += r; e[2] += g; e[3] += b; lit++;
  }
  c.swatches = Object.keys(bins).map(function (k) { return bins[k]; }).filter(function (e) { return e[0] >= lit * 0.04; })
    .sort(function (x, y) { return y[0] - x[0]; }).slice(0, 8)
    .map(function (e) { return "rgb(" + lift(e[1] / e[0]) + "," + lift(e[2] / e[0]) + "," + lift(e[3] / e[0]) + ")"; });
  (SWATCHES.get(c.key) || []).forEach(paintSwatches);
}
var SWATCHES = new Map();          // clip key -> [swatch boxes]
function paintSwatches(box) {
  var c = STORE.get(box.dataset.clip); if (!c || !c.swatches || box.dataset.done) return;
  box.dataset.done = "1";
  c.swatches.forEach(function (col) { var d = el("span", "sw"); d.style.background = col; box.appendChild(d); });
}

// ---------------------------------------------------------------- drawing ----
var SPRITES = new Map();           // a soft round bulb in one color, drawn once and stamped
function sprite(r, g, b, big) {
  var key = (big ? "b" : "") + (r >> 3) + "," + (g >> 3) + "," + (b >> 3), s = SPRITES.get(key);
  if (s) return s;
  if (SPRITES.size > 2500) SPRITES.clear();
  var px = big ? 96 : 32, mid = px / 2;
  s = document.createElement("canvas"); s.width = s.height = px;
  var x = s.getContext("2d"), lum = (r + g + b) / 765, rgb = r + "," + g + "," + b, a = Math.min(1, lum * 2.2), gr;
  if (big) {                       // large enough to see its shape: a small bright heart, the color, a wide soft glow
    gr = x.createRadialGradient(mid, mid, 0, mid, mid, mid);
    gr.addColorStop(0, "rgba(" + rgb + "," + 0.55 * a + ")"); gr.addColorStop(0.3, "rgba(" + rgb + "," + 0.26 * a + ")");
    gr.addColorStop(0.6, "rgba(" + rgb + "," + 0.08 * a + ")"); gr.addColorStop(1, "rgba(" + rgb + ",0)");
    x.fillStyle = gr; x.fillRect(0, 0, px, px);
    var core = mid / BIG_GLOW, hot = function (v) { return Math.round(v + (255 - v) * 0.45 * a); };
    gr = x.createRadialGradient(mid, mid, 0, mid, mid, core);
    gr.addColorStop(0, "rgb(" + hot(r) + "," + hot(g) + "," + hot(b) + ")"); gr.addColorStop(0.55, "rgb(" + rgb + ")");
    gr.addColorStop(0.8, "rgba(" + rgb + ",0.9)"); gr.addColorStop(1, "rgba(" + rgb + ",0)");
    x.fillStyle = gr; x.beginPath(); x.arc(mid, mid, core, 0, 6.283); x.fill();
  } else {
    if (lum > 0.02) {
      gr = x.createRadialGradient(16, 16, 0, 16, 16, 16);
      gr.addColorStop(0, "rgba(" + rgb + "," + 0.5 * a + ")"); gr.addColorStop(1, "rgba(" + rgb + ",0)");
      x.fillStyle = gr; x.beginPath(); x.arc(16, 16, 16, 0, 6.283); x.fill();
    }
    x.fillStyle = "rgb(" + rgb + ")"; x.beginPath(); x.arc(16, 16, 16 / 2.6, 0, 6.283); x.fill();
  }
  SPRITES.set(key, s); return s;
}
var BIG_GLOW = 5;                // how far a large bulb's glow reaches, in its own radii
function dot(g, x, y, rad, r, gg, b, k, big) {
  var s = sprite(Math.round(lift(r) * k), Math.round(lift(gg) * k), Math.round(lift(b) * k), big), d = rad * (big ? BIG_GLOW : 2.6);
  g.drawImage(s, x - d, y - d, 2 * d, 2 * d);
}
// a tree's built-in lights: many, small, warm white, spread through the branches (more at the wide bottom)
var CLEAR = Array.from({ length: 220 }, function (_, k) {
  var u = Math.sqrt(rnd(k, 201)), ang = rnd(k, 202) * 6.283, r = (0.07 + 0.93 * u) * (0.55 + 0.45 * rnd(k, 203));
  return { h: 1 - u, ang: ang, r: r, ph: rnd(k, 204) * 6.283 };
});
var ROT = 0.6;                     // a fixed view, no turning
function drawTree(g, w, h, p, frame, t) {
  var pts = layout(p.tree), scale = p.scale || 1, cx = w / 2, top = 6, floor = p.scene ? Math.max(16, h * 0.06) : 16, bot = h - floor;
  var half = Math.min(w * (p.scene ? 0.46 : 0.4), (bot - top) * 0.42) * scale;
  top = bot - (bot - top) * scale;               // its height beside the tallest tree's, every tree standing on one floor
  if (p.scene) scenery(g, w, h, p, frame, cx, top, bot, half);
  else {
    g.fillStyle = "rgba(40,90,55,0.16)"; g.beginPath(); g.moveTo(cx, top); g.lineTo(cx + half, bot); g.lineTo(cx - half, bot); g.closePath(); g.fill();
    g.fillStyle = "rgba(90,60,40,0.35)"; g.fillRect(cx - 4, bot, 8, 10);
  }
  if (!pts) return;
  var cr = Math.cos(ROT), sr = Math.sin(ROT), list = [], n = pts.length, i, tall = bot - top, big = p.scene && tall > 200;
  var size = Math.max(0.6, Math.min(1, Math.sqrt(110 / n) * 1.6)) * Math.max(0.7, tall / 148);   // full size up to about 110 bulbs; past that each is a little smaller
  if (p.scene) size = Math.max(0.55, Math.min(2.6, Math.sqrt(tall * half / n) * 0.125));          // by the room each bulb has, so a large tree is not a crowd of blobs
  if (p.scene) bot -= tall * 0.05;               // the lowest branches hang below the lowest bulbs
  for (i = 0; i < n; i++) { var P = pts[i], X = P.x * cr - P.z * sr, Z = P.x * sr + P.z * cr;
    list.push([Z, 0, i, cx + X * half, top + (1 - P.y) * (bot - top)]); }
  if (p.clearOn) for (i = 0; i < CLEAR.length; i++) { var C = CLEAR[i], a = C.ang + ROT;
    list.push([Math.sin(a) * C.r / (0.07 + 0.93 * (1 - C.h)), 1, i, cx + Math.cos(a) * C.r * half, top + (1 - C.h) * (bot - top)]); }
  list.sort(function (a, b) { return a[0] - b[0]; });
  for (var j = 0; j < list.length; j++) {
    var e = list[j], near = Math.max(0, Math.min(1, (e[0] + 1) / 2));
    if (e[1] === 1) { var sh = reduce ? 0.9 : 0.88 + 0.12 * Math.sin(t * 2.2 + CLEAR[e[2]].ph);
      dot(g, e[3], e[4], (1.1 + 0.7 * near) * size, 255, 240, 212, (0.55 + 0.45 * near) * sh, big); continue; }
    var o = e[2] * 3, k = (0.35 + 0.65 * near) * (p.clearOn ? 0.85 : 1) * (p.dim == null ? 1 : p.dim), rad = (1.6 + 1.6 * near) * size;
    if (frame && o + 2 < frame.length && Math.max(frame[o], frame[o + 1], frame[o + 2]) > 3) dot(g, e[3], e[4], rad, frame[o], frame[o + 1], frame[o + 2], k, big);
    else if (frame || p.scene) { g.fillStyle = "rgba(150,165,190," + (0.1 + 0.14 * near) + ")"; g.beginPath(); g.arc(e[3], e[4], rad * 0.5, 0, 6.283); g.fill(); }   // the glass of a bulb that is not lit
  }
}
// A tree large enough to be a tree: its boughs, and the light it throws behind it and on the floor.
function scenery(g, w, h, p, frame, cx, top, bot, half) {
  var sum = [0, 0, 0], n = 0, i;
  if (frame) for (i = 0; i + 2 < frame.length; i += 15) { sum[0] += lift(frame[i]); sum[1] += lift(frame[i + 1]); sum[2] += lift(frame[i + 2]); n++; }
  if (p.clearOn) { sum[0] += 90 * (n || 1); sum[1] += 80 * (n || 1); sum[2] += 62 * (n || 1); n = n || 1; }
  var dim = p.dim == null ? 1 : p.dim, now = sum.map(function (v) { return n ? v / n * dim : 0; });
  p.glow = p.glow && !reduce ? p.glow.map(function (v, k) { return v + (now[k] - v) * 0.12; }) : now;     // it follows the lights slowly
  p.fading = p.glow.some(function (v, k) { return Math.abs(v - now[k]) > 1; });
  var rgb = p.glow.map(Math.round).join(","), tall = bot - top;
  g.save(); g.translate(cx, top + tall * 0.6); g.scale(1, 1.15);
  var r = Math.min(w / 2, tall * 0.52), gr = g.createRadialGradient(0, 0, 0, 0, 0, r);
  gr.addColorStop(0, "rgba(" + rgb + ",0.2)"); gr.addColorStop(0.5, "rgba(" + rgb + ",0.08)"); gr.addColorStop(1, "rgba(" + rgb + ",0)");
  g.fillStyle = gr; g.fillRect(-r, -r, 2 * r, 2 * r); g.restore();
  var deep = h - bot, wide = Math.min(w / 2, half * 1.5);
  g.save(); g.translate(cx, bot + deep * 0.45); g.scale(1, deep * 0.55 / wide);
  gr = g.createRadialGradient(0, 0, 0, 0, 0, wide);
  gr.addColorStop(0, "rgba(" + rgb + ",0.4)"); gr.addColorStop(0.6, "rgba(" + rgb + ",0.12)"); gr.addColorStop(1, "rgba(" + rgb + ",0)");
  g.fillStyle = gr; g.fillRect(-wide, -wide, 2 * wide, 2 * wide); g.restore();
  var key = [w, h, half, top].map(Math.round).join() + "," + dprNow();
  if (!p.body || p.body.key !== key) p.body = { key: key, cv: boughs(w, h, cx, top, bot, half) };
  g.drawImage(p.body.cv, 0, 0, w, h);
}
function boughs(w, h, cx, top, bot, half) {        // needles, back to front, darker inside and lighter at the tips of the branches
  var cv = document.createElement("canvas"), dpr = dprNow(), g, tall = bot - top, i;
  cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); g = cv.getContext("2d"); g.scale(dpr, dpr);
  g.fillStyle = "#2a1d18"; var tw = Math.max(4, half * 0.11); g.fillRect(cx - tw / 2, bot - tall * 0.06, tw, tall * 0.06 + (h - bot) * 0.5);
  var gr = g.createLinearGradient(0, top, 0, bot); gr.addColorStop(0, "rgba(12,26,24,0.9)"); gr.addColorStop(1, "rgba(9,20,20,0.95)");
  g.fillStyle = gr; g.beginPath(); g.moveTo(cx, top); g.lineTo(cx + half * 0.88, bot - tall * 0.02); g.quadraticCurveTo(cx, bot + tall * 0.02, cx - half * 0.88, bot - tall * 0.02); g.closePath(); g.fill();
  var n = Math.round(Math.max(500, Math.min(2600, tall * 4))), size = Math.max(5, tall * 0.055);
  g.lineCap = "round";
  for (i = 0; i < n; i++) {
    var front = i / n, down = Math.sqrt(rnd(i, 31)), side = rnd(i, 32) * 2 - 1, u = Math.sin(side * 1.5708);     // more of them at the edges, as on a cone
    var tier = 0.93 + 0.07 * Math.sin(down * 60 + rnd(i, 33)), x = cx + u * half * down * tier, y = top + tall * 0.95 * down;
    var len = size * (0.5 + 0.6 * rnd(i, 34)) * (0.45 + 0.55 * down), lean = u * 0.9 + (rnd(i, 35) - 0.5) * 0.7;
    var light = 0.35 + 0.65 * front * (0.55 + 0.45 * rnd(i, 36));
    g.strokeStyle = "rgba(" + Math.round(24 * light + 6) + "," + Math.round(62 * light + 10) + "," + Math.round(50 * light + 12) + ",0.6)";
    g.lineWidth = Math.max(0.8, size * 0.07); g.beginPath(); g.moveTo(x - lean * len * 0.5, y - len * 0.35);
    g.quadraticCurveTo(x, y - len * 0.1, x + lean * len * 0.5, y + len * 0.4); g.stroke();
  }
  return cv;
}
// Where on the string a clip's strip begins: its middle, unless those bulbs hardly light and others do.
function stripStart(c) {
  var a = c.chunks[0], n = c.bulbs, mid = Math.max(0, Math.floor(n / 2) - STRIP_BULBS / 2), lit = new Uint32Array(n + 1), i, f, step = Math.max(1, Math.floor(a.n / 40));
  for (f = 0; f < a.n; f += step) for (i = 0; i < n; i++) { var o = (f * n + i) * 3; if (Math.max(a.data[o], a.data[o + 1], a.data[o + 2]) > 40) lit[i + 1]++; }
  for (i = 1; i <= n; i++) lit[i] += lit[i - 1];
  var count = function (at) { return lit[Math.min(n, at + STRIP_BULBS)] - lit[at]; }, best = mid;
  for (i = 0; i + STRIP_BULBS <= n; i++) if (count(i) > count(best)) best = i;
  return count(mid) * 4 >= count(best) ? mid : best;
}
function drawStrip(g, w, h, p, frame) {
  if (!frame) return;
  var c = p.lastClip, n = frame.length / 3, from = Math.max(0, Math.floor(n / 2) - STRIP_BULBS / 2), step = (w - 16) / STRIP_BULBS;
  if (c && c.chunks) { if (c.strip == null) c.strip = stripStart(c); from = c.strip; }
  for (var i = 0; i < STRIP_BULBS && (from + i) * 3 + 2 < frame.length; i++) { var o = (from + i) * 3;
    dot(g, 8 + step * (i + 0.5), h / 2, Math.min(4, step * 0.28), frame[o], frame[o + 1], frame[o + 2], 1); }
}

// ---------------------------------------------------------------- the pictures ----
// addPic(canvas, kind, tree, look, v, clearOn, scale, scene): the look playing on the tree ("tree") or on a strip of its bulbs
// ("strip"). scene: as for addSource.
// addSource(canvas, kind, tree, frame, more): the same picture with frames of your own. frame(now) gives a tree's bulbs as
// bytes (r, g, b each), a new array for each new frame, or null for a tree with no lights on. more: {clearOn, scale, dim
// (0-1, how bright the lights are), scene (true: a large tree with its boughs and its light on the floor)}, read at each frame.
var PICS = [];                     // {cv, kind, tree, look, v, clearOn, scale} or {cv, kind, tree, source, more}
export function addPic(cv, kind, tree, look, v, clearOn, scale, scene) { cv.setAttribute("aria-hidden", "true"); PICS.push({ cv: cv, kind: kind, tree: tree, look: look, v: v, clearOn: clearOn, scale: scale, scene: scene }); }
export function addSource(cv, kind, tree, frame, more) { cv.setAttribute("aria-hidden", "true"); PICS.push({ cv: cv, kind: kind, tree: tree, source: frame, more: more || {} }); }
export function clearPics() { PICS.forEach(release); PICS = []; SWATCHES = new Map(); OPENS = {}; }
export function dropPics(node) {                            // the pictures in `node`, which is going away
  PICS = PICS.filter(function (p) { if (!node.contains(p.cv)) return true; release(p); return false; });
}
export function opensAt(look, start) { if (look && start) OPENS[look] = start; }
export function forget(tree) {                              // its string or its bulb map changed
  delete LAYOUTS[tree]; delete LAYOUT_TRY[tree]; STORE.forEach(function (c, key) { if (c.tree === tree) STORE.delete(key); });
}
export function swatchBox(tree, look, v) {                  // a line of the look's main colors, filled in once its frames are here
  var box = el("div", "swatches"), key = tree + "|" + look + "|" + v; box.dataset.clip = key;
  SWATCHES.set(key, (SWATCHES.get(key) || []).filter(function (b) { return b.isConnected; }).concat(box)); paintSwatches(box); return box;
}
export function onScreen(cv, px) { var r = cv.getBoundingClientRect(); return r.width > 0 && r.bottom > -px && r.top < innerHeight + px; }
var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", function (e) { reduce = e.matches; });
export function still() { return reduce; }                  // the person asked for less motion
function dprNow() { return Math.min(MAX_DPR, devicePixelRatio || 1); }
function release(p) { if (p.cv.width) p.cv.width = p.cv.height = 0; p.body = null; p.lastClip = null; p.lit = false; }

var lastDraw = 0;
function draw(now) {
  requestAnimationFrame(draw);     // first: one bad picture never stops the rest
  if (now - lastDraw < 20) return; // the lights change 20 times a second
  lastDraw = now;
  var vh = innerHeight, seen = [];
  PICS.forEach(function (p) {      // measure everything, then paint: painting between would lay the page out again and again
    if (!(p.look || p.source)) return;
    var r = p.cv.getBoundingClientRect(), away = !r.width ? Infinity : Math.max(-r.bottom, r.top - vh);
    if (away > FAR_PX) release(p); else if (away <= NEAR_PX) seen.push({ p: p, w: p.cv.clientWidth, h: p.cv.clientHeight, on: away < 50 });
  });
  seen.forEach(function (s) { try { paint(s.p, s.w, s.h, s.on, now); } catch (e) { if (!s.p.failed) { s.p.failed = true; console.error(e); } } });
  pump();
}
function paint(p, w, h, on, now) {
  if (p.source) { p.clearOn = p.more.clearOn; p.scale = p.more.scale; p.dim = p.more.dim; p.scene = p.more.scene; }
  var c = p.source || clipFor(p.tree, p.look, p.v);
  if (!p.source) want(c, now, on);
  if (!on && p.lit) return;        // near the screen it is painted once, to be there when it scrolls in; on it, it moves
  var frame = p.source ? p.source(now) : frameOf(c, now), map = p.kind === "tree" ? layout(p.tree) : null, dpr = dprNow();
  var as = [w, h, dpr, p.scale, p.dim, !!p.clearOn].join(), twinkle = p.clearOn && !reduce && p.kind === "tree" && now - (p.drawn || 0) > 100;
  if (!p.source && !frame && p.lit && p.lastAs === as) return;         // its frames are on their way again: what is drawn stays
  if (frame === null ? p.lastFrame === null : p.lastFrame && frame.buffer === p.lastFrame.buffer && frame.byteOffset === p.lastFrame.byteOffset)
    if (p.lastClip === c && p.lastAs === as && p.lastMap === map && !twinkle && !p.fading) return;                    // nothing new to draw
  p.lastFrame = frame; p.lastClip = c; p.drawn = now; p.lastAs = as; p.lastMap = map;
  var W = Math.round(w * dpr), H = Math.round(h * dpr);
  if (p.cv.width !== W || p.cv.height !== H) { p.cv.width = W; p.cv.height = H; }
  var g = p.cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  if (p.kind === "tree") drawTree(g, w, h, p, frame, now / 1000); else drawStrip(g, w, h, p, frame);
  p.lit = !!(frame || p.source) && (p.kind !== "tree" || !!map);
}
requestAnimationFrame(draw);

// For checks: every picture on the page, whether its lights are painted, and the share of its pixels brighter than the ground.
window.lamplighterPictures = function () {
  return PICS.filter(function (p) { return p.look || p.source; }).map(function (p) {
    var cv = p.cv, share = 0;
    if (cv.width && cv.height) {
      var d = cv.getContext("2d").getImageData(0, 0, cv.width, cv.height).data, lit = 0;
      for (var i = 0; i < d.length; i += 4) if (Math.max(d[i], d[i + 1], d[i + 2]) * d[i + 3] / 255 > 70) lit++;
      share = lit / (d.length / 4);
    }
    return { tree: p.tree, look: p.look || null, kind: p.kind, drawn: !!p.lit && cv.width > 0, lit: Math.round(share * 10000) / 10000, onScreen: onScreen(cv, 0) };
  });
};
