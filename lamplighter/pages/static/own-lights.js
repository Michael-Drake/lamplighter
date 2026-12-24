// A tree's built-in lights, picked from the lights and plugs of Home Assistant: for the first setup and the settings.
import { el, get, select } from "./common.js";

export const MODES = [["steady-warm-white", "Steady white"], ["steady-multi", "Steady multicolor"], ["twinkle-warm-white", "Twinkling white"],
  ["slow-fade-warm-white", "Fading white"], ["slow-fade-multi", "Fading multicolor"], ["slow-fade", "Fading"],
  ["slow-switch", "Changing slowly"], ["fast-switch", "Changing fast"], ["slow-color-change", "Drifting colors"]];
export const MAIN = 3;                       // the first ones are what the looks go with

// The states of the link (homeassistant/link.py) in which it can be asked for its lights.
export function linked(d) { return !!d && !!d.home_assistant && ["ok", "starting", "not-admin", "no-helpers"].includes(d.home_assistant.state); }

let asked = null;
// [{entity, name, modes, match}], asked for once; `again` asks anew.
export function lights(again) {
  if (!asked || again) asked = get("homeassistant/lights").then(function (d) { return d.lights; }).catch(function () { asked = null; return []; });
  return asked;
}
export function kindOf(light) {
  return light.entity.startsWith("switch.") ? "plug, on and off" : Object.keys(light.match).length ? "light with modes" : "light, on and off";
}
// Fill a select with "None" and the lights; `value` stays chosen, also when it is not among them just now.
export function fill(box, list, value) {
  const same = {}; list.forEach(function (l) { same[l.name] = (same[l.name] || 0) + 1; });
  const pairs = [["", "None"]].concat(list.map(function (l) { return [l.entity, l.name + (same[l.name] > 1 ? " · " + l.entity : "") + " (" + kindOf(l) + ")"]; }));
  if (value && !list.some(function (l) { return l.entity === value; })) pairs.push([value, value]);
  const key = JSON.stringify(pairs);
  if (box.filled !== key) { box.filled = key; box.replaceChildren.apply(box, Array.from(select(pairs).children)); }
  box.value = value || "";
}
export function empty() { return el("select"); }
