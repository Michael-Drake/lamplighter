// What every page shares. All addresses are relative to the page, so Lamplighter works under any path.

export function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
export function q(id) { return document.getElementById(id); }
export function setText(e, text) { if (e.textContent !== text) e.textContent = text; }

async function answer(r) {
  let d = null;
  try { d = await r.json(); } catch (e) { /* not JSON: said below */ }
  if (!r.ok) throw new Error((d && d.error) || "Lamplighter answered with an error (" + r.status + ").");
  return d;
}
async function reach(url, options) {
  try { return await fetch(url, options); } catch (e) { throw new Error("Lamplighter is not answering. Check that it is running."); }
}
export async function get(url) { return answer(await reach(url, { cache: "no-store" })); }
export async function post(url, body) {
  return answer(await reach(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }));
}

// One thing asked of a tree: act("fir", "pick", {look: "Ember"}). Every page then reads `now` again at once.
export async function act(tree, action, more) { const d = await post("tree/" + encodeURIComponent(tree) + "/" + action, more); await readNow(); return d; }
// One change to the settings (engine/edits.py CALLS): change("tree-rename", {tree: "fir", label: "Window tree"}).
export async function change(what, values) { const d = await post("settings/" + what, values); await readNow(); return d; }

// ---- what is so now, kept fresh: a change made on another page or device arrives here ----
const NOW_MS = 2000, NOW_WAIT_MS = 10000;
let watchers = [], timer = null, asked = 0;
export let now = null;                    // the last answer of `now`
// fn(now, was) at every reading, and at once when there is one. Gives back a function that ends it.
export function watch(fn) {
  watchers.push(fn); if (now) tell(fn, now, null); else if (watchers.length === 1) readNow();
  return function () { watchers = watchers.filter(function (x) { return x !== fn; }); };
}
function tell(fn, d, was) { try { fn(d, was); } catch (e) { console.error(e); } }     // one part of a page that fails leaves the others fresh
export async function readNow() {
  const mine = ++asked;
  clearTimeout(timer);
  try {
    const d = await answer(await reach("now", { cache: "no-store", signal: AbortSignal.timeout(NOW_WAIT_MS) }));
    if (mine === asked) { const was = now; now = d; offline(""); watchers.slice().forEach(function (fn) { tell(fn, d, was); }); }
  } catch (e) { if (mine === asked) offline(e.message); }
  if (mine === asked && !document.hidden) timer = setTimeout(readNow, NOW_MS);
}
document.addEventListener("visibilitychange", function () { if (!document.hidden && watchers.length) readNow(); });
function offline(text) { const p = q("offline"); if (p && p.textContent !== text) { p.textContent = text; p.hidden = !text; } }

// ---- the bar and the line that says what happened ----
const PAGES = [["./", "Trees"], ["book", "Light Book"], ["settings", "Settings"]];
export function bar(current) {
  const n = el("nav", "bar"); n.setAttribute("aria-label", "Pages");
  PAGES.forEach(function (p) { const a = el("a", null, p[1]); a.href = p[0]; if (p[0] === current) a.setAttribute("aria-current", "page"); n.appendChild(a); });
  document.body.prepend(n);
  const off = el("p", "offline"); off.id = "offline"; off.hidden = true; off.setAttribute("role", "status"); n.after(off);
  watch(function (d) { demoLine(n, d.demo); });
}

// ---- the demo says so, under the bar, and is one step from trees of one's own ----
function demoLine(after, demo) {
  if (!demo || q("demo")) return;
  const p = el("div", "demo"), go = el("button", "plain", "Use your own trees"); p.id = "demo"; go.type = "button"; go.setAttribute("aria-haspopup", "dialog");
  go.onclick = function () { leaveDemo(demo); }; p.append(el("span", null, "This is a demo on pretend trees. Nothing you change is kept."), go); after.after(p);
}
function leaveDemo(demo) {
  const d = sheet("Use your own trees"), line = el("div", "buttons"), go = el("button", "main", demo.here ? "Start" : "Copy the command"), no = el("button", null, "Cancel");
  const command = el("code", "command", demo.command), wait = el("p", "note"); wait.setAttribute("role", "status"); go.type = no.type = "button"; no.onclick = function () { d.close(); };
  d.append(el("p", null, demo.here ? "The demo ends and Lamplighter starts in its place. It looks for Twinkly strings on your home network, and you name each tree."
    : "Run this command on the computer the demo runs on. It ends the demo and starts Lamplighter, and this page then moves on by itself."));
  if (!demo.here) d.append(command);
  line.append(go, no); d.append(line, wait);
  go.onclick = function () {
    busy(go, async function () {
      if (demo.here) { await post("demo/leave", {}); wait.textContent = "Starting Lamplighter…"; go.hidden = no.hidden = true; return; }
      try { await navigator.clipboard.writeText(demo.command); wait.textContent = "Copied. Paste it in a terminal."; }
      catch (e) { getSelection().selectAllChildren(command); wait.textContent = "It is selected: copy it from here."; }
    });
  };
  const timer = setInterval(async function () {               // the real one answers at the same address
    try { const r = await fetch("now", { cache: "no-store", signal: AbortSignal.timeout(NOW_WAIT_MS) }); if (r.ok && !(await r.json()).demo) location.assign("./"); } catch (e) { /* not there yet */ }
  }, 1000);
  d.addEventListener("close", function () { clearInterval(timer); }); d.showModal();
}
let gone = null;
export function say(text, failed) {
  let s = q("said");
  if (!s) { s = el("div"); s.id = "said"; s.setAttribute("role", "status"); }
  const open = document.querySelector("dialog[open]"); (open || document.body).appendChild(s);   // over a sheet too
  s.className = failed ? "failed" : ""; s.textContent = text; clearTimeout(gone);
  gone = setTimeout(function () { s.textContent = ""; }, failed ? 9000 : 4000);
}

// Run what a button does: it is off meanwhile, and a failure is said in words. True when it worked.
export async function busy(button, fn) {
  if (button.getAttribute("aria-disabled") === "true" || button.getAttribute("aria-busy") === "true") return false;
  button.setAttribute("aria-busy", "true");          // not aria-disabled: that is the page's own, and a reading may change it meanwhile
  try { await fn(); return true; } catch (e) { say(e.message, true); return false; } finally { button.removeAttribute("aria-busy"); }
}

// A sheet called `title`. Fill what this returns, then .showModal(). It goes away when closed.
export function sheet(title) {
  const d = el("dialog", "sheet"), h = el("h2", null, title); h.id = "sheet-" + Math.random().toString(36).slice(2);
  d.setAttribute("aria-labelledby", h.id); d.appendChild(h);
  d.addEventListener("click", function (e) { if (e.target === d) d.close(); });
  d.addEventListener("close", function () { d.remove(); });
  document.body.appendChild(d); return d;
}
// Ask before what cannot be undone. True when the person says yes.
export function sure(title, text, yes) {
  return new Promise(function (done) {
    const d = sheet(title), b = el("div", "buttons"), y = el("button", "bad", yes), n = el("button", null, "Cancel");
    y.type = n.type = "button"; d.appendChild(el("p", null, text)); b.append(y, n); d.appendChild(b);
    let said = false; y.onclick = function () { said = true; d.close(); }; n.onclick = function () { d.close(); };
    d.addEventListener("close", function () { done(said); }); d.showModal(); n.focus();
  });
}

// A labelled control: field("Name", input, "Any words you like.")
let ids = 0;
export function field(label, control, note) {
  const f = el("div", "field"), l = el("label", null, label); control.id = control.id || "f" + (++ids); l.htmlFor = control.id;
  f.append(l, control);
  if (note) { const p = el("p", "note", note); p.id = control.id + "-note"; control.setAttribute("aria-describedby", p.id); f.appendChild(p); }
  return f;
}
export function check(label, on) { const l = el("label", "check"), i = el("input"); i.type = "checkbox"; i.checked = !!on; l.append(i, el("span", null, label)); l.input = i; return l; }
export function select(pairs, value) {
  const s = el("select"); pairs.forEach(function (p) { const o = el("option", null, p[1]); o.value = p[0]; s.appendChild(o); }); if (value != null) s.value = value; return s;
}
