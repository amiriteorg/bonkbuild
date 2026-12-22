# /// script
# requires-python = ">=3.11"
# dependencies = ["trimesh==5.2.6", "fast-simplification==0.2.0", "numpy", "scipy", "networkx", "pycollada"]
# ///
"""Makes web/models/ from open robot models: fewer triangles, 16-bit numbers, the licence next to each one.

    uv run scripts/build_meshes.py

The results are in git, so nobody has to run this. Every download is pinned to a commit and a SHA-256, and refused if it differs.
A pack is <name>.bin plus an entry in index.json: per mesh the counts, the offset in the file, and the step and corner that turn
the 16-bit positions back into millimetres.
"""

from __future__ import annotations

import hashlib
import io
import json
import urllib.request
from pathlib import Path

import numpy as np
import trimesh
from trimesh.transformations import euler_matrix

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "models"
PINS_FILE = ROOT / "scripts" / "mesh_pins.json"
PINS: dict[str, str] = json.loads(PINS_FILE.read_text(encoding="utf-8")) if PINS_FILE.exists() else {}
RAW = "https://raw.githubusercontent.com/"
SO101 = RAW + "TheRobotStudio/SO-ARM100/141aea7bcac2744d92998e30268c413202a56f96/"
X500 = RAW + "PX4/PX4-gazebo-models/e5997f455e33ec071c7c677fc59a65781de496a4/models/x500_base/"
CF2 = RAW + "google-deepmind/mujoco_menagerie/a1fdbbd299fac0ac63c22b273f7eda270aed728b/bitcraze_crazyflie_2/"

# printed part of each link -> (mesh file, its place in the link: metres and roll, pitch, yaw), as in SO-ARM100's so101_new_calib.urdf
H = np.pi / 2
LINKS = {
    "base": [("base_motor_holder_so101_v1", (-0.00636471, -9.94414e-05, -0.0024), (H, 0, H)), ("base_so101_v2", (-0.00636471, 0, -0.0024), (H, 0, H)),
             ("waveshare_mounting_plate_so101_v2", (-0.0309827, -0.000199441, 0.0474), (H, 0, H))],
    "shoulder": [("motor_holder_so101_base_v1", (-0.0675992, -0.000177759, 0.0158499), (H, -H, 0)),
                 ("rotation_pitch_so101_v1", (0.0122008, 2.22413e-05, 0.0464), (-H, 0, 0))],
    "upper_arm": [("upper_arm_so101_v1", (-0.065085, 0.012, 0.0182), (np.pi, 0, 0))],
    "lower_arm": [("under_arm_so101_v1", (-0.0648499, -0.032, 0.0182), (np.pi, 0, 0)),
                  ("motor_holder_so101_wrist_v1", (-0.0648499, -0.032, 0.018), (-np.pi, 0, 0))],
    "wrist": [("wrist_roll_pitch_so101_v2", (0, -0.028, 0.0181), (-H, -H, 0))],
    "gripper": [("wrist_roll_follower_so101_v1", (0, -0.000218214, 0.000949706), (-np.pi, 0, 0))],
    "jaw": [("moving_jaw_so101_v1", (0, 0, 0.0189), (0, 0, 0))],
}  # fmt: skip


def fetch(url: str, name: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "bonkbuild-build/0.1"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    if PINS.setdefault(name, got) != got:
        raise SystemExit(f"{url}\n  expected sha256 {PINS[name]}\n  got             {got}")
    return data


def mesh(url: str, name: str) -> dict[str, trimesh.Trimesh]:
    """Millimetres, with the parts of a scene apart."""
    m = trimesh.load(io.BytesIO(fetch(url, name)), file_type=url.rsplit(".", 1)[1], process=True, maintain_order=False)
    parts = {k: g for k, g in m.geometry.items()} if isinstance(m, trimesh.Scene) else {"": m}
    if isinstance(m, trimesh.Scene):  # the scene graph holds the unit and the up axis
        for node in m.graph.nodes_geometry:
            t, g = m.graph[node]
            parts[g] = m.geometry[g].copy().apply_transform(t)
    return {k: p.apply_scale(1000) for k, p in parts.items()}


def fewer(m: trimesh.Trimesh, faces: int) -> trimesh.Trimesh:
    m = trimesh.Trimesh(m.vertices, m.faces, process=True)
    m.merge_vertices(merge_tex=True, merge_norm=True)
    for _ in range(8):  # one pass gives up early on a part with many small holes
        if len(m.faces) <= faces * 1.05:
            break
        m = m.simplify_quadric_decimation(face_count=faces, aggression=8)
    return m


def pack(name: str, meshes: dict[str, trimesh.Trimesh], about: dict) -> dict:
    blob, entry = b"", {}
    for key, m in meshes.items():
        lo, hi = m.bounds
        step = float(max(hi - lo)) / 65535
        v = np.round((m.vertices - lo) / step).astype("<u2")
        wide = len(v) > 65535
        entry[key] = {"at": len(blob), "v": len(v), "f": len(m.faces), "wide": wide, "step": step, "min": [round(float(x), 4) for x in lo]}
        blob += v.tobytes() + b"\0" * (len(v) * 6 % 4)
        blob += m.faces.astype("<u4" if wide else "<u2").tobytes()
        blob += b"\0" * (-len(blob) % 4)
    (OUT / f"{name}.bin").write_bytes(blob)
    print(f"{name}: {sum(e['f'] for e in entry.values())} triangles, {len(blob) / 1000:.0f} kB")
    return about | {"meshes": entry}


def so101() -> dict:
    files = {f for link in LINKS.values() for f, *_ in link} | {"sts3215_03a_v1", "sts3215_03a_no_horn_v1"}
    raw = {f: mesh(f"{SO101}Simulation/SO101/assets/{f}.stl", f"so101/{f}.stl")[""] for f in sorted(files)}
    slim = {f: fewer(m, 2200 if f.startswith("sts") else 700 if "plate" in f else 3400) for f, m in raw.items()}
    out = {"servo": slim["sts3215_03a_v1"], "servo_plain": slim["sts3215_03a_no_horn_v1"]}  # bonkbuild/looks/arm.py puts these in place
    for link, items in LINKS.items():
        out[link] = trimesh.util.concatenate([slim[f].copy().apply_transform(at(p, r)) for f, p, r in items])
    (OUT / "so101.LICENSE.txt").write_bytes(fetch(SO101 + "LICENSE", "so101/LICENSE"))
    return pack("so101", out, {"title": "SO-101 arm", "by": "The Robot Studio and Hugging Face", "url": "https://github.com/TheRobotStudio/SO-ARM100",
                               "licence": "Apache-2.0", "changed": "fewer triangles, joined per link"})  # fmt: skip


def at(p: tuple, r: tuple) -> np.ndarray:
    t = euler_matrix(*r, "sxyz")
    t[:3, 3] = np.array(p) * 1000
    return t


def x500() -> dict:
    out = {}
    share = {"CarbonFiber-mesh": 5000, "LandingPlastic-mesh": 6000, "FMUK66-mesh": 6000, "Metal-mesh": 4000}
    for k, m in mesh(X500 + "meshes/NXP-HGD-CF.dae", "x500/NXP-HGD-CF.dae").items():
        out["frame_" + k.removesuffix("-mesh")] = fewer(m, share.get(k, 1600))
    out["motor_base"] = fewer(mesh(X500 + "meshes/5010Base.dae", "x500/5010Base.dae")["Body1_001-mesh"], 1500)
    bell = mesh(X500 + "meshes/5010Bell.dae", "x500/5010Bell.dae")
    out |= {"bell_ring": bell["Body1-mesh"], "bell": fewer(bell["Body2-mesh"], 2000)}
    for way in ("ccw", "cw"):
        out[f"prop_{way}"] = fewer(mesh(X500 + f"meshes/1345_prop_{way}.stl", f"x500/1345_prop_{way}.stl")[""], 2200)
    (OUT / "x500.LICENSE.txt").write_bytes(fetch(X500 + "LICENSE", "x500/LICENSE"))
    return pack("x500", out, {"title": "X500 frame", "by": "Rudis Laboratories, in PX4's simulation models", "url": "https://github.com/PX4/PX4-gazebo-models",
                              "licence": "BSD-3-Clause", "changed": "fewer triangles"})  # fmt: skip


def cf2() -> dict:
    out = {f"part_{i}": fewer(mesh(f"{CF2}assets/cf2_{i}.obj", f"cf2/cf2_{i}.obj")[""], 6000) for i in range(7)}
    (OUT / "cf2.LICENSE.txt").write_bytes(fetch(CF2 + "LICENSE", "cf2/LICENSE"))
    return pack("cf2", out, {"title": "Crazyflie 2", "by": "W. Hönig, in MuJoCo Menagerie", "url": "https://github.com/google-deepmind/mujoco_menagerie",
                             "licence": "MIT", "changed": "fewer triangles"})  # fmt: skip


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    first = not PINS
    index = {"so101": so101(), "x500": x500(), "cf2": cf2()}
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if first:
        PINS_FILE.write_text(json.dumps(PINS, indent=2, sort_keys=True) + "\n", encoding="utf-8")
