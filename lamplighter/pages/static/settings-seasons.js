// Seasons: spans of the year that looks may belong to. Each end is a day of a month, or the nth weekday of a month with
// days after it, as engine/settings.py reads them; the dates in words here are worked out the way the engine does.
import { el, change, watch, now, sure, field, select } from "./common.js";
import { original, stateOf } from "./settings-common.js";
import { button, called, count, form, redraw, values } from "./settings-parts.js";

export const title = "Seasons";
export const id = "seasons";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
const NTH = [[1, "1st"], [2, "2nd"], [3, "3rd"], [4, "4th"], [5, "5th (a week after the 4th)"]];
const LAST = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];          // not February 29: most years have none
const SEASONS_MAX = 16, DAY = 86400000;
let latest = null, nowLine, list, addButton, markers = new Map();

export function build(section, data) {
  latest = data; markers = new Map();
  section.appendChild(el("p", "sub", "A look may belong to a season and play only then, or sit a season out. A look with neither plays all year. You choose this for each look, in the look editor."));
  nowLine = el("p", "parts-lead"); section.appendChild(nowLine);
  list = el("div", "list"); section.appendChild(list);
  addButton = button("Add a season", null, function () { edit(null); });
  const row = el("div", "buttons"); row.appendChild(addButton); section.appendChild(row);
  update(data);
  watch(function (n, was) { if (!was || was.clock.date !== n.clock.date) draw(); });
}
export function update(data) { latest = data; draw(); markers.forEach(function (m) { m.update(data); }); }

// ---- dates, as the engine counts them ----
function utc(y, m, d) { return Date.UTC(y, m - 1, d); }
export function dateOf(end, year) {
  if (typeof end === "string") { const p = end.split("-"); return utc(year, +p[0], +p[1]); }
  const one = utc(year, end.month, 1), weekday = (new Date(one).getUTCDay() + 6) % 7;                    // Monday is 0
  return one + DAY * ((WEEKDAYS.indexOf(end.weekday) - weekday + 7) % 7 + 7 * (end.nth - 1) + (end.days_after || 0));
}
// [first day, last day] of the span that holds `day`, else of the next one to begin
export function span(season, day) {
  const year = new Date(day).getUTCFullYear();
  for (const y of [year - 1, year]) {
    const a = dateOf(season.from, y); let b = dateOf(season.to, y); if (b < a) b = dateOf(season.to, y + 1);
    if (a <= day && day <= b) return [a, b];
  }
  let a = dateOf(season.from, year); if (a < day) a = dateOf(season.from, year + 1);
  const y = new Date(a).getUTCFullYear(), b = dateOf(season.to, y); return [a, b >= a ? b : dateOf(season.to, y + 1)];
}
function today() { const d = now && now.clock ? now.clock.date.split("-").map(Number) : null, t = new Date(); return d ? utc(d[0], d[1], d[2]) : utc(t.getFullYear(), t.getMonth() + 1, t.getDate()); }
function words(ms) { return new Date(ms).toLocaleDateString("en-US", { timeZone: "UTC", weekday: "long", month: "long", day: "numeric", year: "numeric" }); }
function rule(end) {
  if (typeof end === "string") { const p = end.split("-"); return MONTHS[+p[0] - 1] + " " + +p[1]; }
  const n = end.days_after || 0, nth = ["", "1st", "2nd", "3rd", "4th", "5th"][end.nth], day = "the " + nth + " " + called(end.weekday) + " of " + MONTHS[end.month - 1];
  return n ? count(Math.abs(n), "day", "days") + (n > 0 ? " after " : " before ") + day : day;
}
function belongs(name) {
  const looks = Array.from(values(latest, "looks"));
  return [looks.filter(function (e) { return e.season === name; }).length, looks.filter(function (e) { return (e.skips || []).indexOf(name) >= 0; }).length];
}

// ---- the list ----
function draw() {
  const seasons = values(latest, "seasons"), day = today(), names = Object.keys(seasons);
  const gone = (latest.changes || []).filter(function (c) { return c.kind === "season" && c.state === "hidden"; }).map(function (c) { return c.name; });
  const spans = names.map(function (n) { return span(seasons[n], day); }), on = names.filter(function (n, i) { return spans[i][0] <= day && day <= spans[i][1]; });
  const next = names.map(function (n, i) { return [spans[i][0], n]; }).filter(function (s) { return s[0] > day; }).sort(function (a, b) { return a[0] - b[0]; })[0];
  const line = on.length ? "It is this season now: " + on.map(called).join(", ") + "." : "No season just now." + (next ? " Next is " + called(next[1]) + ", from " + words(next[0]) + "." : "");
  if (nowLine.textContent !== line) nowLine.textContent = line;
  addButton.hidden = names.length >= SEASONS_MAX;
  redraw(list, [seasons, spans, on, gone, names.map(belongs), names.map(function (n) { return stateOf(latest, "season", n); })], function () {
    markers = new Map();
    const rows = names.map(function (n, i) {
      const box = el("div", "parts-stack"), s = seasons[n], uses = belongs(n), h = el("h3", null, called(n)), buttons = el("div", "buttons");
      if (on.indexOf(n) >= 0) h.append(" ", el("span", "parts-now", "Now"));
      box.append(h, el("p", null, words(spans[i][0]) + " to " + words(spans[i][1])),
        el("p", "note", "From " + rule(s.from) + " to " + rule(s.to) + ", every year."));
      if (s.said) box.appendChild(el("p", "note", s.said));
      box.appendChild(el("p", "note", uses[0] || uses[1] ? [uses[0] ? count(uses[0], "look plays", "looks play") + " only then" : "", uses[1] ? count(uses[1], "look sits", "looks sit") + " it out" : ""].filter(Boolean).join("; ") + "." : "No look belongs to it yet."));
      const b = button("Change", null, function () { edit(n); }); b.dataset.place = "edit " + n; b.setAttribute("aria-label", "Change " + called(n));
      const r = button("Remove", null, function () { return remove(n); }); r.dataset.place = "remove " + n; r.setAttribute("aria-label", "Remove " + called(n));
      const m = original("season", n, latest, { what: called(n) }); markers.set(n, m);
      buttons.append(b, r); box.append(buttons, m); return box;
    });
    gone.forEach(function (n) {
      const box = el("div", "parts-stack parts-off"), m = original("season", n, latest, { what: called(n) }); markers.set(n, m);
      box.append(el("h3", null, called(n)), m); rows.push(box);
    });
    return rows.length ? rows : [el("p", "note", "No seasons: every look plays all year.")];
  });
}
async function remove(name) {
  const mine = stateOf(latest, "season", name) === "added", uses = belongs(name)[0];
  if (mine && !(await sure("Remove " + called(name) + "?", (uses ? count(uses, "look belongs", "looks belong") + " to it and will play all year. " : "") + "You made this season, so it cannot be brought back.", "Remove"))) return;
  await change("hide", { kind: "season", name: name });
}

// ---- the sheet ----
function endFields(label, end, told) {
  const box = el("fieldset", "parts-end"), fixed = typeof end === "string", p = fixed ? end.split("-").map(Number) : [end.month, 1];
  box.appendChild(el("legend", null, label));
  const how = select([["day", "On a day of the year"], ["nth", "On a certain weekday"]], fixed ? "day" : "nth");
  const month = select(MONTHS.map(function (m, i) { return [i + 1, m]; }), p[0]), day = select([], null);
  const nth = select(NTH, fixed ? 1 : end.nth), weekday = select(WEEKDAYS.map(function (d) { return [d, called(d)]; }), fixed ? "monday" : end.weekday);
  const all = []; for (let n = -31; n <= 31; n++) all.push([n, n === 0 ? "That very day" : count(Math.abs(n), "day", "days") + (n < 0 ? " before it" : " after it")]);
  const after = select(all, fixed ? 0 : end.days_after || 0);
  function days(want) {
    day.replaceChildren(); for (let n = 1; n <= LAST[month.value - 1]; n++) { const o = el("option", null, n); o.value = n; day.appendChild(o); }
    day.value = Math.min(want, LAST[month.value - 1]);
  }
  days(p[1]);
  const fHow = field("Which day", how), fNth = field("Which one", nth), fWeek = field("Weekday", weekday), fMonth = field("Month", month), fDay = field("Day", day), fAfter = field("Days before or after", after);
  function kind() { const f = how.value === "day"; fDay.hidden = !f; fNth.hidden = fWeek.hidden = fAfter.hidden = f; }
  const out = el("p", "note"); out.setAttribute("aria-live", "polite");
  box.append(fHow, fNth, fWeek, fMonth, fDay, fAfter, out); kind();
  box.value = function () {
    if (how.value === "day") return String(month.value).padStart(2, "0") + "-" + String(day.value).padStart(2, "0");
    const v = { month: +month.value, weekday: weekday.value, nth: +nth.value }; if (+after.value) v.days_after = +after.value; return v;
  };
  box.say = function (text) { out.textContent = text; };
  box.addEventListener("change", function (e) { if (e.target === month) days(+day.value); kind(); told(); });
  return box;
}
function edit(name) {
  const was = name ? values(latest, "seasons")[name] : { from: "12-01", to: "12-31", said: "" };
  let from, to, called_, said;
  function told() { const s = span({ from: from.value(), to: to.value() }, today()); from.say("Next: " + words(s[0])); to.say("Then: " + words(s[1])); }
  form(name ? called(name) : "A new season", function (body) {
    if (!name) { called_ = el("input"); called_.type = "text"; called_.maxLength = 24; called_.autocomplete = "off"; body.appendChild(field("Name", called_, "Like Winter or Birthday week.")); }
    from = endFields("First day", was.from, told); to = endFields("Last day", was.to, told);
    said = el("input"); said.type = "text"; said.maxLength = 200; said.autocomplete = "off"; said.value = was.said || "";
    body.append(from, to, field("What it is for", said, "Any words you like, or none.")); told();
  }, function () {
    const value = { from: from.value(), to: to.value(), said: said.value.trim() }; let key = name;
    if (!name) {
      key = called_.value.trim().replace(/\s+/g, " ");
      if (!key) throw new Error("Give the season a name.");
      const taken = Object.keys(values(latest, "seasons")).concat((latest.changes || []).filter(function (c) { return c.kind === "season"; }).map(function (c) { return c.name; }));
      if (taken.some(function (t) { return called(t).toLowerCase() === called(key).toLowerCase(); })) throw new Error("There is a season called " + called(key) + " already. Choose another name, or bring that one back.");
    }
    return change("save", { kind: "season", name: key, value: value });
  });
}
