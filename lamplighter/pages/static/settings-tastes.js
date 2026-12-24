// Example tastes: one switch that gives the first trees tastes of their own, to show what tastes do (engine/example.py).
import { el, change } from "./common.js";
import { setting } from "./settings-common.js";
import { join, redraw, trees, values } from "./settings-parts.js";

export const title = "Example tastes";
export const id = "tastes";
let on, list, line;

function isOn(data) { return !!(data.example && data.example.on); }

export function build(section, data) {
  section.appendChild(el("p", "sub", "A tree can have tastes of its own: colors it leans to, and favorites it plays more often. This example shows what that looks like. Turning it off puts the schedule back as it was."));
  on = setting({ data: data, type: "checkbox", label: "Use the example tastes", read: isOn, save: function (v) { return change("example", { on: v }); } });
  line = el("p", "note"); list = el("div", "list"); section.append(on, line, list); update(data);
}
export function update(data) {
  on.update(data);
  const tastes = (data.example && data.example.tastes) || [], active = isOn(data), theirs = values(data, "day").staples || {}, all = trees(data);
  const own = all.filter(function (t) { return (theirs[t.name] && (theirs[t.name].looks || []).length) || t.theme; }).map(function (t) { return t.label; });
  const rest = all.length - tastes.length, example = !!(data.trees && data.trees.example);
  const words = [example ? "These are the example trees; your own take their place when you add them." : "",
    rest > 0 ? (rest === 1 ? "Your other tree has" : "Your other " + rest + " trees have") + " no tastes." : "",
    own.length ? "What you chose for " + join(own) + " stays as it is and wins over the example." : ""].filter(Boolean).join(" ");
  if (line.textContent !== words) line.textContent = words;
  line.hidden = !words;
  redraw(list, [tastes, active], function () {
    return tastes.map(function (t, i) {
      const box = el("div", "parts-stack"), nth = ["first", "second", "third", "fourth", "fifth"][i] || "next";
      box.append(el("h3", null, t.name.replace(/^Staples/, "Favorites")),
        el("p", null, t.tree ? (active ? "On " : "Would go to ") + t.tree + ", your " + nth + " tree." : "For a " + nth + " tree, which you do not have yet."), el("p", "note", t.said));
      return box;
    });
  });
}
