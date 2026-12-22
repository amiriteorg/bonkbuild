"""The 3D drawings: is every part drawn, in the size the fit check uses, and does the CAD file show the same machine?"""

import json
import math
from pathlib import Path

import pytest

from bonkbuild.db import default_db
from bonkbuild.looks import SHAPE_FROM, cad, gear, parts, scene
from bonkbuild.looks.kit import MATERIALS, euler, mul, on, rpy

from .conftest import GOALS

ROOT = Path(__file__).parent.parent
MACHINES = [g for g in GOALS if g != "spec"]


def spots(shapes):
    """Points on the outside of a drawing, enough to measure it."""
    for s in shapes:
        k = s["k"]
        if k == "set":
            own = list(spots(s["s"]))
        elif k == "ext":
            o = s["o"]
            flat = [(o["c"][0] + o["c"][2] * math.cos(a), o["c"][1] + o["c"][2] * math.sin(a)) for a in (0, 1.57, 3.14, 4.71)] if isinstance(o, dict) else o
            own = [(x, y, z) for x, y in flat for z in (0, s["t"])]
        elif k == "rev":
            own = [(r * math.cos(a), r * math.sin(a), z) for r, z in s["p"] for a in (0, 1.57, 3.14, 4.71)]
        elif k == "loft":
            own = [p for ring in s["r"] for p in ring]
        elif k == "tri":
            own = [s["v"][i : i + 3] for i in range(0, len(s["v"]), 3)]
        elif k == "tube":
            own = s["p"]
        else:  # words, and the open meshes, which are measured when they are built
            continue
        for a in s.get("at", [[0, 0, 0]]):
            x, y, z = a[3:6] if len(a) > 3 else (0, 0, 0)
            m = mul(rpy(x, 0, 0), mul(rpy(0, y, 0), rpy(0, 0, z)))  # each turn about the axes the last one left
            for p in own:
                q = on(m, tuple(p))
                yield q[0] + a[0], q[1] + a[1], q[2] + a[2]


def box(shapes):
    xyz = list(zip(*spots(shapes), strict=True))
    return [(min(v), max(v)) for v in xyz] if xyz else None


def drawn(sc, solid):
    """The box around the drawing that stands for this solid."""
    i = min((i for i in sc["items"] if i["part"] == solid.part_id), key=lambda i: math.dist(i["pos"][:2], solid.pos[:2]))
    return box([{"k": "set", "s": sc["looks"][i["look"]], "at": [[*i["pos"], *i.get("turn", [0, 0, 0])]]}])


@pytest.mark.parametrize("goal", MACHINES)
def test_every_part_of_every_machine_is_drawn(goal, solved, db):
    b = solved(goal)[0]
    sc = json.loads(json.dumps(scene(b, db)))
    there = {i["part"] for i in sc["items"]}
    assert {s.part_id for s in b.solids} - there <= {"wiring"}
    assert {i["src"] for i in sc["items"]} <= SHAPE_FROM.keys()
    assert all(m in MATERIALS or m.startswith("#") for m in sc["materials"])
    assert len(sc["looks"]) == len({i["look"] for i in sc["items"]}), "a drawing nobody uses"


@pytest.mark.parametrize("goal", MACHINES)
def test_boards_and_batteries_are_drawn_where_and_as_big_as_the_fit_check_has_them(goal, solved, db):
    b = solved(goal)[0]
    sc = scene(b, db)
    for s in b.solids:
        battery = s.part_id in db.parts and db[s.part_id].category == "battery"
        if not (battery or s.part_id in parts.LOOKS) or s.part_id == "radiomaster_ep1":  # its antenna sticks out, and may bend
            continue
        a = math.radians(s.yaw_deg)
        w, d = (abs(s.size[0] * math.cos(a)) + abs(s.size[1] * math.sin(a)), abs(s.size[0] * math.sin(a)) + abs(s.size[1] * math.cos(a)))
        for (low, high), at, size in zip(drawn(sc, s), s.pos, (w, d, s.size[2]), strict=True):
            assert at - size / 2 - 2.5 < low and high < at + size / 2 + 3, f"{s.label} sticks out"
            assert high - low > size * 0.6, f"{s.label} is drawn too small"


def test_every_board_has_a_drawing(db):
    kinds = {"fc", "mcu", "driver", "regulator", "compass", "flow_sensor", "range_sensor", "receiver", "gnss", "lidar", "encoder", "servo_bus", "addon"}
    assert {p.id for p in db.parts.values() if p.category in kinds} <= parts.LOOKS.keys()


@pytest.mark.parametrize("angles", [(0, 0, 0), (90, 90, 0), (90, 0, 90), (10, 20, 30), (-170, 45, 200)])
def test_angles_survive_the_way_there_and_back(angles):
    m = rpy(*angles)
    turn = euler(m)
    b3 = pytest.importorskip("build123d")
    for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):  # the CAD kernel has to turn a part the same way we do
        assert tuple((b3.Location((0, 0, 0), tuple(turn)) * b3.Location(v)).position) == pytest.approx(on(m, v), abs=1e-6)


def test_open_models_come_with_their_licence(solved, db):
    folder = ROOT / "web" / "models"
    packs = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    for name, pack in packs.items():
        assert pack["licence"] in {"Apache-2.0", "BSD-3-Clause", "MIT"} and pack["url"].startswith("https://github.com/")
        assert len((folder / f"{name}.LICENSE.txt").read_text(encoding="utf-8")) > 500
        last = max(pack["meshes"].values(), key=lambda m: m["at"])
        assert last["at"] + last["v"] * 6 + last["f"] * 3 * (4 if last["wide"] else 2) <= (folder / f"{name}.bin").stat().st_size

    def names(shapes):
        for s in shapes:
            yield from names(s["s"]) if s["k"] == "set" else [s["n"]] if s["k"] == "mesh" else []

    used = {n for g in ("x500", "arm") for look in scene(solved(g)[0], db)["looks"] for n in names(look)}
    assert used and all(n.split("/")[1] in packs[n.split("/")[0]]["meshes"] for n in used)


def test_the_cad_file_shows_the_same_machine(solved, db, tmp_path):
    b3 = pytest.importorskip("build123d")
    b = solved("whoop")[0]
    sc = scene(b, db)
    cad.export(sc, {x.part_id: x.name for x in b.bom}, tmp_path / "machine.step")
    back = b3.import_step(str(tmp_path / "machine.step"))
    whole = box([{"k": "set", "s": sc["looks"][i["look"]], "at": [[*i["pos"], *i.get("turn", [0, 0, 0])]]} for i in sc["items"]])
    size = back.bounding_box()
    for k, axis in enumerate("XYZ"):
        assert getattr(size.min, axis) == pytest.approx(whole[k][0], abs=1.0) and getattr(size.max, axis) == pytest.approx(whole[k][1], abs=1.0)
    assert len(back.children) == len(sc["items"]) and all(s.volume > 0 for s in back.solids())
    assert any("Meteor75 Pro II" in c.label for c in back.children)


def test_a_hole_over_the_edge_is_cut_out_all_the_same():
    pytest.importorskip("build123d")
    square, bite = [[0, 0], [10, 0], [10, 10], [0, 10]], {"c": [10, 5, 2]}
    assert cad.solid({"k": "ext", "m": "steel", "o": square, "h": [bite], "t": 1}).volume == pytest.approx(100 - math.pi * 2, rel=1e-3)


STICKS_OUT = {  # all of these lie beside the case or have room under them
    "adafruit_thermocouple_k": "a meter of wire", "adafruit_neopixel_strip150": "on its reel", "adafruit_ds18b20": "cable", "adafruit_door_switch": "two halves",
    "adafruit_tt_motor": "shaft on both sides", "adafruit_standard_servo": "horn", "feetech_fs5103r": "horn", "feetech_fs5115m": "horn", "towerpro_mg92b": "horn", "towerpro_sg92r": "horn",
    "dfrobot_soil": "plug", "adafruit_pir": "pins, over the free space for wires",
}  # fmt: skip
GEAR = [p for p in default_db().parts.values() if gear.draw(p)]


def test_every_module_and_load_has_a_drawing():
    db = default_db()
    assert [p.id for c in ("module", "load", "panel") for p in db.of(c) if not gear.draw(p) and not getattr(p.s, "on", None)] == []


@pytest.mark.parametrize("part", GEAR, ids=[p.id for p in GEAR])
def test_drawings_of_modules_have_a_body_and_stay_near_their_size(part):
    shapes = gear.draw(part).shapes
    for s in shapes:
        if s["k"] == "ext":
            assert s["t"] > 2 * s.get("b", 0) >= 0 < s["t"], f"{part.id}: thickness {s['t']}, edge {s.get('b', 0)}"
    if part.dimensions_mm and part.id not in STICKS_OUT:
        m, at = part.dimensions_mm, box([s for s in shapes if s["k"] != "tube"])  # loose wires may go where they like
        for (low, high), want in zip(at, (m.l, m.w, m.h), strict=True):
            assert want * 0.5 - 3 <= high - low <= want * 1.15 + 4, f"{part.id} is drawn {[round(b - a, 1) for a, b in at]}, but is {(m.l, m.w, m.h)}"
        assert at[2][0] > -2.5, f"{part.id} is drawn {-at[2][0]:.1f} mm into the floor"
