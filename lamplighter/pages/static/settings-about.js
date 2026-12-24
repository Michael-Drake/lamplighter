// Settings, About: what this program is, who can open it, and the way back to how it came.
import { el, change, say, busy, sure } from "./common.js";

export const title = "About", id = "about";

let version, hint, wrong, count, latest;

function part(heading) { const d = el("div", "about-part"); d.appendChild(el("h3", null, heading)); for (let i = 1; i < arguments.length; i++) d.appendChild(typeof arguments[i] === "string" ? el("p", null, arguments[i]) : arguments[i]); return d; }

export function build(section, data) {
  version = el("p"); hint = el("p", "note"); count = el("p"); wrong = part("Something is wrong with a settings file"); wrong.hidden = true;
  const all = el("button", "bad", "All settings back to the original"), line = el("div", "buttons"); all.type = "button"; line.appendChild(all);
  all.onclick = async function () {
    if (!await sure("Everything back to the original?", "Your own looks and colors go, and so does every change to the looks, the day, the seasons, the transitions and the rules. Your trees stay, with their names, heights and brightness.", "Back to the original")) return;
    busy(all, async function () { await change("back-all", {}); say("Everything is back to the original"); });
  };
  const box = el("div", "about");
  box.append(wrong,
    part("Lamplighter", version, hint),
    part("Who can open these pages", "Anyone on your home network can open these pages and change the lights: there is no password. Never put them on the open internet, and do not forward a port to them on your router."),
    part("What leaves your home", "Nothing. Lamplighter talks to your light strings, to whoever opens these pages and, if you connect it, to your Home Assistant. It sends nothing to the internet."),
    part("One app at a time", "Keep Home Assistant’s own Twinkly integration, and any schedule (timer) in the Twinkly app, off for these strings. A string follows whoever spoke to it last, so the lights would freeze or jump."),
    part("Start over", count, line),
    part("Shared as it is", "Lamplighter is free under the MIT license and comes with no promise of any kind. It is not made by Twinkly or tied to it; Twinkly is its owner’s trademark."));
  section.appendChild(box);
  update(data);
}

export function update(data) {
  latest = data;
  const about = latest.about || {}, n = latest.changes.length;
  version.textContent = about.version ? "Version " + about.version : "";
  hint.textContent = about.address_hint || ""; hint.hidden = !about.address_hint;
  count.textContent = (n === 0 ? "Everything is as it came." : n === 1 ? "You have changed one thing." : "You have changed " + n + " things.") + " Going back leaves your trees as they are.";
  wrong.hidden = !latest.problems.length;
  while (wrong.children.length > 1) wrong.lastChild.remove();
  latest.problems.forEach(function (p) { wrong.appendChild(el("p", "bad", p)); });
}
