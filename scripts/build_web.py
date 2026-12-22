"""Builds the parts of web/ that aren't in git: the Python engine for the browser and the example shown first.

    python scripts/build_web.py            everything, for static hosting (about 14 MB from jsdelivr, once)
    python scripts/build_web.py --three    only refresh the vendored three.js that is in git

Every download is pinned to a SHA-256 below and refused if it differs. `bonkbuild serve` needs none of this: it runs
the engine natively.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/"
THREE = "https://registry.npmjs.org/three/-/three-0.187.0.tgz"
PINS: dict[str, str] = json.loads((ROOT / "scripts" / "web_pins.json").read_text(encoding="utf-8"))
THREE_FILES = {
    "package/build/three.module.js": "three.module.js",
    "package/build/three.core.js": "three.core.js",
    "package/examples/jsm/controls/OrbitControls.js": "OrbitControls.js",
    "package/examples/jsm/environments/RoomEnvironment.js": "RoomEnvironment.js",
    "package/examples/jsm/utils/BufferGeometryUtils.js": "BufferGeometryUtils.js",
    "package/examples/jsm/exporters/GLTFExporter.js": "GLTFExporter.js",
    "package/LICENSE": "LICENSE",
}


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "bonkbuild-build/0.1"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    got, want = hashlib.sha256(data).hexdigest(), PINS.get(url.rsplit("/", 1)[1])
    if got != want:
        raise SystemExit(f"{url}\n  expected sha256 {want}\n  got             {got}")
    return data


def three() -> None:
    out = WEB / "vendor" / "three"
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(fetch(THREE))) as t:
        for src, dst in THREE_FILES.items():
            member = t.extractfile(src)
            assert member
            text = member.read().decode()
            # The page allows no inline script, so no import map: point the add-ons at the file next to them.
            (out / dst).write_text(text.replace("from 'three'", "from './three.module.js'"), encoding="utf-8")


def pyodide() -> None:
    out = WEB / "vendor" / "pyodide"
    out.mkdir(parents=True, exist_ok=True)
    for name in PINS:
        if name.startswith("three-"):
            continue
        path = out / name
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != PINS[name]:
            path.write_bytes(fetch(PYODIDE + name))


def engine() -> None:
    """The package and the parts database as one zip, with fixed timestamps so equal input gives equal bytes."""
    files = {p.relative_to(ROOT).as_posix(): p for p in sorted((ROOT / "bonkbuild").rglob("*.py"))}
    files |= {f"bonkbuild/_data/{p.relative_to(ROOT).as_posix()}": p for p in sorted((ROOT / "parts_db").rglob("*.yaml"))}
    with zipfile.ZipFile(WEB / "engine.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in files.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), p.read_bytes(), zipfile.ZIP_DEFLATED)


def example() -> None:
    sys.path.insert(0, str(ROOT))
    from bonkbuild.api import handle

    goal = json.loads((WEB / "examples.json").read_text(encoding="utf-8"))[0]["goal"]
    r = handle({"op": "solve", "goal": goal})
    f = handle({"op": "files", "spec": r["spec"], "key": r["builds"][0]["key"]})
    m = handle({"op": "model", "spec": r["spec"], "key": r["builds"][0]["key"]})
    (WEB / "example.json").write_text(json.dumps({"goal": goal, "result": r, "files": f["files"], "model": m["model"], "steps": m["steps"]}), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--three", action="store_true")
    if ap.parse_args().three:
        three()
    else:
        pyodide()
        engine()
        example()
        size = sum(p.stat().st_size for p in WEB.rglob("*") if p.is_file())
        print(f"web/ is ready to host, {size / 1e6:.1f} MB")
