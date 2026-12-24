// Opens the static build in headless Chrome with the production headers and uses it like a person would.
// node tests/web_smoke.mjs [address]  without an address it serves web/ itself; needs Node 22+, Chrome, and scripts/build_web.py to have run
import { createServer } from "node:http";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { deflateRawSync } from "node:zlib";
import { close, js, problems, send, until } from "./chrome.mjs";

const root = new URL("../web/", import.meta.url).pathname;
const types = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
const headers = Object.fromEntries(readFileSync(join(root, "_headers"), "utf8").split("\n").filter((l) => /^\s+\S/.test(l)).map((l) => { const i = l.indexOf(":"); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));
const web = createServer((q, r) => {
  const path = join(root, normalize(new URL(q.url, "http://x").pathname).replace(/\/$/, "/index.html"));
  if (!path.startsWith(root) || !existsSync(path)) return r.writeHead(404, headers).end();
  r.writeHead(200, { ...headers, "Content-Type": types[extname(path)] ?? "application/octet-stream" }).end(readFileSync(path));
}).listen(0, "127.0.0.1");
await new Promise((ok) => web.once("listening", ok));

/** A lamp with everything a new design brings along, and a program long enough to break a plain link. */
function drawnNew() {
  const pin = (name, does, more = {}) => ({ name, does, ...more }), gnd = pin("GND", "ground");
  const main = `#include <Arduino.h>
#include "pins.h"
void setup() { pinMode(pin::LAMP, OUTPUT); }
void loop() { digitalWrite(pin::LAMP, millis() / 500 % 2); }
${"// It blinks.\n".repeat(2800)}`;
  const drawn = {
    name: "Lamp", pieces: [{ id: "body", label: "Body", shapes: [{ kind: "box", size: [60, 40, 20] }] }], about: "It blinks.",
    concept: { options: [{ name: "LED", good: "Small", bad: "Bright" }, { name: "Bulb", good: "Warm", bad: "Hot" }], chosen: "LED", why: "It stays cold." },
    asks: [{ id: "a1", words: "a lamp", by: "led", how: "An LED." }], sources: [{ id: "f1", says: "An LED needs a resistor.", quote: "needs a resistor", url: "https://example.org/led" }],
    circuit: { controller: "mcu", board: "rpipicow", devices: [{ id: "mcu", label: "Pico W", pins: [pin("GP5", "out", { high: 3.3, gpio: 5 }), gnd] }, { id: "led", label: "LED", value: "red", pins: [pin("A", "passive"), pin("K", "passive")] }, { id: "r", label: "Resistor", value: "330 Ω", pins: [pin("1", "passive"), pin("2", "passive")] }],
      wires: [{ id: "LAMP", pins: ["mcu.GP5", "r.1"] }, { id: "LED_A", pins: ["r.2", "led.A"] }, { id: "GND", pins: ["mcu.GND", "led.K"] }] }, program: { main },
  };
  return deflateRawSync(JSON.stringify({ g: "A lamp", s: { vehicle_type: "object", object: { drawn } }, o: [] })).toString("base64url");
}

const at = process.argv[2] ?? `http://127.0.0.1:${web.address().port}/`, text = (id) => `document.getElementById("${id}").textContent`;
const key = async (k) => { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: k, code: k, windowsVirtualKeyCode: { ArrowRight: 39, End: 35, Escape: 27 }[k] }); };
const h1 = (t) => `document.querySelector("h1")?.textContent.startsWith(${JSON.stringify(t)})`;

let failed = 0;
try {
  await send("Page.navigate", { url: at });
  await until("the example is there before Python has loaded", h1("This can be built"));
  await until("the engine loads in the tab", `document.getElementById("status").textContent === "Ready"`);
  await until("the design step says it runs on your own computer", `document.getElementById("designBody").textContent.includes("bonkbuild serve")`);
  await js(`document.querySelector(".plan summary").click(); document.querySelector(".plan p:last-child a").addEventListener("click", (e) => e.preventDefault()); document.querySelector(".plan p:last-child a").click()`);
  await until("your own plan works on your own computer, and the goal comes along", `document.querySelector(".plan pre").textContent.includes("bonkbuild serve") && /^http:\\/\\/127\\.0\\.0\\.1:8787\\/#goal=Small/.test(document.querySelector(".plan p:last-child a").href)`);
  await js(`document.querySelector(".plan summary").click()`);
  await js(`document.getElementById("finished").click()`);
  await until("the hosted page can show a finished design", `document.querySelector("#designBody .state")?.textContent === "Machine-checked" && [...document.querySelectorAll("#designBody .pics img")].every((i) => i.naturalWidth > 300) && document.querySelector(".steps").textContent.includes("board")`);
  await js(`document.getElementById("finished").click()`);
  await until("and go back to the bought parts", `!document.querySelector("#designBody .state")`);
  await js(`document.getElementById("tab-parts").focus()`); await key("ArrowRight"); await key("ArrowRight");
  await until("the tabs work with the arrow keys", `document.activeElement.id === "tab-build" && !document.getElementById("build").hidden && document.querySelectorAll("[role=tabpanel]:not([hidden])").length === 1`);
  await js(`[...document.querySelectorAll(".steps .name")].at(-1).click()`);
  await until("the last build step is the props, and it can be picked", `document.querySelector(".steps li:last-child .name").textContent === "Put the props on" && document.querySelector(".steps li:last-child").classList.contains("now") && document.querySelectorAll(".steps li").length > 8`);
  await js(`document.querySelector(".steps input").click()`);
  await until("a step can be ticked off", `document.querySelector(".play .quiet").textContent.startsWith("1 of ")`);
  await js(`document.getElementById("tab-wiring").click(); document.querySelector(".sheet").click()`);
  await until("the wiring opens in full size", `document.querySelector("dialog[open] img")?.naturalWidth > 0`);
  await js(`document.querySelector("dialog button").click()`);
  await until("and closes again", `!document.querySelector("dialog")`);
  await js(`[...document.querySelectorAll("#examples button")].find((b) => b.textContent === "Tight budget").click()`);
  await until("an impossible request says so", h1("Not quite: it costs too much"));
  await js(`document.querySelector("#fixes button").click()`);
  await until("the first suggestion fixes it", h1("This can be built"));
  await js(`{ const g = document.getElementById("goal"); g.value = "Indoor swarm drone under 120 mm, more than 7 min of flight, under $160 each, optical flow and ToF, ESP-NOW, 6 drones"; document.getElementById("goalForm").requestSubmit(); }`);
  await until("a longer flight doesn't work with bought frames", h1("Not quite"));
  await js(`[...document.querySelectorAll("#fixes button")].find((b) => b.textContent === "Print the frame yourself").click()`);
  await until("a printed frame fixes it too", `${h1("This can be built")} && document.getElementById("machine").textContent.startsWith("Printed")`);
  await until("files are written", `document.querySelectorAll("#filesBody li").length >= 8`);
  await js(`document.querySelector("#partsBody td .link").click()`);
  await until("a part can be left out", `document.querySelector("#partsBody > p")?.textContent.startsWith("Left out")`);
  const link = await js("location.href"), was = await js(text("machine"));
  await js("history.back()");
  await until("Back undoes that", `document.getElementById("status").textContent !== "Working it out" && !document.querySelector("#partsBody > p")?.textContent.startsWith("Left out") && document.getElementById("machine").textContent.startsWith("Printed")`);
  await send("Page.navigate", { url: "about:blank" }); await send("Page.navigate", { url: link });
  await until("a link opens the same machine", `document.querySelector("#partsBody > p")?.textContent.startsWith("Left out") && ${text("machine")} === ${JSON.stringify(was)}`);
  await send("Page.navigate", { url: "about:blank" }); await send("Page.navigate", { url: `${at}#m=nonsense` });
  await until("a damaged link falls back to the example", `${h1("This can be built")} && document.getElementById("status").textContent.startsWith("That link doesn’t work")`);
  await send("Page.navigate", { url: "about:blank" }); await send("Page.navigate", { url: `${at}#m=${Buffer.from('{"g":"x","s":{"vehicle_type":"boat"}}').toString("base64url")}` });
  await until("and so does one with nonsense in it", `${h1("This can be built")} && document.getElementById("status").textContent.startsWith("That link doesn’t work")`);
  await send("Page.navigate", { url: "about:blank" }); await send("Page.navigate", { url: `${at}#z=${drawnNew()}` });
  await until("a long link opens something drawn new", `document.getElementById("machine").textContent.startsWith("Lamp") && !document.getElementById("tab-reasons").hidden && document.querySelectorAll("#reasonsBody .ways tbody tr").length === 2 && document.querySelector("#reasonsBody .fact a")?.textContent === "example.org"`);
  await until("with its circuit and its program", `document.querySelectorAll("#wiringBody img").length === 2 && document.querySelector("#wiringBody pre")?.textContent.includes("void loop") && document.getElementById("filesBody").textContent.includes("circuit.kicad_sch")`);
  await until("and its own address is as short", `(async () => { return location.hash.startsWith("#z=") && location.hash.length < 6000; })()`);
  await js(`{ const g = document.getElementById("goal"); g.value = "Robot arm that lifts 30 g <img src=x onerror=alert(1)>"; document.getElementById("goalForm").requestSubmit(); }`);
  await until("typing a new goal works", `document.getElementById("machine").textContent.startsWith("SO-101")`);
  await js(`document.querySelector(".skip").click(); new Promise((ok) => setTimeout(ok, 1500))`);
  await until("skipping to the result keeps the machine", `document.activeElement.id === "result" && document.getElementById("machine").textContent.startsWith("SO-101")`);
  await until("the 3D view has drawn something", `(async () => { await new Promise(r => setTimeout(r, 300)); const c = document.getElementById("view"); return c.width > 300 && document.getElementById("hover").hidden; })()`);
  await js(`{ const make = URL.createObjectURL; URL.createObjectURL = (b) => { window.saved = b; return make.call(URL, b); }; document.getElementById("glb").click(); }`);
  await until("the 3D model can be saved", `(async () => window.saved && new TextDecoder().decode(await window.saved.slice(0, 4).arrayBuffer()) === "glTF" && window.saved.size > 100000)()`);
  if (process.env.GLB) writeFileSync(process.env.GLB, Buffer.from(await js(`(async () => { const b = new Uint8Array(await window.saved.arrayBuffer()); let s = ""; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768)); return btoa(s); })()`), "base64"));
  await js(`{ const g = document.getElementById("goal"); g.value = "A security camera with a memory card and motion detection that beeps"; document.getElementById("goalForm").requestSubmit(); }`);
  await until("any other machine works, and what is missing is in the headline", `document.querySelector("h1").textContent === "This can be built, but without a memory card" && document.querySelectorAll(".rule").length === 1 && document.getElementById("tab-design").hidden`);
  await js(`[...document.querySelectorAll(".lack .link")][0].click(); document.getElementById("own-connects").value = "power"; [...document.querySelectorAll(".own button")].at(-1).click()`);
  await until("a part of your own fills the gap", `document.querySelector("h1").textContent === "This can be built" && document.getElementById("partsBody").textContent.includes("Memory card")`);
  await until("its firmware and case are in the files", `["firmware.yaml", "case.stl", "lid.stl"].every((f) => document.getElementById("filesBody").textContent.includes(f))`);
  await js(`[...document.querySelectorAll(".rule .link")].find((b) => b.textContent === "Add a condition").click()`);
  await until("a rule takes a second condition", `document.querySelector(".rule select[aria-label='Rule 1: only if']")?.value === "clock"`);
  await js(`{ const t = document.querySelector(".rule input[aria-label='From']"); t.value = "21:30"; t.dispatchEvent(new Event("change", { bubbles: true })); }`);
  await until("and keeps the hours", `document.querySelector(".rule input[aria-label='From']")?.value === "21:30" && document.querySelector(".rule input[aria-label='Until']").value === "06:00"`);
  await js(`{ const s = document.getElementById("add-does"); s.value = "relay"; s.dispatchEvent(new Event("change", { bubbles: true })); }`);
  await until("something can be added in the form", `document.getElementById("partsBody").textContent.includes("relay")`);
  await js(`{ const v = [...document.querySelectorAll(".need input")].find((e) => e.closest(".need").textContent.startsWith("Voltage")); v.value = 230; v.dispatchEvent(new Event("change", { bubbles: true })); }`);
  await until("mains is refused", `document.querySelector("h1").textContent.startsWith("Not quite") && document.getElementById("machine").textContent.includes("never switch mains") && !document.getElementById("filesBody").textContent.includes("firmware.yaml")`);
  const egg = async (label) => js(`[...document.querySelectorAll("#examples button")].find((b) => b.textContent === "${label}").click()`), sizes = `[...document.querySelectorAll("#sizes span")].filter((x) => !x.hidden).map((x) => x.textContent).join()`;
  await egg("Indoor swarm");
  await until("the size in the 3D view is the size in the figures", `${sizes} === "128 mm,128 mm,57 mm" && document.getElementById("numbers").textContent.includes("128 mm")`);
  await js(`document.getElementById("measure").click()`); await until("dimensions can be turned off", `${sizes} === ""`);
  await js(`document.getElementById("measure").click(); document.getElementById("fold").click()`); await until("the details can make room for the machine", `document.getElementById("bench").offsetWidth === 0 && document.getElementById("fold").textContent === "Show details"`);
  await js(`document.getElementById("fold").click()`); await until("and come back", `document.getElementById("bench").offsetWidth > 300`);
  await js(`document.getElementById("goal").value = "make me coffee"; document.getElementById("go").click()`);
  await until("a goal with nothing to build asks for more", `document.querySelector("h1").textContent === "Nobody has drawn that yet" && document.getElementById("bench").hidden && !document.getElementById("foot").offsetHeight`);
  await js(`document.getElementById("bonk").click()`); await until("the logo is a switch", `document.getElementById("bonk").getAttribute("aria-pressed") === "true"`);
  await until("every id is used once", `(() => { const ids = [...document.querySelectorAll("[id]")].map((e) => e.id); return ids.length === new Set(ids).size; })()`);
  const type = (goal) => js(`document.getElementById("goal").value = ${JSON.stringify(goal)}; document.getElementById("go").click()`);
  await js(`new MutationObserver((_, o) => { window.dead = document.getElementById("go").disabled; o.disconnect(); }).observe(document.querySelector("h1"), { childList: true, characterData: true, subtree: true })`);
  await type("A boat that measures water temperature");
  await until("a boat isn't called buildable", `document.querySelector("h1").textContent === "Nobody has drawn a boat yet" && document.getElementById("fixes").textContent.includes("bonkbuild serve") && document.getElementById("machine").textContent.startsWith("Only this part of it")`);
  await until("the next goal can be built as soon as this one shows", `window.dead === false`);
  await type("A table 2 m long");
  await until("a long table gets a frame that holds it", `document.querySelector("h1").textContent === "This can be made" && document.getElementById("size-rail")?.value === "115" && document.getElementById("spec").textContent.includes("Usually 90 mm.")`);
  await js(`{ const b = document.getElementById("best"); b.value = "cost"; b.dispatchEvent(new Event("change")); }`);
  await until("and can be as cheap as the checks allow", `document.getElementById("best")?.value === "cost" && !document.getElementById("go").disabled && document.body.textContent.includes("You asked for it cheap")`);
  await type("A drone that carries 1 kg for 15 minutes");
  await until("a drone for a load is put together from the parts list", `document.querySelector("h1").textContent === "This can be made" && document.getElementById("machine").textContent.startsWith("Drone for a load")`);
  await type("a ball bearing");
  await until("what is for sale can be bought", `document.querySelector("h1").textContent === "You can buy this" && document.querySelectorAll("#sold a[href^='https://']").length === 3 && document.getElementById("sold").textContent.includes("$")`);
  await type("A stirling engine");
  await until("what nobody has drawn is named, and isn't for sale", `document.querySelector("h1").textContent === "Nobody has drawn a stirling engine yet" && !document.getElementById("sold").childElementCount`);
  await type("FPV racing drone 5 inch, under 250 grams");
  await until("what wasn't used is said", `document.querySelector("h1").textContent.includes("without live video") && document.querySelector(".unread")?.textContent.includes("racing, 5 inch") && document.getElementById("max_mass_g").value === "250"`);
  await egg("Phone");
  await until("something new is called new, with what isn't proven", `document.querySelector("h1").textContent.startsWith("New.") && document.querySelectorAll("#checksBody .OPEN").length === 6 && document.querySelectorAll(".plan-steps li").length === 6 && document.getElementById("filesBody").textContent.includes("board.kicad_pcb")`);
  await until("and shows its drawing", `(() => { const i = document.querySelector("#wiringBody img"); i?.scrollIntoView(); return i?.naturalWidth > 0; })()`);
  await js(`document.getElementById("tab-wiring").click()`);
  await type("A wall hook that holds 60 kg");
  await until("more than a design can do is refused", `document.querySelector("h1").textContent.startsWith("Not quite: 25 kg is the most") && !document.getElementById("filesBody").textContent.includes(".stl")`);
  await js(`document.querySelector("#fixes button").click()`);
  await until("and one click makes it possible", `document.querySelector("h1").textContent === "This can be made" && document.getElementById("filesBody").textContent.includes("hook.stl")`);
  await js(`{ const e = document.getElementById("size-reach"); e.value = 60; e.dispatchEvent(new Event("change", { bubbles: true })); }`);
  await until("a size can be changed, and the others follow", `document.getElementById("size-reach").value === "60" && document.querySelector("h1").textContent === "This can be made" && document.getElementById("size-arm").classList.contains("follows")`);
  await egg("Gears"); await until("what turns can be played", `document.getElementById("motion").offsetHeight > 0 && document.querySelector("#motion label").textContent === "Turning"`);
  await js(`document.getElementById("go-round").click()`); await until("and it goes round", `document.getElementById("go-round").textContent === "Stop" && parseInt(document.getElementById("far").textContent) > 20`);
  await js(`document.getElementById("home").click()`); await until("and back to where it was drawn", `document.getElementById("go-round").textContent === "Play" && document.getElementById("far").textContent === "0°"`);
  await until("where the STEP file comes from is said", `document.getElementById("cad").disabled && document.getElementById("cad").closest("li").textContent.includes("your own computer")`);
  await egg("Stool"); await until("what stands still has no such row", `document.getElementById("machine").textContent.includes("Stool") && document.getElementById("motion").hidden`);
  await egg("Desk arm"); await until("an arm has no fixed size, so none is claimed", `document.getElementById("machine").textContent.includes("SO-101") && document.getElementById("measure").parentNode.hidden && ${sizes} === ""`);
  await js(`document.getElementById("library").click()`);
  await until("the parts list opens", `/^[\\d,]+ parts\\./.test(document.querySelector("dialog.library [role=status]").textContent)`);
  await js(`{ const f = document.getElementById("find"); f.value = "M3x12 countersunk"; f.dispatchEvent(new Event("input")); }`);
  await until("and finds a screw", `document.querySelector("dialog.library .part b")?.textContent.startsWith("M3 × 12")`);
  await js(`document.querySelector("dialog.library .part summary").click()`);
  await until("with where it is from", `[...document.querySelectorAll("dialog.library .part[open] a")].some((a) => a.textContent === "Where it is from" && a.href.startsWith("https://"))`);
  await js(`document.querySelector("dialog.library .part[open] button").click()`);
  await until("and puts it into the goal", `!document.querySelector("dialog[open]") && document.getElementById("goal").value.includes("M3 × 12")`);
  if (await js(`/^(false|null|undefined)+$/m.test(document.body.innerText)`)) throw new Error("a stray false or null is on the page");
  if (problems.length) throw new Error(`the console reported:\n${problems.join("\n")}`);
  console.log("ok   nothing in the console");
} catch (e) { failed = 1; console.error(`FAIL ${e.message}\n${problems.join("\n")}`); }
await close(); web.close(); web.closeAllConnections();
process.exit(failed);
