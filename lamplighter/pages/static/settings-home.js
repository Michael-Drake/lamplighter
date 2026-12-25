// Settings, Home Assistant: whether Lamplighter is signed in to it, signing in, and what is there then. All of it is optional.
import { el, post, watch, readNow, say, busy, sure, field } from "./common.js";

export const title = "Home Assistant", id = "homeassistant";

const HOW = "In Home Assistant, open your profile (your name at the bottom of the side bar), then Security. At the bottom of that page create a long-lived access token, under any name. Copy it and paste it here. You must be an administrator there.";
const WHAT = "On and off, the look, brightness, back to schedule and what plays now appear in Home Assistant by themselves, for each tree and for all of them. You find them under Settings, Devices & services, Helpers. A tree\u2019s built-in lights can follow the looks too: choose its light or plug here under Trees.";

export function build(section) {
  const said = el("p", "sub"), what = el("p", "note", WHAT), form = el("form", "home-form"), line = el("div", "buttons");
  const address = el("input"), token = el("input"), go = el("button", "main", "Connect"), off = el("button", "bad", "Disconnect"), why = el("p", "bad");
  let last = null;
  said.setAttribute("role", "status"); why.setAttribute("role", "alert"); why.hidden = true; form.noValidate = true;
  address.type = "text"; address.inputMode = "url"; address.autocapitalize = "none"; address.spellcheck = false; address.autocomplete = "off"; address.placeholder = "http://homeassistant.local";
  token.type = "password"; token.autocomplete = "off"; token.spellcheck = false;
  go.type = "submit"; off.type = "button"; line.append(go, off);
  const boxes = [field("Address", address, "The address you open Home Assistant at when you are at home. In numbers is surest: Home Assistant shows it under Settings, System, Network."), field("Token", token, HOW)];
  form.append(boxes[0], boxes[1], why, line);
  section.append(said, what, form);
  form.onsubmit = function (e) {
    e.preventDefault(); why.hidden = true;
    busy(go, async function () {
      try { await post("homeassistant/connect", { address: address.value, token: token.value }); token.value = ""; await readNow(); say("Connected to Home Assistant"); }
      catch (err) { why.textContent = err.message; why.hidden = false; (token.value.trim() || !address.value.trim() ? address : token).focus(); }
    });
  };
  off.onclick = async function () {
    if (!await sure("Disconnect from Home Assistant?", "The controls for your trees go away there, and the token is forgotten. Built-in lights are left as they are. Your trees play on.", "Disconnect")) return;
    busy(off, async function () { await post("homeassistant/forget", {}); address.value = ""; await readNow(); say("Disconnected"); });
  };
  watch(function (d) {
    const h = d.home_assistant || {}, fresh = h.state === "none", wrong = h.state === "refused" || h.state === "not-admin";
    const text = (h.problem || h.said || "") + (h.addon && h.state === "ok" ? " As an add-on, Lamplighter signs in by itself." : "");
    if (said.textContent !== text) said.textContent = text;
    said.classList.toggle("bad", wrong || h.state === "no-helpers");
    what.hidden = !!h.demo || !(fresh || h.state === "ok"); form.hidden = !!(h.addon || h.demo);
    const open = fresh || wrong;
    boxes.forEach(function (b) { b.hidden = !open; }); go.hidden = !open; off.hidden = fresh;
    if (last !== h.address) { last = h.address; if (h.address && document.activeElement !== address) address.value = h.address; }
  });
}
export function update() { /* it follows `now`, not the settings */ }
