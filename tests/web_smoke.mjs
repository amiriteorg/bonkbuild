// Opens the static build in headless Chrome with the production headers and uses it like a person would.
// node tests/web_smoke.mjs            needs Node 22+, Chrome, and scripts/build_web.py to have run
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

const h1 = (t) => `document.querySelector("h1").textContent.startsWith(${JSON.stringify(t)})`;

let failed = 0;
try {
  await send("Page.navigate", { url: `http://127.0.0.1:${web.address().port}/` });
  await until("the example is there before Python has loaded", h1("This can be built"));
  await until("the engine loads in the tab", `document.getElementById("status").textContent === "Ready"`);
  await until("the design step says it runs on your own computer", `document.getElementById("designBody").textContent.includes("bonkbuild serve")`);
  await js(`[...document.querySelectorAll(".steps button")].at(-1).click()`);
  await until("the last build step is the props, and it lights them", `document.querySelector(".steps li:last-child b").textContent === "Put the props on" && document.querySelectorAll(".steps li").length > 8`);
  await js(`document.querySelector("#examples button:nth-of-type(2)").click()`);
  await until("an impossible request says so", h1("Not quite: it costs too much"));
  await js(`document.querySelector("#fixes button").click()`);
  await until("the first suggestion fixes it", h1("This can be built"));
  await js(`{ const g = document.getElementById("goal"); g.value = "Indoor swarm drone under 120 mm, more than 7 min of flight, under $160 each, optical flow and ToF, ESP-NOW, 6 drones"; document.getElementById("goalForm").requestSubmit(); }`);
  await until("a longer flight doesn't work with bought frames", h1("Not quite"));
  await js(`[...document.querySelectorAll("#fixes button")].find((b) => b.textContent === "Print the frame yourself").click()`);
  await until("a printed frame fixes it too", `${h1("This can be built")} && document.getElementById("machine").textContent.startsWith("Printed")`);
  await until("files are written", `document.querySelectorAll("#filesBody li").length >= 8`);
  await js(`document.querySelector("#partsBody .leave").click()`);
  await until("a part can be left out", `document.querySelector("#partsBody > p")?.textContent.startsWith("Left out")`);
  await js(`{ const g = document.getElementById("goal"); g.value = "Robot arm that lifts 30 g <img src=x onerror=alert(1)>"; document.getElementById("goalForm").requestSubmit(); }`);
  await until("typing a new goal works", `document.getElementById("machine").textContent.startsWith("SO-101")`);
  await until("the 3D view has drawn something", `(async () => { await new Promise(r => setTimeout(r, 300)); const c = document.getElementById("view"); return c.width > 300 && document.getElementById("hover").hidden; })()`);
  await js(`{ const make = URL.createObjectURL; URL.createObjectURL = (b) => { window.saved = b; return make.call(URL, b); }; document.getElementById("glb").click(); }`);
  await until("the 3D model can be saved", `(async () => window.saved && new TextDecoder().decode(await window.saved.slice(0, 4).arrayBuffer()) === "glTF" && window.saved.size > 100000)()`);
  if (process.env.GLB) writeFileSync(process.env.GLB, Buffer.from(await js(`(async () => { const b = new Uint8Array(await window.saved.arrayBuffer()); let s = ""; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768)); return btoa(s); })()`), "base64"));
  if (await js(`/^(false|null|undefined)+$/m.test(document.body.innerText)`)) throw new Error("a stray false or null is on the page");
  if (problems.length) throw new Error(`the console reported:\n${problems.join("\n")}`);
  console.log("ok   nothing in the console");
} catch (e) { failed = 1; console.error(`FAIL ${e.message}\n${problems.join("\n")}`); }
await close(); web.close(); web.closeAllConnections();
process.exit(failed);
