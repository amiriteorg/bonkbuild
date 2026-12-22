// Opens the static build in headless Chrome with the production headers and uses it like a person would.
// node tests/web_smoke.mjs [address]  without an address it serves web/ itself; needs Node 22+, Chrome, and scripts/build_web.py to have run
import { createServer } from "node:http";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { close, js, problems, send, until } from "./chrome.mjs";

const root = new URL("../web/", import.meta.url).pathname;
const types = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".png": "image/png" };
const headers = Object.fromEntries(readFileSync(join(root, "_headers"), "utf8").split("\n").filter((l) => /^\s+\S/.test(l)).map((l) => { const i = l.indexOf(":"); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));
const web = createServer((q, r) => {
  const path = join(root, normalize(new URL(q.url, "http://x").pathname).replace(/\/$/, "/index.html"));
  if (!path.startsWith(root) || !existsSync(path)) return r.writeHead(404, headers).end();
  r.writeHead(200, { ...headers, "Content-Type": types[extname(path)] ?? "application/octet-stream" }).end(readFileSync(path));
}).listen(0, "127.0.0.1");
await new Promise((ok) => web.once("listening", ok));

const at = process.argv[2] ?? `http://127.0.0.1:${web.address().port}/`, text = (id) => `document.getElementById("${id}").textContent`;
const key = async (k) => { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: k, code: k, windowsVirtualKeyCode: { ArrowRight: 39, End: 35, Escape: 27 }[k] }); };
const h1 = (t) => `document.querySelector("h1")?.textContent.startsWith(${JSON.stringify(t)})`;

let failed = 0;
try {
  await send("Page.navigate", { url: at });
  await until("the example is there before Python has loaded", h1("This can be built"));
  await until("the engine loads in the tab", `document.getElementById("status").textContent === "Ready"`);
  await until("the design step says it runs on your own computer", `document.getElementById("designBody").textContent.includes("bonkbuild serve")`);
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
  if (await js(`/^(false|null|undefined)+$/m.test(document.body.innerText)`)) throw new Error("a stray false or null is on the page");
  if (problems.length) throw new Error(`the console reported:\n${problems.join("\n")}`);
  console.log("ok   nothing in the console");
} catch (e) { failed = 1; console.error(`FAIL ${e.message}\n${problems.join("\n")}`); }
await close(); web.close(); web.closeAllConnections();
process.exit(failed);
