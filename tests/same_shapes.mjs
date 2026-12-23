// The browser draws with Manifold as WebAssembly, Python with the same engine from pip. Both must come to the same things.
//   python scripts/build_web.py && node tests/same_shapes.mjs [python]
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import Manifold from "../web/vendor/manifold/manifold.js";
import { loadPyodide } from "../web/vendor/pyodide/pyodide.mjs";

const ASK = `
import json, time
from bonkbuild.schemas import RequirementsSpec
from bonkbuild.things import build, ready
from bonkbuild.things.judge import work
from bonkbuild.things.model import Wish
BOAT = {"name": "Boat", "stands": False, "water": {"hull": ["hull", "deck"], "speed": 0.4}, "pieces": [
    {"id": "hull", "label": "Hull", "shapes": [{"kind": "box", "size": [300, 110, 50]}, {"do": "cut", "kind": "box", "size": [294, 104, 50], "at": [0, 0, 3]},
        {"kind": "box", "size": [3, 110, 50]}, {"do": "cut", "kind": "cylinder", "d": 8, "h": 20, "at": [140, 0, 14], "turn": [0, 90, 0]}]},
    {"id": "deck", "label": "Deck", "shapes": [{"kind": "box", "size": [300, 110, 2]}], "at": [[0, 0, 50, 0, 0, 0]]},
    {"id": "bat", "label": "Battery", "make": "buy", "grams": 300, "usd": 20, "shapes": [{"kind": "box", "size": [60, 30, 20]}], "at": [[40, 0, 3, 0, 0, 0]]}]}
def told():
    out = {}
    for id, wish in [*((id, Wish(ready=id)) for id in ready.all_ready()), ("boat", Wish.model_validate({"drawn": BOAT}))]:
        t0 = time.time()
        b = build.solve(RequirementsSpec(vehicle_type="object", object=wish))
        w = work(b.spec.object)
        out[id] = {"status": b.status, "checks": [[c.id, c.status] for c in b.checks], "totals": {k: v for k, v in w.totals.items()},
                   "beams": [[q.mpa, q.bend] for q in w.beams], "seconds": time.time() - t0}
    return json.dumps(out)
told()
`;
const root = fileURLToPath(new URL("..", import.meta.url)), python = process.argv[2] ?? "python";
const native = JSON.parse(execFileSync(python, ["-c", `${ASK.replace(/told\(\)\n$/, "print(told())\n")}`], { cwd: root, encoding: "utf8", maxBuffer: 1e8 }));

globalThis.manifold = await Manifold();
globalThis.manifold.setup();
const py = await loadPyodide({ indexURL: fileURLToPath(new URL("../web/vendor/pyodide/", import.meta.url)) });
await py.loadPackage(["typing-extensions", "annotated-types", "typing-inspection", "pydantic-core", "pydantic", "pyyaml"], { messageCallback: () => {} });
py.unpackArchive(new Uint8Array(readFileSync(new URL("../web/engine.zip", import.meta.url))), "zip", { extractDir: "/engine" });
py.runPython("import sys; sys.path.insert(0, '/engine')");
const tab = JSON.parse(py.runPython(ASK));

let bad = 0;
const near = (a, b) => Math.abs(a - b) <= 0.01 * Math.max(1e-3, Math.abs(a), Math.abs(b));
for (const [id, a] of Object.entries(native)) {
  const b = tab[id], off = [];
  if (JSON.stringify(a.checks) !== JSON.stringify(b.checks)) off.push(`checks ${JSON.stringify(a.checks.filter((c, i) => String(c) !== String(b.checks[i])))} became ${JSON.stringify(b.checks.filter((c, i) => String(c) !== String(a.checks[i])))}`);
  for (const k of Object.keys(a.totals)) if (!near(a.totals[k], b.totals[k])) off.push(`${k} ${a.totals[k]} became ${b.totals[k]}`);
  a.beams.flat().forEach((v, i) => { if (!near(v, b.beams.flat()[i])) off.push(`beam ${v} became ${b.beams.flat()[i]}`); });
  bad += off.length > 0;
  console.log(`${off.length ? "DIFFERS" : "same   "} ${id.padEnd(14)} ${a.seconds.toFixed(2)} s here, ${b.seconds.toFixed(2)} s in WebAssembly${off.length ? `\n   ${off.join("\n   ")}` : ""}`);
}
console.log(bad ? `${bad} of ${Object.keys(native).length} differ` : `all ${Object.keys(native).length} things are the same`);
process.exit(bad ? 1 : 0);
