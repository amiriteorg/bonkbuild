// The same Python engine, wherever it runs: natively behind `bonkbuild serve`, or in this tab through Pyodide.
let mode = null, worker = null, ready = null, nextId = 1;
const waiting = new Map();

async function detect() {
  try {
    const r = await fetch("api", { cache: "no-store" });
    if (r.ok && (r.headers.get("content-type") || "").includes("json")) return "native";
  } catch { /* static hosting */ }
  return "tab";
}

function startWorker(onStage) {
  ready = new Promise((resolve, reject) => {
    worker = new Worker("worker.js", { type: "module" });
    worker.onerror = (e) => reject(new Error(e.message || "The engine could not start in this browser."));
    worker.onmessage = ({ data }) => {
      if (data.stage) return onStage?.(data.stage);
      if (data.ready) return resolve();
      if (data.failed) return reject(new Error(data.failed));
      waiting.get(data.id)?.(data.reply);
      waiting.delete(data.id);
    };
  });
  ready.catch(() => { worker = null; ready = null; });
  return ready;
}

/** Load early so the first build feels instant. */
export async function warm(onStage) {
  mode ??= await detect();
  if (mode === "tab") await (ready ?? startWorker(onStage));
  return mode;
}

export async function call(req, onStage) {
  await warm(onStage);
  let text;
  if (mode === "native") {
    const r = await fetch("api", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req) });
    if (!r.ok) throw new Error(`The local server answered ${r.status}.`);
    text = await r.text();
  } else {
    text = await new Promise((resolve) => {
      const id = nextId++;
      waiting.set(id, resolve);
      worker.postMessage({ id, req: JSON.stringify(req) });
    });
  }
  const reply = JSON.parse(text);
  if (!reply.ok) throw new Error(reply.error);
  return reply;
}
