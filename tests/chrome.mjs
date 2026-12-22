// Headless Chrome over its own protocol, without a browser-automation dependency. Needs Node 22+ and Chrome.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const chrome = [process.env.CHROME, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium"].find((p) => p && existsSync(p));
if (!chrome) throw new Error("Chrome not found. Set CHROME.");
const profile = mkdtempSync(join(tmpdir(), "bonkbuild-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--window-size=1440,900", "--no-first-run", "--enable-unsafe-swiftshader", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const ws = await new Promise((ok, no) => { let s = ""; proc.stderr.on("data", (d) => { s += d; const m = s.match(/ws:\/\/[^\s]+/); if (m) ok(m[0]); }); proc.once("exit", () => no(new Error(s))); });
const port = new URL(ws).port, page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === "page");
const sock = new WebSocket(page.webSocketDebuggerUrl); await new Promise((ok) => (sock.onopen = ok));
let id = 0; const waits = new Map(), found = [];
export const problems = found;
sock.onmessage = ({ data }) => {
  const m = JSON.parse(data);
  if (m.id) { waits.get(m.id)?.(m.result ?? m.error); waits.delete(m.id); }
  if (m.method === "Runtime.exceptionThrown") found.push(m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text);
  if (m.method === "Log.entryAdded" && m.params.entry.level === "error" && !/\/(api|favicon\.ico)$/.test(m.params.entry.url ?? "")) found.push(`${m.params.entry.text} ${m.params.entry.url ?? ""}`);
};
export const send = (method, params = {}) => new Promise((ok) => { const n = ++id; waits.set(n, ok); sock.send(JSON.stringify({ id: n, method, params })); });
export const js = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result.value; };
export const until = async (what, expression, ms = 90000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await js(expression)) { console.log(`ok   ${what} (${((Date.now() - t) / 1000).toFixed(1)} s)`); return; } await new Promise((r) => setTimeout(r, 50)); } throw new Error(`gave up waiting: ${what}. Status says "${await js("document.getElementById('status').textContent")}"`); };
await send("Runtime.enable"); await send("Log.enable"); await send("Page.enable");
export async function close() {
  proc.kill(); await new Promise((ok) => proc.once("exit", ok));
  rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}
