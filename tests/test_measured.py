"""Our sums against what others have measured. The files in measured/ name who measured it, and under which license."""

import csv
from pathlib import Path

import pytest

from bonkbuild.things import air, ground, water
from bonkbuild.things.judge import STUFF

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
    # `REACH` was fitted to 28 of these
    assert between(full, 0.8, 1.3) > 35 and between(amps, 0.8, 1.45, 0.15) > 35


def test_a_plane_that_flies_level():
    ratios = []
    for r in rows("planes.csv"):
        wing = air.Wing(r["area"], r["span"], 0, r["area"] / r["span"], True)
        plane = air.Plane([wing], 2.2 * r["area"], r["kg"] * air.G)
        drive = air.Drive(air.Prop(5 * 0.0254, 3.5 * 0.0254, 3), air.Motor(3550, *air.guess(3550, 20)), r["volts"])
        assert r["speed"] > 0.95 * plane.stall  # it did fly that slowly
        if r["speed"] >= air.EASY * plane.stall:
            ratios.append(r["watts"] / drive.needs(plane.drag(r["speed"]), r["speed"])[0])
    assert len(ratios) == 8 and 0.8 < min(ratios) and max(ratios) < 1.45, ratios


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
