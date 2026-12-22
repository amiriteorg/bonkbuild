"""Designs the first example all the way and saves it as web/finished/, so the hosted page can show a finished design.

    python scripts/build_finished.py    needs bonkbuild[design] and every outside tool: KiCad, PrusaSlicer, ArduPilot's simulator

Run it again when the first example picks other parts (tests/test_web.py says so) or when the design stage draws differently.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "web" / "finished"
LOOK = "Faceted, black with orange accents, hex vents"


def main() -> None:
    from bonkbuild import api, workshop

    goal = json.loads((ROOT / "web" / "examples.json").read_text(encoding="utf-8"))[0]["goal"]
    r = api.handle({"op": "solve", "goal": goal})
    machine = {"spec": r["spec"], "key": r["builds"][0]["key"]}
    if missing := workshop.handle({"op": "workshop", **machine})["missing"]:
        raise SystemExit(f"Not on this computer: {', '.join(missing)}. The page would show checks that didn't run.")
    with tempfile.TemporaryDirectory() as t:
        workshop.OUT = Path(t)
        job = workshop.handle({"op": "design", **machine, "look": LOOK})["job"]
        while not (p := workshop.handle({"op": "progress", "job": job}))["done"]:
            if p["failed"]:
                raise SystemExit(p["failed"])
            time.sleep(1)
        if bad := [c["label"] for c in p["checks"] if c["result"] != "pass"]:
            raise SystemExit(f"These checks didn't pass: {', '.join(bad)}")
        OUT.mkdir(exist_ok=True)
        for f in ("board/top.png", "board/bottom.png"):
            im = Image.open(workshop.jobs[job].folder / f)
            im.thumbnail((1000, 1000))
            im.save(OUT / Path(f).name, optimize=True)
    keep = ("state", "means", "signed_by", "signed_at", "checks", "waivers", "bench", "made", "solids", "physics", "model", "steps", "because")
    data = {"vehicle_type": r["spec"]["vehicle_type"], "key": machine["key"], "files": ["board/top.png", "board/bottom.png"]} | {k: p[k] for k in keep}
    (OUT / "design.json").write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"web/finished/: {p['state']}, {len(p['checks'])} checks, {sum(f.stat().st_size for f in OUT.iterdir()) / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
