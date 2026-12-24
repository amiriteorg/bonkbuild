"""Our sums against what others have measured. The files in measured/ name who measured it, and under which license."""

import csv
import re
from pathlib import Path

import pytest

from bonkbuild.things import air, ground, water
from bonkbuild.things.judge import STUFF
from bonkbuild.things.lift import _list, _n

HERE = Path(__file__).parent / "measured"


def rows(name):
    lines = [x for x in (HERE / name).read_text(encoding="utf-8").splitlines() if not x.startswith("#")]
    return [{k: v if k in ("hull", "name", "part") else float(v or "nan") for k, v in r.items()} for r in csv.DictReader(lines)]


def between(ratios, low, high, middle=0.1):
    """Nine of ten lie between these, and they are neither too high nor too low as a whole."""
    r = sorted(ratios)
    n = len(r)
    assert r[n // 2] == pytest.approx(1, abs=middle), r[n // 2]
    assert r[n // 20] > low and r[-1 - n // 20] < high, (r[n // 20], r[-1 - n // 20])
    return n


def drag_of(r):
    """Our drag of a hull as in the towing tank, per 1000 of its weight."""
    long = r["rn"] * water.NU / (r["fn"] * (9.81) ** 0.5)
    long = long ** (2 / 3)  # the length that gives this Froude and this Reynolds number together
    volume = (long / r["slender"]) ** 3
    f = water.Float(0, 0, 0, 0, 0, 180, long * 1000, 0, r["wet"] * volume ** (2 / 3) * 1e6, volume * 1e9)
    return f.drag(r["fn"] * (9.81 * long) ** 0.5) / (998 * 9.81 * volume) * 1000


@pytest.mark.parametrize(("low", "high"), [(0.12, 0.3), (0.3, 0.45), (0.45, 0.65), (0.65, 1.2)])
def test_the_drag_of_a_boat(low, high):
    ratios = sorted(drag_of(r) / r["pull"] for r in rows("hulls.csv") if low <= r["fn"] < high)
    n = len(ratios)
    assert n > 90
    assert ratios[n // 2] == pytest.approx(1, abs=0.05)  # neither too high nor too low
    assert ratios[n // 20] > 0.7 and ratios[-1 - n // 20] < 1.3  # nine out of ten


def test_propellers():
    still, moving = [], []
    for r in rows("propellers.csv"):
        p, n = air.Prop(r["d"] * 0.0254, r["pitch"] * 0.0254, r["blades"]), r["rpm"] / 60
        v, q = r["j"] * n * p.d, air.RHO * n**2 * p.d**4
        for of, watts in ((still, moving)[r["j"] > 0], False), ((still, moving)[r["j"] > 0], True):
            of.append(p.power(n, v) / (r["cp"] * q * n * p.d) if watts else p.thrust(n, v) / (r["ct"] * q))
    assert between(still, 0.7, 1.35) > 100 and between(moving, 0.65, 1.4) > 100


def test_small_fast_motors_on_the_bench_of_their_maker():
    """Racing drones, from the parts list: propellers from 4.5 inch, on batteries of 4 and 6 cells."""
    watts, full, turns = [], [], []
    for i in _list("thobby"):
        kv = _n(i.specs.get("KV"))
        ohm, idle = air.guess(kv or 1, i.grams or 50)
        sheet = {k: _n(v) for k, v in i.specs.items()}
        said = next((v / 1000 for k, v in sheet.items() if "Resistance" in k), 0)
        ohm = said if ohm / 8 < said < ohm * 8 else ohm
        idle = next((v for k, v in sheet.items() if k.startswith("Idle")), 0) or idle
        for k, v in i.specs.items():
            m = re.fullmatch(r"Measured at ([\d.]+) V with \S+, ([\d.]+)x([\d.]+)x(\d) in", k)
            if not m or not kv or float(m[2]) < 4.5:
                continue
            points = [tuple(map(float, p)) for p in re.findall(r"(\d+) g for (\d+) W at (\d+) rpm", v)]
            d = air.Drive(air.Prop(float(m[2]) * 0.0254, float(m[3]) * 0.0254, int(m[4])), air.Motor(kv, ohm, idle), float(m[1]))
            full.append(d.full()[0] / air.G * 1000 / max(points)[0])
            for g, w, n in points[1:]:
                watts.append(d.needs(g / 1000 * air.G)[0] / w)
                turns.append(d.prop.turns(g / 1000 * air.G) * 60 / n)
    assert between(full, 0.8, 1.65) > 100 and between(watts, 0.65, 1.4) > 400 and between(turns, 0.88, 1.17) > 400


def test_motors_with_propellers():
    watts, full, amps = [], [], []
    for r in rows("motors.csv"):
        ohm, idle = air.guess(r["kv"], r["motor_g"])
        ohm = r["ohm"] if ohm / 8 < r["ohm"] < ohm * 8 else ohm
        drive = air.Drive(air.Prop(r["d"] * 0.0254, r["pitch"] * 0.0254), air.Motor(r["kv"], ohm, idle if r["idle"] != r["idle"] else r["idle"]), r["volts"])
        watts.append(drive.needs(r["grams"] / 1000 * air.G)[0] / r["watts"])
        if r["percent"] == 100:
            newton, a = drive.full()
            full, amps = [*full, newton / (r["grams"] / 1000 * air.G)], [*amps, a / r["amps"]]
    assert between(watts, 0.8, 1.25) > 120  # none of them was used to fit the propellers
    # `REACH` was fitted to all 437 bench tests of T-Motor in the library, and these are some of them
    assert between(full, 0.8, 1.3) > 35 and between(amps, 0.8, 1.45, 0.15) > 35


def test_a_plane_that_flies_level():
    ratios = []
    for r in rows("planes.csv"):
        wing = air.Wing(r["area"], r["span"], 0, r["area"] / r["span"], True)
        plane = air.Plane([wing], 2.2 * r["area"], r["kg"] * air.G)
        drive = air.Drive(air.Prop(5 * 0.0254, 3.5 * 0.0254, 3), air.Motor(3550, 0.076, 1.29), r["volts"])
        assert r["speed"] > 0.95 * plane.stall  # it did fly that slowly
        if r["speed"] >= air.EASY * plane.stall:
            ratios.append(r["watts"] / drive.needs(plane.drag(r["speed"]), r["speed"])[0])
    # Its motor used to be guessed, with a seventh of the ohms on its data sheet. That hid how careful the drag is
    assert len(ratios) == 8 and 0.68 < min(ratios) and max(ratios) < 1.2, ratios


def test_gearmotors_under_load():
    """A straight line from running free to standing still. It takes the current a little too high, which is the careful side."""
    speed, current = [], []
    for r in rows("gearmotors.csv"):
        m, load = ground.Motor(r["rpm"], r["stop_kgcm"], r["stop_a"], r["idle_a"], r["volts"]), r["load_kgcm"] / r["stop_kgcm"]
        speed.append(m.rpm * (1 - load) / r["load_rpm"])
        current.append((m.idle + (m.amps - m.idle) * load) / r["load_a"])
    assert between(speed, 0.94, 1.06, 0.02) == between(current, 0.98, 1.26, 0.15) == 202


def test_we_load_nothing_with_more_than_two_fifths_of_what_broke_it():
    lines = [x for x in (HERE / "strength.csv").read_text(encoding="utf-8").splitlines() if not x.startswith("#")]
    for r in csv.DictReader(lines):
        assert r["mpa"] in r["quote"] and r["url"].startswith("https://doi.org/")
        assert getattr(STUFF[r["material"]], r["way"]) <= 0.4 * float(r["mpa"]), r


def test_wheels_on_grass():
    """Tires of 467 to 655 mm, towed over a pasture. Seven of them, so all have to fit."""
    ratios = [ground.Cart([ground.Wheel((0, 0), r["mm"])], 100, (0, 0, 0), "grass").drag() / 100 / r["short_10"] for r in rows("atv_tires.csv")]
    assert sorted(ratios)[3] == pytest.approx(1, abs=0.1) and min(ratios) > 0.75 and max(ratios) < 1.6, ratios
