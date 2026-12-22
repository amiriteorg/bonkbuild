import csv
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from bonkbuild import mech, pipeline
from bonkbuild.db import default_db
from bonkbuild.export import _csv, files, wiring_csv
from bonkbuild.fly import Hover, find_bonk, run
from bonkbuild.intake import parse_goal
from bonkbuild.solver import apply, solve

from .conftest import GOALS

mujoco = pytest.importorskip("mujoco")


@pytest.mark.parametrize("name", GOALS)
def test_all_files_are_well_formed_and_weigh_the_same(name, solved):
    b = solved(name)[0]
    f = files(b)
    for x in ("robot.urdf", "robot.mjcf.xml", "wiring.svg"):
        ET.fromstring(f[x].encode())
    m = mujoco.MjModel.from_xml_string(f["robot.mjcf.xml"])
    if b.vehicle_type != "manipulator":
        assert sum(m.body_mass) * 1000 == pytest.approx(b.physics["auw_g"], rel=0.02)
        urdf = sum(float(e.get("value")) for e in ET.fromstring(f["robot.urdf"].encode()).iter("mass"))
        assert urdf * 1000 == pytest.approx(b.physics["auw_g"], rel=0.02)
        assert sum(x.mass_g for x in b.bom) <= b.physics["auw_g"]


@pytest.mark.parametrize("name", ["swarm", "spec", "whoop", "x500"])
def test_hovers_in_mujoco(name, solved):
    b = solved(name)[0]
    m = mujoco.MjModel.from_xml_string(files(b)["robot.mjcf.xml"])
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    ctl = Hover.of(b, (0, 0, float(d.qpos[2]) + 0.5))
    for _ in range(3000):  # 6 s
        r = d.xmat[1].reshape(3, 3)
        d.ctrl[:] = ctl.step(tuple(d.qpos[:3]), tuple(d.qvel[:3]), tuple(r[:, 0]), tuple(r[:, 1]), tuple(r[:, 2]), tuple(d.qvel[3:6]), m.opt.timestep)
        mujoco.mj_step(m, d)
    miss = sum((a - t) ** 2 for a, t in zip(d.qpos[:3], ctl.target, strict=True)) ** 0.5
    assert miss < 0.05 and d.xmat[1][8] > 0.999
    assert sum(d.ctrl) == pytest.approx(b.physics["auw_g"] / 1000 * 9.81, rel=0.05), "holds exactly its own weight"


@pytest.mark.parametrize("name", ["rover", "tracks"])
def test_drives_straight_in_mujoco(name, solved):
    b = solved(name)[0]
    m = mujoco.MjModel.from_xml_string(files(b)["robot.mjcf.xml"])
    d = mujoco.MjData(m)
    d.ctrl[:] = 5
    for _ in range(2000):
        mujoco.mj_step(m, d)
    assert d.qpos[0] > 0.1 and abs(d.qpos[1]) < 0.1 * d.qpos[0]


def test_arm_holds_its_payload_pose_in_mujoco(solved):
    b = solved("arm")[0]
    m = mujoco.MjModel.from_xml_string(files(b)["robot.mjcf.xml"])
    d = mujoco.MjData(m)
    for _ in range(3000):
        mujoco.mj_step(m, d)
    assert max(abs(q) for q in d.qpos) < 0.1


@pytest.mark.skipif(find_bonk() is None, reason="Bonk isn't built on this machine")
@pytest.mark.parametrize("name", ["swarm", "whoop", "x500", "rover", "tracks"])
def test_flies_and_drives_in_bonk(name, solved):
    r = run(solved(name)[0], seconds=6 if name not in ("rover", "tracks") else 2)
    assert r["ok"], r


def test_ardupilot_names_and_values_exist(solved):
    known = {}
    for line in (Path(__file__).parent / "ardupilot_params.txt").read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            vehicle, name, *codes = line.split()
            known[vehicle, name] = codes[0].split(",") if codes else []
    seen = 0
    for goal, vehicle in (("swarm", "copter"), ("spec", "copter"), ("wing", "plane")):
        for line in files(solved(goal)[0])["ardupilot.param"].splitlines():
            if line.startswith("#"):
                continue
            name, value = line.split(",")
            seen += 1
            assert (vehicle, name) in known, f"{vehicle} has no {name}"
            codes = known[vehicle, name]
            if codes and codes[0].startswith("range:"):
                lo, hi = map(float, codes[0].split(":")[1:])
                assert lo <= float(value) <= hi, f"{name} {value} is outside {lo:g} to {hi:g}"
            elif codes and not name.startswith(("BATT_CAP", "MOT_BAT", "FLOW_ORIENT")):
                assert value in codes, f"{name} can't be {value}"
    assert seen > 40


def test_param_ports_match_the_wiring(solved, db):
    b = solved("swarm")[0]
    fc = next(db[x.part_id] for x in b.bom if x.category == "fc")
    params = dict(x.split(",") for x in files(b)["ardupilot.param"].splitlines() if not x.startswith("#"))
    for part, code in (("micoair_mtf_02p", "1"), ("seeed_xiao_esp32c3", "2")):
        wire = next(n for n in b.nets if n.from_part == part and n.net.endswith("_RX"))
        port = next(u.port for u in fc.uarts if u.name == wire.net.removesuffix("_RX"))
        assert params[f"{port}_PROTOCOL"] == code


def test_rover_pins_are_unique_and_match_the_wiring(solved, db):
    b = solved("rover")[0]
    header = dict(re.findall(r"#define PIN_(\w+)\s+\d+\s+// (\w+)", files(b)["pins.h"]))
    assert len(header) == len(set(header.values())) == 12
    mcu = next(db[x.part_id] for x in b.bom if x.category == "mcu")
    uart = [(u.rx_pin, u.tx_pin) for u in mcu.uarts]
    assert (header["LIDAR_RX"], header["LIDAR_TX"]) in uart, "serial only works on the chip's serial pins"
    wires = {n.net: (n.from_pin if n.from_part == mcu.id else n.to_pin) for n in b.nets if n.net in header}
    assert wires == header


def test_every_wire_ends_on_a_part_in_the_list(solved):
    for name in GOALS:
        b = solved(name)[0]
        ids = {x.part_id for x in b.bom} | ({"pololu_mini_plastic_120_hp"} if b.vehicle_type == "rover" else set())
        for n in b.nets:
            assert {n.from_part, n.to_part} <= ids, (name, n)
            assert n.from_pin and n.to_pin, (name, n)


def test_layout_is_balanced_and_collision_free(solved):
    for name in ("swarm", "spec", "whoop"):
        b = solved(name)[0]
        assert mech.collisions(b.solids) == []
        x, y, _ = mech.cog(b.solids)
        assert abs(x) < 0.5 and abs(y) < 0.5


def test_spreadsheet_formulas_are_defused(solved):
    assert _csv([["=HYPERLINK(1)", "+1", 3]]) == "'=HYPERLINK(1),'+1,3\n"
    rows = list(csv.reader(io.StringIO(wiring_csv(solved("swarm")[0]))))
    assert len({len(r) for r in rows}) == 1


def _segments(svg):
    """(net id, horizontal?, fixed coordinate, from, to) for every straight piece of wire."""
    out = []
    for i, d in enumerate(re.findall(r'<path d="([^"]+)"', svg)):
        x, y = map(float, re.match(r"M([\d.]+) ([\d.]+)", d).groups())
        for op, v in re.findall(r"([HV])([\d.]+)", d):
            v = float(v)
            if op == "H":
                out.append((i, True, y, *sorted((x, v))))
                x = v
            else:
                out.append((i, False, x, *sorted((y, v))))
                y = v
    return out


@pytest.mark.parametrize("name", GOALS)
def test_the_drawing_never_suggests_a_wrong_connection(name, solved):
    svg = files(solved(name)[0])["wiring.svg"]
    seg = [s for s in _segments(svg) if s[4] - s[3] > 0.1]
    for i, a in enumerate(seg):
        for b in seg[i + 1 :]:
            if a[0] != b[0] and a[1] == b[1] and abs(a[2] - b[2]) < 1:
                assert min(a[4], b[4]) - max(a[3], b[3]) <= 0.1, "two wires on one line"
    boxes = [tuple(map(float, m)) for m in re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="8"', svg)]
    for _, flat, at, lo, hi in seg:
        for x, y, w, h in boxes:
            inside = (y < at < y + h and min(hi, x + w) - max(lo, x) > 0.1) if flat else (x < at < x + w and min(hi, y + h) - max(lo, y) > 0.1)
            assert not inside, "a wire runs behind a part"


def test_micoair_v2_ports_and_motor_order_match_the_maker():
    """MicoAir's V2 port table and ArduPilot's MicoAir743v2 board file: UART5 to UART8 are SERIAL5 to SERIAL8. The pads next
    to the printed arrow are M3 (front left) and M1 (front right), which is ArduPilot's own X order, FRAME_TYPE 1."""
    db = default_db()
    for id in ("micoair743v2_aio_35a", "micoair743v2_aio_45a"):
        ports = {u.name: u.port for u in db[id].uarts}
        assert ports == {f"UART{i}": f"SERIAL{i}" for i in range(1, 9)}
        assert db[id].s.frame_type == 1
    b = pipeline.run("Small research drone for an indoor swarm of 5, safe around people, ESP-NOW, ROS 2 friendly").best
    where = {n.net: n.note.split(",")[0] for n in b.nets if n.kind == "motor"}
    assert where == {"M1": "front right", "M2": "rear left", "M3": "front left", "M4": "rear right"}
    uart = b.electrical_audit["uart_map"]
    assert uart == {"micoair_mtf_02p": "SERIAL4", "seeed_xiao_esp32c3": "SERIAL1", "radiomaster_ep1": "SERIAL6"}


def test_one_cell_gets_no_voltage_scaling(db):
    """ArduPilot accepts MOT_BAT_VOLT_MAX from 6 V up. One cell never gets there."""
    spec = apply(parse_goal(GOALS["spec"]), {"position_hold": False})
    b = next(b for b in solve(spec, db) if next(db[x.part_id] for x in b.bom if x.category == "battery").s.cells == 1)
    assert "MOT_BAT_VOLT" not in files(b)["ardupilot.param"]
