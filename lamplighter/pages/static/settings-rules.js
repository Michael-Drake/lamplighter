// Built-in lights: the pairing rules (engine/rules.py), said in plain sentences made from their data, and changed through
// ticks; what a tree's built-in lights prefer; and which looks count as which kind.
import { el, change, now, sure, field, select } from "./common.js";
import { original, saveItem, stateOf, valueOf } from "./settings-common.js";
import { button, first, form, heading, join, kept, listed, pickLooks, redraw, same, ticks, trees, values } from "./settings-parts.js";

export const title = "Built-in lights";
export const id = "rules";

const MODES = [["steady-warm-white", "steady warm white"], ["twinkle-warm-white", "twinkling warm white"], ["slow-fade-warm-white", "slowly fading warm white"],
  ["steady-multi", "steady multicolor"], ["slow-fade-multi", "slowly fading multicolor"], ["slow-switch", "flipping slowly"], ["fast-switch", "flipping fast"],
  ["slow-color-change", "changing colors slowly"], ["slow-fade", "slowly fading"]];
const KINDS = { multi: "multicolor", gold: "gold", solid: "one-color", "solid-pair": "two-color", "gold-white": "gold and white", "red-white": "red and white", "red-on-multi": "bright red" };
const FORMS = [["if_tag", "Looks that need certain lights"], ["if_mode", "Lights that need certain looks"],
  ["off_only", "Looks that need the lights off"], ["never", "Lights that are never used"], ["keep_out", "Looks that are not of a kind"]];
const RULES_MAX = 64;
let latest = null, about, list, addButton, markers = new Map(), prefer, preferMark, plain, plainMark, kinds, kindMarks = new Map();

function mode(m) { const e = MODES.find(function (x) { return x[0] === m; }); return e ? e[1] : m; }
function kind(t) { return KINDS[t] || t.replace(/-/g, " "); }
function many(v) { return Array.isArray(v) ? v : v == null ? [] : [v]; }

export function build(section, data) {
  latest = data; markers = new Map(); kindMarks = new Map();
  section.appendChild(el("p", "sub", "Some trees come with built-in lights, besides the Twinkly string. These rules say which looks go with them, and matter only for a tree whose built-in lights Lamplighter controls."));
  about = el("p", "parts-lead"); section.appendChild(about);

  heading(section, "Rules", "A look may always play with the built-in lights off.");
  list = el("div", "list"); section.appendChild(list);
  addButton = button("Add a rule", null, function () { edit(null); });
  const row = el("div", "buttons"); row.appendChild(addButton); section.appendChild(row);

  heading(section, "What the built-in lights do", "Each look takes the first of these that the rules allow.");
  prefer = el("div", "list"); section.appendChild(prefer);
  preferMark = original("day", "own_lights_default", data, { key: "modes", what: "What the built-in lights do" }); section.appendChild(preferMark);
  plain = listed({ data: data, label: "Built-in lights that only turn on and off are", read: function (d) { return plainOf(d); },
    save: function (v) { return saveItem("day", "own_lights_default", function (o) { return Object.assign({}, o, { plain: v }); }); } }, function (d) {
    const c = [[["steady-multi", "steady-warm-white", "off"], "Not said: any color"], [["steady-warm-white", "off"], "Warm white"], [["steady-multi", "off"], "Multicolor"], [["off"], "Always off"]];
    return c.some(function (x) { return same(x[0], plainOf(d)); }) ? c : c.concat([[plainOf(d), first(join(plainOf(d).map(function (m) { return m === "off" ? "off" : mode(m); }), "then"))]]);
  });
  section.appendChild(plain);
  plainMark = original("day", "own_lights_default", data, { key: "plain", what: "Built-in lights that only turn on and off" }); section.appendChild(plainMark);

  heading(section, "Kinds of looks", "The rules speak of these kinds. A look’s kinds are set in the look editor, and you can add looks to a kind here.");
  kinds = el("div", "list"); section.appendChild(kinds);
  update(data);
}

export function update(data) {
  latest = data;
  const with_ = trees(data).filter(function (t) { return t.clear_entity; }).map(function (t) { return t.label; });
  const line = !trees(data).length || data.trees.example || !with_.length ? "None of your trees has built-in lights chosen, so the rules change nothing yet. They are chosen under Trees, once Home Assistant is connected." :
    "Set up for " + join(with_) + (with_.length < trees(data).length ? ". The rules change nothing on your other trees." : ".");
  if (about.textContent !== line) about.textContent = line;
  drawRules(); drawModes(); drawKinds(); plain.update(data);
  [preferMark, plainMark].concat(Array.from(markers.values()), Array.from(kindMarks.values())).forEach(function (m) { m.update(data); });
}

// ---- a rule in words ----
export function sentence(r) {
  const looks = function (t) { return join(many(t).map(kind), "or") + " look"; };
  if (r.never) return "The built-in lights are never " + join(r.never.map(mode), "or") + ".";
  if (r.if_tag) return "A " + looks(r.if_tag) + " plays only over built-in lights that are " + join(many(r.modes).map(mode), "or") + ", or off.";
  if (r.if_mode) return "Over built-in lights that are " + join(r.if_mode.map(mode), "or") + ", only a " + looks(r.tags) + " plays.";
  if (r.off_only) return "A " + looks(r.off_only) + " plays with the built-in lights off.";
  if (r.keep_out) return join(r.keep_out) + (r.keep_out.length === 1 ? " never counts as a " : " never count as ") + kind(many(r.tag)[0]) + (r.keep_out.length === 1 ? " look." : " looks.");
  return r.said;
}
function drawRules() {
  const rules = Array.from(values(latest, "rules")).filter(function (r) { return r.note === undefined; });       // a note is nothing to check
  const off = (latest.changes || []).filter(function (c) { return c.kind === "rule" && c.state === "hidden" && c.original; });
  addButton.hidden = Array.from(values(latest, "rules")).length >= RULES_MAX;
  redraw(list, [rules, off, rules.map(function (r) { return stateOf(latest, "rule", r.id); })], function () {
    markers = new Map();
    const rows = rules.map(function (r) {
      const box = el("div", "parts-stack"), says = sentence(r), mine = stateOf(latest, "rule", r.id) === "added", buttons = el("div", "buttons"); box.appendChild(el("p", null, says));
      if (r.said && r.said !== says) box.appendChild(el("p", "note", "Why: " + r.said));
      const b = button("Change", null, function () { edit(r); }); b.dataset.place = "edit " + r.id; b.setAttribute("aria-label", "Change: " + says);
      const o = button(mine ? "Delete" : "Turn off", null, async function () {
        if (mine && !(await sure("Delete this rule?", says + " You made this rule, so it cannot be brought back.", "Delete"))) return;
        await change("hide", { kind: "rule", name: r.id });
      });
      o.dataset.place = "off " + r.id; o.setAttribute("aria-label", (mine ? "Delete: " : "Turn off: ") + says);
      const m = original("rule", r.id, latest, { what: says }); markers.set(r.id, m); buttons.append(b, o); box.append(buttons, m); return box;
    });
    off.forEach(function (c) {
      const box = el("div", "parts-stack parts-off"), says = c.original.note === undefined ? sentence(c.original) : c.original.said;
      const b = button("Turn on", null, function () { return change("back", { kind: "rule", name: c.name }); }); b.dataset.place = "off " + c.name; b.setAttribute("aria-label", "Turn on: " + says);
      const buttons = el("div", "buttons"); buttons.append(el("span", "note", "Off"), b); box.append(el("p", null, says), buttons); rows.push(box);
    });
    return rows.length ? rows : [el("p", "note", "No rules: any look goes with any built-in lights.")];
  });
}

// ---- the sheet of a rule ----
function formOf(r) { return FORMS.map(function (f) { return f[0]; }).find(function (f) { return r[f]; }); }
function edit(rule) {
  const was = rule || { if_tag: [], modes: [] }, tags = Object.keys(values(latest, "tags")).map(function (t) { return [t, first(kind(t)), values(latest, "tags")[t].said]; });
  const modes = MODES.map(function (m) { return [m[0], first(m[1])]; });
  let how, boxes, says, why, tag;
  function parts() {                                       // the ticks the chosen form needs, keeping what is ticked already
    const f = how.value, old = value(), t = old.tags, m = old.modes; boxes.replaceChildren(); boxes.tags = boxes.modes = boxes.looks = null;
    if (f === "if_tag" || f === "if_mode" || f === "off_only") boxes.tags = ticks("Kinds of looks", tags, t, told);
    if (f === "if_tag" || f === "if_mode" || f === "never") boxes.modes = ticks("The built-in lights are", modes, m, told);
    if (f === "keep_out") { boxes.looks = ticks("Looks", kept(latest).map(function (e) { return [e.name, e.name, e.note]; }), old.looks, told); boxes.looks.classList.add("parts-scroll"); }
    [f === "if_mode" ? boxes.modes : boxes.tags, f === "if_mode" ? boxes.tags : boxes.modes, boxes.looks].forEach(function (b) { if (b) boxes.appendChild(b); });
    if (f === "keep_out") boxes.appendChild(tag.field);
    told();
  }
  let last = { tags: many(was.if_tag || was.off_only || was.tags), modes: many(was.never || was.if_mode || was.modes), looks: many(was.keep_out) };
  function value() {
    if (boxes.tags) last.tags = boxes.tags.chosen(); if (boxes.modes) last.modes = boxes.modes.chosen(); if (boxes.looks) last.looks = boxes.looks.chosen();
    return last;
  }
  function made() {
    const v = value(), f = how.value;
    return f === "never" ? { never: v.modes } : f === "if_tag" ? { if_tag: v.tags, modes: v.modes } : f === "if_mode" ? { if_mode: v.modes, tags: v.tags } : f === "off_only" ? { off_only: v.tags } : { keep_out: v.looks, tag: tag.value };
  }
  function missing() {
    const v = value(), f = how.value;
    if (f !== "never" && f !== "keep_out" && !v.tags.length) return "Tick at least one kind of look.";
    if ((f === "never" || f === "if_tag" || f === "if_mode") && !v.modes.length) return "Tick at least one setting of the built-in lights.";
    return f === "keep_out" && !v.looks.length ? "Tick at least one look." : "";
  }
  function told() { says.textContent = missing() || sentence(made()); }
  form(rule ? "Change a rule" : "A new rule", function (body) {
    how = select(FORMS, formOf(was)); boxes = el("div", "parts-form"); says = el("p", "parts-lead"); says.setAttribute("aria-live", "polite");
    tag = select(tags, many(was.tag)[0] || tags[0][0]); tag.field = field("Never count as", tag); tag.addEventListener("change", told);
    why = el("input"); why.type = "text"; why.maxLength = 300; why.autocomplete = "off"; why.value = rule ? was.said : "";
    how.addEventListener("change", parts);
    body.append(field("What the rule is about", how), boxes, el("h3", null, "In words"), says, field("Why", why, "Shown with the rule. You can leave it empty."));
    parts();
  }, function () {
    const no = missing(); if (no) throw new Error(no);
    const v = made(), id_ = rule ? rule.id : newId();
    if (v.keep_out) {
      const inside = v.keep_out.filter(function (n) { return (values(latest, "tags")[v.tag].looks || []).indexOf(n) >= 0; });
      if (inside.length) throw new Error(join(inside) + (inside.length === 1 ? " was" : " were") + " added to that kind below. Take it out there first.");
    }
    return change("save", { kind: "rule", name: id_, value: Object.assign({ id: id_, date: rule ? rule.date : (now && now.clock ? now.clock.date : new Date().toISOString().slice(0, 10)), said: why.value.trim() || sentence(v) }, v) });
  });
}
function newId() {
  const used = Array.from(values(latest, "rules")).map(function (r) { return r.id; }).concat((latest.changes || []).map(function (c) { return c.name; }));
  let n = 1; while (used.indexOf("mine-" + n) >= 0) n++; return "mine-" + n;
}

// ---- what the built-in lights do, in order; off is always the last resort ----
function plainOf(d) { return valueOf(d, "day", "own_lights_default", "plain") || ["steady-multi", "steady-warm-white", "off"]; }
function modesOf(d) { return (valueOf(d, "day", "own_lights_default", "modes") || ["steady-multi", "steady-warm-white", "twinkle-warm-white", "off"]).filter(function (m) { return m !== "off"; }); }
function saveModes(edit_) {
  return saveItem("day", "own_lights_default", function (o) { const v = ((o && o.modes) || []).filter(function (m) { return m !== "off"; }); return Object.assign({}, o, { modes: edit_(v).concat(["off"]) }); });
}
function drawModes() {
  const all = modesOf(latest);
  redraw(prefer, all, function () {
    const rows = all.map(function (m, i) {
      const row = el("div", "parts-row"), b = el("div", "buttons"), words = first(mode(m)); row.appendChild(el("span", "parts-name", (i + 1) + ". " + words));
      function move(by) { return saveModes(function (v) { const at = v.indexOf(m), to = at + by; if (at < 0 || to < 0 || to >= v.length) return v; v.splice(at, 1); v.splice(to, 0, m); return v; }); }
      const up = button("Up", null, function () { return move(-1); }), down = button("Down", null, function () { return move(1); }), out = button("Remove", null, function () { return saveModes(function (v) { return v.filter(function (x) { return x !== m; }); }); });
      up.dataset.place = "up " + m; down.dataset.place = "down " + m; out.dataset.place = "out " + m; up.disabled = i === 0; down.disabled = i === all.length - 1;
      up.setAttribute("aria-label", words + ": up"); down.setAttribute("aria-label", words + ": down"); out.setAttribute("aria-label", "Remove " + words.toLowerCase());
      b.append(up, down, out); row.appendChild(b); return row;
    });
    rows.push(el("p", null, (all.length + 1) + ". Off, when nothing above fits"));
    const rest = MODES.filter(function (m) { return all.indexOf(m[0]) < 0; });
    if (rest.length) {
      const row = el("div", "parts-add"), pick = select(rest.map(function (m) { return [m[0], first(m[1])]; }), rest[0][0]);
      const b = button("Add", null, function () { const m = pick.value; return saveModes(function (v) { return v.indexOf(m) < 0 ? v.concat([m]) : v; }); });
      b.dataset.place = "add"; row.append(field("Another one", pick), b); rows.push(row);
    }
    return rows;
  });
}

// ---- the kinds ----
function keptOut(t) { return [].concat.apply([], Array.from(values(latest, "rules")).filter(function (r) { return r.keep_out && many(r.tag)[0] === t; }).map(function (r) { return r.keep_out; })); }
function drawKinds() {
  const tags = values(latest, "tags"), looks = kept(latest);
  const rows = Object.keys(tags).map(function (t) {
    const no = keptOut(t), more = tags[t].looks || [];
    return [t, tags[t].said || "", looks.filter(function (e) { return no.indexOf(e.name) < 0 && ((e.tags || []).indexOf(t) >= 0 || more.indexOf(e.name) >= 0); }).map(function (e) { return e.name; }), stateOf(latest, "tag", t)];
  });
  redraw(kinds, rows, function () {
    kindMarks = new Map();
    return rows.map(function (r) {
      const box = el("div", "parts-stack"), name = first(kind(r[0])), b = button("Add looks", null, function () { return more(r[0]); });
      const m = original("tag", r[0], latest, { what: name }); kindMarks.set(r[0], m);
      b.dataset.place = "kind " + r[0]; b.setAttribute("aria-label", "Add looks to " + name.toLowerCase());
      box.append(el("h3", null, name)); if (r[1]) box.appendChild(el("p", "note", r[1]));
      box.append(el("p", null, r[2].length ? join(r[2]) : "No look yet."), b, m); return box;
    });
  });
}
function more(t) {
  const had = values(latest, "tags")[t].looks || [], no = keptOut(t);
  const rows = kept(latest).map(function (e) {
    const own = (e.tags || []).indexOf(t) >= 0, out = no.indexOf(e.name) >= 0;
    return [e.name, out ? "A rule above keeps it out" : own ? "Set in the look itself" : e.note, own || out];
  });
  const kept_ = had.filter(function (n) { return !rows.some(function (r) { return r[0] === n && !r[2]; }); });              // hidden just now, or of this kind anyway
  pickLooks(first(kind(t)), "Tick the looks that count as this kind.", rows, had, function (names) {
    return saveItem("tag", t, function (v) { const out = Object.assign({}, v), l = names.concat(kept_.filter(function (n) { return names.indexOf(n) < 0; })); if (l.length) out.looks = l; else delete out.looks; return out; });
  });
}
