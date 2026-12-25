// Settings, Trees: each tree's name, height, address and brightness, what its string says of itself, and letting it go.
import { el, q, act, change, watch, now, say, busy, sure, field } from "./common.js";
import { setting } from "./settings-common.js";
import { forget } from "./lights.js";
import { MAIN, MODES, empty, fill, lights, linked } from "./own-lights.js";

export const title = "Trees", id = "trees";

const NO_MAP = "It has no bulb map, so looks are drawn on a made-up tree shape. To make one, open the string in the Twinkly app and map it with the phone’s camera (Layout). Lamplighter picks it up by itself.";
const rows = new Map();                      // tree name -> its row
let list, none, more, latest;

function live(name) { return ((now && now.trees) || []).find(function (t) { return t.name === name; }) || null; }
function put(node, text) { if (node.textContent !== text) node.textContent = text; }
function entry(name) { return latest.trees.trees.find(function (t) { return t.name === name; }) || {}; }

function row(t) {
  const name = t.name, box = el("details", "tree-row"), head = el("summary"), label = el("span", "tree-name"), brief = el("span", "note");
  head.append(label, brief);
  const body = el("div", "tree-body"), problem = el("p", "bad"), facts = el("dl", "facts"), notes = el("div", "tree-notes");
  problem.hidden = true;
  const named = setting({ data: latest, label: "Name", maxlength: 40, read: function () { return entry(name).label; },
    save: async function (v) {
      if (!v) throw new Error("A tree needs a name.");
      const same = latest.trees.trees.find(function (o) { return o.name !== name && o.label.toLowerCase() === v.toLowerCase(); });
      if (same) throw new Error("Another tree is called “" + same.label + "”. Give this one its own name.");
      return change("tree-rename", { tree: name, label: v });
    } });
  const bright = setting({ data: latest, type: "slider", label: "Brightness", min: 0, max: 100, step: 1, unit: "%",
    read: function () { const n = live(name); return n ? n.brightness : null; },
    save: function (v) { return act(name, "brightness", { level: v }); } });
  bright.hidden = !live(name);
  const height = setting({ data: latest, type: "number", label: "Height", unit: "feet", min: 1, max: 40, optional: true,
    note: "Used only to draw your trees beside each other at the right size. Leave it empty if you do not know.",
    read: function () { const h = entry(name).height_ft; return h == null ? null : h; },
    save: function (v) { return change("tree-change", { tree: name, height_ft: v }); } });
  const address = setting({ data: latest, label: "Address", note: "Where the string is on your network. If your router moves it, Lamplighter looks for it by itself.",
    read: function () { return entry(name).host; },
    save: function (v) { return change("tree-change", { tree: name, host: v }); }, done: function () { forget(name); } });
  address.input.inputMode = "url"; address.input.autocapitalize = "none"; address.input.spellcheck = false;

  const own = ownLights(name);

  const buttons = el("div", "buttons"), again = el("button", null, "Read the string again"), gone = el("button", "bad", "Remove this tree");
  again.type = gone.type = "button"; buttons.append(again, gone);
  again.onclick = function () {
    busy(again, async function () { await change("tree-change", { tree: name, host: entry(name).host }); forget(name); address.fail(""); say("Read again"); });
  };
  gone.onclick = async function () {
    const who = entry(name).label;
    if (!await sure("Remove " + who + "?", "Lamplighter stops playing on it, and the string goes back to what it did before. The tree’s settings are remembered: add a tree with the same name and they are back.", "Remove")) return;
    busy(gone, async function () { await change("tree-remove", { tree: name }); say(who + " is removed"); q("add-tree").focus(); });
  };
  body.append(problem, named, bright, height, address, own.box, facts, notes, buttons);
  box.append(head, body);

  const r = { box: box };
  r.news = function () {                     // what the tree does now, every two seconds
    const n = live(name), e = entry(name);
    put(label, e.label || "");
    put(brief, !n ? e.leds + " bulbs" : n.problem ? "Needs a look" : [n.look && n.on ? "Playing " + n.look : n.said, n.brightness + "%"].filter(Boolean).join(" · "));
    brief.classList.toggle("bad", !!(n && n.problem));
    put(problem, (n && n.problem) || ""); problem.hidden = !problem.textContent;
    bright.hidden = !n; if (n) bright.update(latest);
    const said = ((n && n.notes) || []).slice();
    if (!e.layout && !said.some(function (s) { return s.includes("bulb map"); })) said.push(NO_MAP);
    if (notes.dataset.said !== said.join("\n")) { notes.dataset.said = said.join("\n"); notes.replaceChildren.apply(notes, said.map(function (s) { return el("p", "note", s); })); }
  };
  r.update = function () {
    const e = entry(name);
    [named, height, address].forEach(function (s) { s.update(latest); });
    own.update();
    facts.replaceChildren();
    // `device` is the string in a few words: its model, bulbs and firmware
    [["The string", e.device || e.leds + " bulbs"], ["Bulb map", e.layout ? "Read from the string" : "None yet"]].forEach(function (p) {
      const d = el("div"); d.append(el("dt", null, p[0]), el("dd", null, p[1])); facts.appendChild(d);
    });
    r.news();
  };
  return r;
}

// The tree's own built-in lights: which, from Home Assistant's list, and which of their modes is which.
let known = [], was = null;                  // the lights to pick from; whether Home Assistant was there at the last look
function ownLights(name) {
  const box = el("div", "tree-own"), pick = empty(), modes = el("details"), told = el("p", "note"), why = el("p", "bad");
  const about = "Lamplighter turns them on and off, or changes their mode, to go with each look.";
  const choice = field("Built-in lights", pick, about), some = el("div", "own-modes"), selects = {};
  why.setAttribute("role", "alert"); why.hidden = true;
  modes.append(el("summary", null, "Which mode is which"), el("p", "note", "Lamplighter matched these by their names. Correct one that is wrong; the first three matter most."), some);
  box.append(choice, told, why, modes);
  async function save(values) {
    why.hidden = true;
    try { await change("tree-change", Object.assign({ tree: name }, values)); say("Saved"); }
    catch (e) { why.textContent = e.message; why.hidden = false; }
    out.update();
  }
  pick.onchange = function () { save({ clear_entity: pick.value || null }); };
  MODES.forEach(function (m, i) {
    const s = selects[m[0]] = empty(); some.appendChild(field(m[1], s)); if (i === MAIN - 1) some.appendChild(el("p", "note", "Most looks do not go with the rest:"));
    s.onchange = function () {
      const next = {}; MODES.forEach(function (o) { const v = selects[o[0]].value; if (v) next[o[0]] = v; });
      save({ clear_modes: next });
    };
  });
  const out = { box: box, update: function () {
    const e = entry(name), light = known.find(function (l) { return l.entity === e.clear_entity; }), there = linked(now);
    const have = e.clear_modes && typeof e.clear_modes === "object" ? e.clear_modes : e.clear_modes === true && light ? light.match : {};
    if (document.activeElement !== pick) fill(pick, known, e.clear_entity);
    choice.hidden = !there && !e.clear_entity; pick.disabled = !there;
    put(told, there ? "" : e.clear_entity ? "Home Assistant is not there just now, so this cannot be changed." : "A light or plug of Home Assistant can follow the looks as this tree\u2019s built-in lights. Connect it first, under Home Assistant on this page.");
    told.hidden = !told.textContent;
    const names = light ? light.modes : [];
    modes.hidden = !there || !e.clear_entity || !names.length;
    const key = JSON.stringify([names, have]); if (key === out.key || some.contains(document.activeElement)) return;
    out.key = key;
    MODES.forEach(function (m) {
      const s = selects[m[0]], all = names.concat(have[m[0]] && !names.includes(have[m[0]]) ? [have[m[0]]] : []);
      s.replaceChildren.apply(s, [["", "It has none"]].concat(all.map(function (n) { return [n, n]; })).map(function (p) { const o = el("option", null, p[1]); o.value = p[0]; return o; }));
      s.value = have[m[0]] || "";
    });
  } };
  some.addEventListener("focusout", function () { setTimeout(out.update); });
  return out;
}
function homeAssistant(d) {
  const is = linked(d); if (is === was) return; was = is;
  if (is) lights(true).then(function (list) { known = list; rows.forEach(function (r) { r.update(); }); });
  else rows.forEach(function (r) { r.update(); });
}

export function build(section, data) {
  latest = data;
  none = el("p", "sub", "No tree yet. Add the first one and the lights come on.");
  list = el("div", "list tree-list");
  more = el("a", "button", "Add a tree"); more.href = "setup"; more.id = "add-tree";
  const line = el("div", "buttons"); line.appendChild(more);
  section.append(none, list, line);
  update(data);
  if (rows.size === 1) rows.values().next().value.box.open = true;
  watch(function (d) { homeAssistant(d); rows.forEach(function (r) { r.news(); }); });
}

export function update(data) {
  latest = data;
  const trees = data.trees.example ? [] : data.trees.trees;      // the example trees are nobody's
  rows.forEach(function (r, name) { if (!trees.some(function (t) { return t.name === name; })) { r.box.remove(); rows.delete(name); } });
  trees.forEach(function (t, i) {
    if (!rows.has(t.name)) rows.set(t.name, row(t));
    const r = rows.get(t.name);
    if (list.children[i] !== r.box) list.insertBefore(r.box, list.children[i] || null);
    r.update();
  });
  none.hidden = trees.length > 0; list.hidden = !trees.length;
  more.className = trees.length ? "button" : "button main";
}
