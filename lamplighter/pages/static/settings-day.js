// The day: when the trees are on, how the evening ends, how long a look plays, how often looks repeat, each tree's
// favorites, the looks left out, the time zone, and today's schedule as these settings make it.
import { el, get, change, say, watch, now, field, select } from "./common.js";
import { setting, original, saveItem, valueOf } from "./settings-common.js";
import { clock, heading, form, join, kept, listed, long, minuteOf, pickLooks, redraw, same, trees, values, withValue, button } from "./settings-parts.js";

export const title = "The day";
export const id = "day";

const ALWAYS = 96;                         // the most slots two trees may share in a day: more than a day has
const DAYS_MAX = 100;                      // the most days when only favorites play
let latest = null, live = [], rows = new Map(), favorites, noTrees, one, days, dayAdd, out, zone, inStep, shared;

function day(name, key) { return valueOf(latest, "day", name, key); }
function add(section, box) { section.appendChild(box); live.push(box); return box; }
function marker(section, name, what, key) { return add(section, original("day", name, latest, { what: what, key: key })); }

export function build(section, data) {
  latest = data; live = []; rows = new Map();
  heading(section, "On and off");
  const times = el("div", "parts-pair"); section.appendChild(times);
  add(times, setting({ kind: "day", name: "on", key: "at", data: data, type: "time", label: "The trees come on", put: function (v) { return inOrder({ on: v }); } }));
  add(times, setting({ kind: "day", name: "off", key: "at", data: data, type: "time", label: "The trees go off", put: function (v) { return inOrder({ off: v }); } }));

  heading(section, "The end of the evening", "Every tree ends the evening with this look. It starts at a time between these two, different from day to day, and plays until the trees go off.");
  add(section, listed({ kind: "day", name: "ending", key: "look", data: data, label: "Last look of the evening" }, endings));
  const span = el("div", "parts-pair"); section.appendChild(span);
  add(span, setting({ kind: "day", name: "ending", key: "from", data: data, type: "time", label: "Starts no earlier than", put: function (v) { return inOrder({ from: v }); } }));
  add(span, setting({ kind: "day", name: "ending", key: "to", data: data, type: "time", label: "Starts no later than", put: function (v) { return inOrder({ to: v }); } }));

  heading(section, "How long a look plays");
  const lengths = el("div", "parts-pair"); section.appendChild(lengths);
  add(lengths, listed({ data: data, label: "At least", read: function (d) { return valueOf(d, "day", "slots", "shortest"); },
    save: function (v) { return saveItem("day", "slots", function (s) { s.shortest = v; s.longest = Math.max(v, s.longest); return s; }); } }, lengthsOf("shortest")));
  add(lengths, listed({ data: data, label: "At most", read: function (d) { return valueOf(d, "day", "slots", "longest"); },
    save: function (v) { return saveItem("day", "slots", function (s) { s.longest = v; s.shortest = Math.min(v, s.shortest); return s; }); } }, lengthsOf("longest")));
  marker(section, "slots", "How long a look plays");

  heading(section, "Repeats");
  add(section, setting({ kind: "day", name: "repeats", key: "back_to_back", data: data, type: "checkbox", label: "A tree may play the same look twice in a row" }));
  shared = add(section, listed({ kind: "day", name: "shared", key: "most_a_day", data: data, label: "Two trees may show the same look",
    note: "The last look of the evening is on every tree and does not count." }, function (d) {
    const few = [0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 24, ALWAYS].map(function (n) { return [n, times_a_day(n)]; });
    return withValue(few, valueOf(d, "day", "shared", "most_a_day"), times_a_day);
  }));

  heading(section, "Favorites", "A tree's favorites play more often than its other looks, and by themselves on the days you name.");
  noTrees = el("p", "note", "Add a tree first, then choose its favorites here."); favorites = el("div", "list"); section.append(noTrees, favorites);
  marker(section, "staples", "Favorites");

  heading(section, "Days when only favorites play", "For a party or a holiday. A tree without favorites keeps its usual schedule, and the evening ends with its last look.");
  days = el("div", "list"); section.appendChild(days);
  dayAdd = el("input"); dayAdd.type = "date";
  const row = el("div", "parts-add"), b = button("Add this day", null, addDay); row.append(field("Another day", dayAdd), b); section.appendChild(row);
  marker(section, "staples_only", "Days when only favorites play");
  inStep = add(section, setting({ kind: "day", name: "staples", key: "in_step", data: data, type: "checkbox", marker: false, label: "On those days, the trees change to the next favorite together",
    read: function (d) { return !!valueOf(d, "day", "staples", "in_step"); } }));

  heading(section, "Looks left out", "The schedule never chooses these. You can still pick them yourself.");
  out = el("div", "panel parts-stack"); section.appendChild(out);
  marker(section, "leave_out", "Looks left out");

  heading(section, "Time zone");
  zone = el("div", "panel parts-stack"); section.appendChild(zone);
  marker(section, "time_zone", "Time zone");

  heading(section, "Today, with these settings");
  one = schedule(section);
  update(data);
  watch(function (n, was) {
    if (!was || was.version !== n.version || was.making !== n.making || !was.clock || was.clock.date !== n.clock.date) one.read(n);
    one.now(n); drawZone();
    if (!was || was.clock.date !== n.clock.date) drawDays();
  });
}

export function update(data) {
  latest = data;
  live.forEach(function (box) { box.update(data); });
  shared.hidden = inStep.hidden = trees(data).length < 2;
  drawFavorites(); drawDays(); drawOut(); drawZone();
}

// ---- the times ----
function inOrder(tried) {
  const t = Object.assign({ on: day("on", "at"), off: day("off", "at"), from: day("ending", "from"), to: day("ending", "to") }, tried);
  const m = {}; Object.keys(t).forEach(function (k) { m[k] = minuteOf(t[k]); });
  if (m.on >= m.off) throw new Error("The trees come on before they go off, both on the same day.");
  if (m.on >= m.from) throw new Error("The trees come on before the evening's last look starts, at " + clock(m.from) + ".");
  if (m.from > m.to) throw new Error("The earliest start is not after the latest one, " + (tried.from ? clock(m.to) : clock(m.from)) + (tried.from ? "." : " is the earliest."));
  if (m.to >= m.off) throw new Error("The last look starts before the trees go off, at " + clock(m.off) + ".");
  return Object.values(tried)[0];
}
// A look of one season would be out of place on most evenings, so the last look is one that plays all year.
function endings(d) {
  const all = kept(d).filter(function (e) { return !e.season && !(e.skips || []).length; }).map(function (e) { return [e.name, e.name]; });
  const there = Array.from(values(d, "looks")).some(function (e) { return e.name === valueOf(d, "day", "ending", "look"); });
  return withValue(all, valueOf(d, "day", "ending", "look"), function (n) { return n + (there ? "" : " (removed)"); });
}
function lengthsOf(key) {
  return function (d) {
    const step = valueOf(d, "day", "slots", "step") || 15, all = [];
    for (let m = step; m <= 24 * 60; m += m < 240 ? step : 60) all.push([m, long(m)]);
    return withValue(all, valueOf(d, "day", "slots", key), long).sort(function (a, b) { return a[0] - b[0]; });
  };
}
function times_a_day(n) { return n === 0 ? "Never" : n >= ALWAYS ? "As often as it happens" : n === 1 ? "Once a day at most" : n + " times a day at most"; }

// ---- favorites ----
const OFTEN = [[1, "As often as other looks"], [1.5, "Half again as often"], [2, "Twice as often"], [3, "3 times as often"], [4, "4 times as often"], [5, "5 times as often"]];
function mine(tree) { return ((day("staples") || {})[tree] || {}).looks || []; }
function drawFavorites() {
  const all = latest.trees && latest.trees.example ? [] : trees(latest), names = all.map(function (t) { return t.name; });
  rows.forEach(function (r, n) { if (names.indexOf(n) < 0) { r.remove(); rows.delete(n); } });
  all.forEach(function (t) {
    let r = rows.get(t.name);
    if (!r) {
      r = el("div", "parts-stack"); rows.set(t.name, r);
      r.head = el("h4"); r.words = el("p"); r.from = el("p", "note");
      r.pick = button("Choose favorites", null, function () { choose(t.name); });
      r.often = listed({ kind: "day", name: "staples", key: [t.name, "weight"], data: latest, marker: false, label: "They play",
        read: function (d) { const s = valueOf(d, "day", "staples", t.name); return (s && s.weight) || 1.5; } }, function (d) {
        const s = valueOf(d, "day", "staples", t.name);
        return withValue(OFTEN, (s && s.weight) || 1.5, function (n) { return n + " times as often"; });
      });
      r.append(r.head, r.words, r.from, r.often, r.pick); favorites.appendChild(r);
    }
    const looks = mine(t.name), ex = example(t.label);
    r.head.textContent = r.label = t.label; r.words.textContent = looks.length ? join(looks) : "No favorites";
    r.pick.setAttribute("aria-label", "Choose favorites for " + t.label);
    r.from.hidden = !ex; r.from.textContent = !ex ? "" : looks.length ? "These play in place of the example's favorites." : "Its favorites come from the example tastes. Choose some here to use your own.";
    if (!looks.length && ex) r.words.textContent = "The example's favorites";
    r.often.hidden = !looks.length; r.often.update(latest);
  });
  favorites.hidden = !all.length; noTrees.hidden = !!all.length;
}
function example(label) {                  // whether the example gives this tree favorites
  const e = latest.example || {}; return !!e.on && (e.tastes || []).some(function (t) { return t.tree === label; });
}
function choose(tree) {
  const chosen = mine(tree), left = day("leave_out", "looks") || [];
  const looks = kept(latest).map(function (e) { const no = left.indexOf(e.name) >= 0 && chosen.indexOf(e.name) < 0; return [e.name, no ? "Left out of the schedule" : e.note, no]; });
  pickLooks("Favorites for " + rows.get(tree).label, "", looks, chosen, function (names) {
    if (same(names, chosen)) return null;
    return saveItem("day", "staples", function (s) {
      s = s || {};
      if (names.length) s[tree] = Object.assign({ weight: 1.5 }, s[tree], { looks: names }); else delete s[tree];
      return s;
    });
  });
}

// ---- days when only favorites play ----
function dayWords(iso) { return new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", { timeZone: "UTC", weekday: "long", month: "long", day: "numeric", year: "numeric" }); }
function drawDays() {
  const list = day("staples_only") || [], today = now && now.clock ? now.clock.date : "", label = {};
  trees(latest).forEach(function (t) { label[t.name] = t.label; });
  redraw(days, [list, today, label], function () {
    if (!list.length) return [el("p", "note", "None yet.")];
    return list.map(function (e, i) {
      const r = el("div", "parts-row"), w = el("div"), who = (e.trees || []).map(function (t) { return label[t] || t; });
      w.appendChild(el("span", "parts-name", dayWords(e.date)));
      const more = [e.date < today ? "It is over" : "", who.length ? "Only " + join(who) : "", e.from ? "From " + clock(minuteOf(e.from)) : "", e.ending === false ? "To the end of the evening" : ""].filter(Boolean);
      if (more.length) w.appendChild(el("span", "note", more.join(". ")));
      const b = button("Remove", null, function () { return saveItem("day", "staples_only", function (v) { return v.filter(function (x) { return !same(x, e); }); }); });
      b.dataset.place = "day" + i; b.setAttribute("aria-label", "Remove " + dayWords(e.date)); r.append(w, b); return r;
    });
  });
}
async function addDay() {
  const v = dayAdd.value, list = day("staples_only") || [];
  if (!v) throw new Error("Choose a day first.");
  if (now && now.clock && v < now.clock.date) throw new Error("That day is over. Choose today or a later one.");
  if (list.some(function (e) { return e.date === v; })) throw new Error("That day is on the list already.");
  if (list.length >= DAYS_MAX) throw new Error("There are " + DAYS_MAX + " days already, the most there can be. Remove one first.");
  await saveItem("day", "staples_only", function (l) { return (l || []).concat([{ date: v }]).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; }); });
  dayAdd.value = ""; say("Saved");
}

// ---- looks left out ----
function drawOut() {
  const names = day("leave_out", "looks") || [];
  redraw(out, names, function () {
    const b = button("Choose looks to leave out", null, function () {
      const left = day("leave_out", "looks") || [], ends = day("ending", "look"), fav = {};
      trees(latest).forEach(function (t) { mine(t.name).forEach(function (n) { (fav[n] = fav[n] || []).push(t.label); }); });
      const all = kept(latest).map(function (e) {
        const no = left.indexOf(e.name) < 0 && fav[e.name];
        return [e.name, no ? "A favorite of " + join(fav[e.name]) : e.name === ends ? "The last look of the evening; it still ends the evening" : e.note, !!no];
      });
      const gone = left.filter(function (n) { return !all.some(function (a) { return a[0] === n; }); });       // hidden just now: they stay left out
      pickLooks("Looks left out", "Tick a look to keep it out of the schedule.", all, left, function (chosen) {
        return saveItem("day", "leave_out", function (v) { return Object.assign({}, v, { looks: chosen.concat(gone) }); });
      });
    });
    b.dataset.place = "out"; return [el("p", null, names.length ? join(names) : "None: every look may play."), b];
  });
}

// ---- the time zone ----
function here() { try { return Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) { return ""; } }
function zoneName(z) { return z.replace(/_/g, " "); }
// The one the first setup found, where the computer has none of its own. It is nobody's change.
function foundZone() { return (now && now.zone_found) || null; }
function drawZone() {
  if (!zone || !latest) return;
  const z = day("time_zone") || foundZone(), at = now && now.clock ? clock(now.clock.minute) : "";
  if (!zone.words) {
    zone.words = el("p"); zone.at = el("p", "note"); zone.append(zone.words, zone.at, button("Change the time zone", null, chooseZone));
  }
  const w = z ? zoneName(z) : "This computer's", t = at ? "For the trees it is " + at + " now." : "";
  if (zone.words.textContent !== w) zone.words.textContent = w;
  if (zone.at.textContent !== t) zone.at.textContent = t;
}
function chooseZone() {
  const was = day("time_zone") || null, found = foundZone(), all = [[null, found ? zoneName(found) : "This computer's"]];
  let known = []; try { known = Intl.supportedValuesOf("timeZone"); } catch (e) { /* an old browser: the list is short */ }
  Array.from(new Set(known.concat(here() || [], was || []))).sort().forEach(function (z) { if (z !== found || z === was) all.push([z, zoneName(z)]); });
  let picked = was;
  form("Time zone", function (body) {
    const find = el("input"), list = el("fieldset", "parts-ticks parts-scroll"), none = el("p", "note", "No time zone has these words."); none.hidden = true;
    find.type = "search"; find.autocomplete = "off"; list.appendChild(el("legend", null, "Time zones"));
    const labels = all.map(function (z) {
      const l = el("label", "check"), i = el("input"); i.type = "radio"; i.name = "time-zone"; i.checked = z[0] === was;
      i.addEventListener("change", function () { picked = z[0]; }); l.append(i, el("span", null, z[1])); l.about = z[1].toLowerCase(); list.appendChild(l); return l;
    });
    find.addEventListener("input", function () {
      const w = find.value.toLowerCase().replace(/_/g, " ").split(/\s+/).filter(Boolean); let n = 0;
      labels.forEach(function (l) { const hit = w.every(function (x) { return l.about.indexOf(x) >= 0; }); l.hidden = !hit; if (hit) n++; });
      none.hidden = n > 0;
    });
    body.append(field("Find a city", find, "Like Paris, Lima or Tokyo."), list, none);
  }, function () { return picked === was ? null : change("save", { kind: "day", name: "time_zone", value: picked }); });
}

// ---- today, as these settings make it ----
function schedule(section) {
  const line = el("p", "note"), pick = select([], null), choice = field("Tree", pick), list = el("ol", "parts-today"), problems = el("p", "note"); line.setAttribute("role", "status");
  let doc = null, minute = null, asked = 0;
  section.append(line, choice, list, problems); choice.hidden = true; line.textContent = "Reading today's schedule…";
  pick.addEventListener("change", draw);
  function draw() {
    if (!doc) return;
    const who = doc.trees || [], many = who.length > 3;
    if (!same(who.map(function (t) { return [t.name, t.label]; }), pick.about)) {
      const was = pick.value; pick.about = who.map(function (t) { return [t.name, t.label]; });
      pick.replaceChildren.apply(pick, who.map(function (t) { const o = el("option", null, t.label); o.value = t.name; return o; }));
      if (who.some(function (t) { return t.name === was; })) pick.value = was; else pick.selectedIndex = 0;
    }
    choice.hidden = !many;
    const last = {}, slots = [];
    (doc.day.slots || []).forEach(function (s) {
      const rowsNow = (s.trees || who.map(function (t) { return { tree: t.name, who: t.label, look: null }; }))
        .filter(function (t) { const was = last[t.tree]; last[t.tree] = t.look; return t.look !== was && (!many || t.tree === pick.value); });
      if (rowsNow.length) slots.push([s, rowsNow]);
    });
    let playing = -1; slots.forEach(function (s, i) { if (minute != null && s[0].minute <= minute) playing = i; });
    redraw(list, [slots, playing], function () {
      return slots.map(function (s, i) {
        const li = el("li"), what = el("div"), off = s[1].every(function (t) { return !t.look; }); li.appendChild(el("span", "parts-time", s[0].time)); li.appendChild(what);
        if (off) what.appendChild(el("div", null, "Off"));
        else s[1].forEach(function (t) { const d = el("div"); if (who.length > 1 && !many) d.append(el("span", "note", t.who), " "); d.append(t.look || "Off"); what.appendChild(d); });
        if (i === playing) { li.setAttribute("aria-current", "time"); li.appendChild(el("span", "parts-now", "Now")); }
        return li;
      });
    });
  }
  return {
    now: function (n) { const m = n.clock ? n.clock.minute : null; if (m !== minute) { minute = m; draw(); } },
    read: async function (n) {
      const mineNow = ++asked;
      line.textContent = n.making ? "Today's schedule is being made…" : line.textContent;
      list.classList.toggle("parts-old", !!n.making);
      if (n.making) return;
      try {
        const d = await get("book.json"); if (mineNow !== asked) return;
        doc = d; draw();
        const made = !d.day.file || /^days\.json/.test(d.day.file);
        line.textContent = made ? "This is what the trees play today. It changes when a setting above does." : "Today has a schedule written by hand, so these settings show from the next day without one.";
        if (d.no_trees || !(d.trees || []).length) line.textContent = "Add a tree to see its day here.";
        const p = d.day.problems || []; problems.textContent = p.join(" "); problems.hidden = !p.length;
      } catch (e) { if (mineNow === asked) line.textContent = e.message; }
    },
  };
}
