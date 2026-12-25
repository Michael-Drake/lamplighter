// One tree as the Light Book and the front page both show it: what it plays in words, its buttons, and its sheet.
import { el, act, post, watch, say, busy, sheet, readNow, setText } from "./common.js";

export function named(d, name) { return d ? d.trees.find(function (t) { return t.name === name; }) : null; }
export function listOf(names) { return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1]; }
// The page's own word for a button that does nothing now; busy() in common.js keeps its own for one that is working.
export function setOff(b, off) { b.setAttribute("aria-disabled", off ? "true" : "false"); }

// "12 Ember", or what stands in its place.
export function playing(t) {
  if (t.look) return (t.number != null ? t.number + " " : "") + t.look;
  return !t.on ? "Off" : t.state === "app" ? "A look from the Twinkly app" : "Nothing yet";
}
export function changingTo(t) { return t.wanted && t.wanted !== t.look ? t.wanted : null; }
// Its state in words, without saying "Off" twice.
export function stateOf(t) {
  const to = changingTo(t);
  if (to) return "Changing to " + to + "…";
  return t.said && t.said !== playing(t) ? t.said : "";
}

// Nothing for "Back to schedule" to do. A tree turned off by hand stays off until it is turned on, which goes back to the schedule.
export function onSchedule(t) { return t.state === "schedule" || t.state === "off"; }

// Hold, Back to schedule, Turn on or off. update(t) at every reading; the buttons themselves are never made again.
export function treeButtons(t) {
  const box = el("div", "buttons"), hold = el("button", null, "Hold"), back = el("button", null, "Back to schedule"), power = el("button");
  [hold, back, power].forEach(function (b) { b.type = "button"; box.appendChild(b); });
  let at = t;
  hold.onclick = function () { busy(hold, function () { return at.state === "held" ? act(at.name, "program") : act(at.name, "hold", { look: at.wanted || at.look }); }); };
  back.onclick = function () { busy(back, function () { return act(at.name, "program"); }); };
  power.onclick = function () { busy(power, function () { return act(at.name, at.on ? "off" : "on"); }); };
  function update(d) {
    at = d;
    const held = d.state === "held";
    hold.setAttribute("aria-pressed", held ? "true" : "false"); setOff(hold, !held && !d.look && !d.wanted);
    hold.setAttribute("aria-label", "Hold, " + d.label); back.setAttribute("aria-label", "Back to schedule, " + d.label);
    setOff(back, onSchedule(d));
    setText(power, d.on ? "Turn off" : "Turn on"); power.setAttribute("aria-label", power.textContent + ", " + d.label);
  }
  update(t);
  return { box: box, update: update };
}

// What is wrong with it, and what is only worth knowing.
export function treeWords(t) {
  const box = el("div", "treewords"), bad = el("p", "bad"), warn = el("p", "warn"), notes = el("p", "note");
  box.append(bad, warn, notes);
  function update(d) {
    setText(bad, d.problem || (d.connected === false && d.on ? "Its lights are not answering." : "")); bad.hidden = !bad.textContent;
    setText(warn, d.warning || ""); warn.hidden = !warn.textContent;
    setText(notes, (d.notes || []).join(" ")); notes.hidden = !notes.textContent;
  }
  update(t);
  return { box: box, update: update };
}

// The brightness slider: it follows the hand, and between touches it follows the tree.
function brightness(t) {
  const f = el("div", "field"), top = el("div", "level"), l = el("label", null, "Brightness"), out = el("output"), s = el("input");
  s.type = "range"; s.min = 0; s.max = 100; s.step = 1; s.id = "level-" + t.name; l.htmlFor = s.id; out.htmlFor = s.id;
  top.append(l, out); f.append(top, s);
  let ask = null, sending = false, touched = -Infinity;
  function show(v) { s.value = v; out.textContent = v + "%"; s.setAttribute("aria-valuetext", v + " percent"); }
  async function send() {                     // one at a time, always ending on the last value asked for
    if (sending) return;
    sending = true;
    while (ask != null) {
      const v = ask; ask = null;
      try { await post("tree/" + encodeURIComponent(t.name) + "/brightness", { level: v }); } catch (e) { say(e.message, true); }
      await new Promise(function (done) { setTimeout(done, 200); });
    }
    await readNow(); sending = false;
  }
  s.addEventListener("input", function () { touched = performance.now(); ask = +s.value; show(ask); send(); });
  show(t.brightness);
  return { box: f, update: function (d) { if (!sending && performance.now() - touched > 1500 && +s.value !== d.brightness) show(d.brightness); } };
}

// Everything about one tree, over the page.
export function openTree(t) {
  const d = sheet(t.label), what = el("p", "treenow"), state = el("p", "treestate"), lights = el("p", "treestate"), words = treeWords(t), buttons = treeButtons(t), level = brightness(t);
  const go = el("div", "buttons"), choose = el("a", "button main", "Choose a look"), done = el("button", null, "Done");
  choose.href = "book#looks"; choose.onclick = function () { d.close(); }; done.type = "button"; done.onclick = function () { d.close(); };
  go.append(choose, done); d.classList.add("treesheet"); d.append(what, state, lights, words.box, buttons.box, level.box, go);
  const end = watch(function (now) {
    const at = named(now, t.name);
    if (!at) { d.close(); return; }
    setText(d.querySelector("h2"), at.label); setText(what, playing(at)); setText(state, stateOf(at)); state.hidden = !state.textContent;
    setText(lights, at.built_in || ""); lights.hidden = !at.built_in;
    words.update(at); buttons.update(at); level.update(at);
  });
  d.addEventListener("close", end);
  d.showModal();
  return d;
}
