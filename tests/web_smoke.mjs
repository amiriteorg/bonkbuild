// Opens the static build in headless Chrome with the production headers and uses it like a person would.
// node tests/web_smoke.mjs            needs Node 22+, Chrome, and scripts/build_web.py to have run
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";

const root = new URL("../web/", import.meta.url).pathname;
const types = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".png": "image/png" };
const headers = Object.fromEntries(readFileSync(join(root, "_headers"), "utf8").split("\n").filter((l) => /^\s+\S/.test(l)).map((l) => { const i = l.indexOf(":"); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));
const web = createServer((q, r) => {
  const path = join(root, normalize(new URL(q.url, "http://x").pathname).replace(/\/$/, "/index.html"));
  if (!path.startsWith(root) || !existsSync(path)) return r.writeHead(404, headers).end();
  r.writeHead(200, { ...headers, "Content-Type": types[extname(path)] ?? "application/octet-stream" }).end(readFileSync(path));
}).listen(0, "127.0.0.1");
await new Promise((ok) => web.once("listening", ok));

const chrome = [process.env.CHROME, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium"].find((p) => p && existsSync(p));
if (!chrome) throw new Error("Chrome not found. Set CHROME.");
const profile = mkdtempSync(join(tmpdir(), "bonkbuild-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--window-size=1440,900", "--no-first-run", "--enable-unsafe-swiftshader", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const ws = await new Promise((ok, no) => { let s = ""; proc.stderr.on("data", (d) => { s += d; const m = s.match(/ws:\/\/[^\s]+/); if (m) ok(m[0]); }); proc.once("exit", () => no(new Error(s))); });
const port = new URL(ws).port, page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === "page");
const sock = new WebSocket(page.webSocketDebuggerUrl); await new Promise((ok) => (sock.onopen = ok));
let id = 0; const waits = new Map(), problems = [];
sock.onmessage = ({ data }) => {
  const m = JSON.parse(data);
  if (m.id) { waits.get(m.id)?.(m.result ?? m.error); waits.delete(m.id); }
  if (m.method === "Runtime.exceptionThrown") problems.push(m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text);
  if (m.method === "Log.entryAdded" && m.params.entry.level === "error" && !/\/(api|favicon\.ico)$/.test(m.params.entry.url ?? "")) problems.push(`${m.params.entry.text} ${m.params.entry.url ?? ""}`);
};
const send = (method, params = {}) => new Promise((ok) => { const n = ++id; waits.set(n, ok); sock.send(JSON.stringify({ id: n, method, params })); });
const js = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result.value; };
const until = async (what, expression, ms = 90000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await js(expression)) { console.log(`ok   ${what} (${((Date.now() - t) / 1000).toFixed(1)} s)`); return; } await new Promise((r) => setTimeout(r, 50)); } throw new Error(`gave up waiting: ${what}. Status says "${await js("document.getElementById('status').textContent")}"`); };
const h1 = (t) => `document.querySelector("h1").textContent.startsWith(${JSON.stringify(t)})`;

let failed = 0;
try {
  await send("Runtime.enable"); await send("Log.enable"); await send("Page.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${web.address().port}/` });
  await until("the example is there before Python has loaded", h1("This can be built"));
  await until("the engine loads in the tab", `document.getElementById("status").textContent === "Ready"`);
  await js(`document.querySelector("#examples button:nth-of-type(2)").click()`);
  await until("an impossible request says so", h1("Not quite: it costs too much"));
  await js(`document.querySelector("#fixes button").click()`);
  await until("the first suggestion fixes it", h1("This can be built"));
  await until("files are written", `document.querySelectorAll("#filesBody li").length >= 8`);
  await js(`document.querySelector("#partsBody .leave").click()`);
  await until("a part can be left out", `document.querySelector("#partsBody > p")?.textContent.startsWith("Left out")`);
  await js(`{ const g = document.getElementById("goal"); g.value = "Robot arm that lifts 30 g <img src=x onerror=alert(1)>"; document.getElementById("goalForm").requestSubmit(); }`);
  await until("typing a new goal works", `document.getElementById("machine").textContent.startsWith("SO-101")`);
  await until("the 3D view has drawn something", `(async () => { await new Promise(r => setTimeout(r, 300)); const c = document.getElementById("view"); return c.width > 300 && document.getElementById("hover").hidden; })()`);
  if (problems.length) throw new Error(`the console reported:\n${problems.join("\n")}`);
  console.log("ok   nothing in the console");
} catch (e) { failed = 1; console.error(`FAIL ${e.message}\n${problems.join("\n")}`); }
proc.kill(); await new Promise((ok) => proc.once("exit", ok)); web.close(); web.closeAllConnections();
rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
process.exit(failed);
