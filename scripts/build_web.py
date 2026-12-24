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
MANIFOLD = "https://registry.npmjs.org/manifold-3d/-/manifold-3d-4.0.0.tgz"
MANIFOLD_FILES = ("manifold.js", "manifold.wasm", "LICENSE")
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
        if name.endswith(".tgz"):
            continue
        path = out / name
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != PINS[name]:
            path.write_bytes(fetch(PYODIDE + name))


def manifold() -> None:
    """The geometry engine. Python gets it from pip, the browser gets the same version as WebAssembly."""
    out = WEB / "vendor" / "manifold"
    out.mkdir(parents=True, exist_ok=True)
    if all((out / f).exists() for f in MANIFOLD_FILES) and (out / "version").exists() and (out / "version").read_text(encoding="utf-8") == MANIFOLD:
        return
    with tarfile.open(fileobj=io.BytesIO(fetch(MANIFOLD))) as t:
        for f in MANIFOLD_FILES:
            member = t.extractfile(f"package/{f}")
            assert member
            (out / f).write_bytes(member.read())
    (out / "version").write_text(MANIFOLD, encoding="utf-8")


LISTS = ("tmotor", "gensace", "carbon", "thobby", "iflight")  # bonkbuild/things/lift.py and fpv.py pick from them. The others are only fetched for a search


def engine() -> None:
    """The package, the parts database and the ready things as one zip, with fixed timestamps so equal input gives equal bytes."""
    files = {p.relative_to(ROOT).as_posix(): p for p in sorted((ROOT / "bonkbuild").rglob("*.py"))}
    files |= {f"bonkbuild/_data/{p.relative_to(ROOT).as_posix()}": p for p in sorted((ROOT / "parts_db").rglob("*.yaml"))}
    files |= {f"bonkbuild/_data/things/{p.name}": p for p in sorted((ROOT / "things").glob("*.yaml"))}
    files |= {f"bonkbuild/_data/library/{p.name}": p for p in (ROOT / "library" / f"{id}.jsonl" for id in LISTS)}
    with zipfile.ZipFile(WEB / "engine.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in files.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), p.read_bytes(), zipfile.ZIP_DEFLATED)


def library() -> None:
    """The lists of parts, for when the newest ones can't be fetched."""
    out = WEB / "library"
    out.mkdir(exist_ok=True)
    for p in (ROOT / "library").glob("*.jsonl"):
        (out / p.name).write_bytes(p.read_bytes())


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
        manifold()
        engine()
        library()
        example()
        size = sum(p.stat().st_size for p in WEB.rglob("*") if p.is_file())
        print(f"web/ is ready to host, {size / 1e6:.1f} MB")
