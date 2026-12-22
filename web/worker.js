// Runs the Python package unchanged. Everything it loads comes from this site; nothing you type leaves the tab.
import { loadPyodide } from "./vendor/pyodide/pyodide.mjs";

const WHEELS = ["typing-extensions", "annotated-types", "typing-inspection", "pydantic-core", "pydantic", "pyyaml"];
let handle;

async function start() {
  postMessage({ stage: "Loading the engine, about 15 MB the first time" });
  const py = await loadPyodide({ indexURL: new URL("./vendor/pyodide/", import.meta.url).href });
  await py.loadPackage(WHEELS, { messageCallback: () => {} });
  postMessage({ stage: "Loading the parts" });
  const zip = await fetch(new URL("./engine.zip", import.meta.url));
  if (!zip.ok) throw new Error("engine.zip is missing. Run scripts/build_web.py.");
  py.unpackArchive(await zip.arrayBuffer(), "zip", { extractDir: "/engine" });
  handle = py.runPython("import sys; sys.path.insert(0, '/engine')\nfrom bonkbuild.api import handle_json\nhandle_json");
  postMessage({ ready: true });
}

const started = start().catch((e) => postMessage({ failed: String(e.message || e) }));
onmessage = async ({ data }) => {
  await started;
  if (handle) postMessage({ id: data.id, reply: handle(data.req) });
};
