// Runs the Python package unchanged. Everything it loads comes from this site; nothing you type leaves the tab.
import Manifold from "./vendor/manifold/manifold.js";
import { loadPyodide } from "./vendor/pyodide/pyodide.mjs";

const WHEELS = ["typing-extensions", "annotated-types", "typing-inspection", "pydantic-core", "pydantic", "pyyaml"];
const LISTS = ["standards", "jlc", "pololu", "gobilda", "tmotor", "dynamixel", "apc", "boards", "gensace", "iflight", "cubemars", "samesky", "servocity", "profiles", "fasteners", "motedis", "dfrobot", "springs", "magnets", "cells", "carbon", "solar", "thobby", "bluerobotics"];
let handle, py, lists;

async function start() {
  postMessage({ stage: "Loading the engine, about 15 MB the first time" });
  py = await loadPyodide({ indexURL: new URL("./vendor/pyodide/", import.meta.url).href });
  await py.loadPackage(WHEELS, { messageCallback: () => {} });
  postMessage({ stage: "Loading the parts" });
  globalThis.manifold = await Manifold(); // what draws and measures shapes. bonkbuild/things/kernel.py looks for it here
  globalThis.manifold.setup();
  const zip = await fetch(new URL("./engine.zip", import.meta.url));
  if (!zip.ok) throw new Error("engine.zip is missing. Run scripts/build_web.py.");
  py.unpackArchive(await zip.arrayBuffer(), "zip", { extractDir: "/engine" });
  handle = py.runPython("import sys; sys.path.insert(0, '/engine')\nfrom bonkbuild.api import handle_json\nhandle_json");
  postMessage({ ready: true });
}

/** The big list of parts, about 2 MB. Only fetched when somebody searches it. */
async function library() {
  postMessage({ stage: "Loading the list of parts" });
  py.FS.mkdirTree("/engine/bonkbuild/_data/library");
  await Promise.all(LISTS.map(async (id) => {
    const r = await fetch(new URL(`./library/${id}.jsonl`, import.meta.url));
    if (r.ok) py.FS.writeFile(`/engine/bonkbuild/_data/library/${id}.jsonl`, new Uint8Array(await r.arrayBuffer()));
  }));
  py.runPython("from bonkbuild.library.find import forget; forget()"); // a drawing may have looked something up before
}

const started = start().catch((e) => postMessage({ failed: String(e.message || e) }));
onmessage = async ({ data }) => {
  await started;
  if (handle && /^\{"op":"(?:find|buy)"/.test(data.req)) await (lists ??= library().catch(() => { lists = null; }));
  if (handle) postMessage({ id: data.id, reply: handle(data.req) });
};
