"""Things that fly: a quadcopter that hovers, and a plane on its wings."""

import pytest
from pydantic import ValidationError

from bonkbuild.things import air, judge
from bonkbuild.things.model import Air, Thing, Wish

DISC = {"kind": "cylinder", "d": 127, "h": 10}
ROTOR = {"piece": "prop", "d": 127, "pitch": 114.3, "volts": 14.4, "kv": 1750, "ohm": 0.06, "idle": 1.3, "amps": 45}


def copter(battery_x=0.0, battery_g=180.0, reach=90, **rotor):
    spots = [[x * reach, y * reach, 30, 0, 0, 0] for x in (1, -1) for y in (1, -1)]
    return {
        "name": "Copter",
        "pieces": [
            {"id": "frame", "label": "Frame", "shapes": [{"kind": "box", "size": [250, 250, 4]}]},
            {"id": "motor", "label": "Motor", "make": "buy", "grams": 33, "usd": 15, "shapes": [{"kind": "cylinder", "d": 28, "h": 25}],
             "at": [[x, y, 4.5, *t] for x, y, _, *t in spots]},
            {"id": "prop", "label": "Propeller", "make": "buy", "grams": 4, "usd": 1, "shapes": [DISC], "at": spots},
            {"id": "battery", "label": "Battery", "make": "buy", "grams": battery_g, "usd": 25, "shapes": [{"kind": "box", "size": [40, 40, 30]}],
             "at": [[battery_x, 0, -31, 0, 0, 0]]},
        ],
        "stands": False,
        "air": {"rotors": [ROTOR | rotor]},
        "goals": [{"label": "Flies for", "value": "60 * 1.5 * 14.8 * 0.8 / all_hover", "at_least": 5, "unit": "min"},
                  {"label": "Spare", "value": "all_spare", "at_least": 1.8}],
    }  # fmt: skip


def plane(battery_x=200.0, speed=19.0, span=1000, tail=True, **air):
    half = [{"kind": "outline", "h": span / 2, "points": [[-100, 0], [-60, 14], [40, 18], [100, 4], [98, 0]]}]
    pieces = [
        {"id": "left", "label": "Left wing", "shapes": half, "at": [[0, 20, 20, 90, 0, 180]]},
        {"id": "right", "label": "Right wing", "shapes": half, "at": [[0, -20, 20, 90, 0, 0]]},
        {"id": "body", "label": "Body", "shapes": [{"kind": "box", "size": [700, 40, 5]}], "at": [[-100, 0, 0, 0, 0, 0]]},
        {"id": "battery", "label": "Battery", "make": "buy", "grams": 700, "usd": 20, "shapes": [{"kind": "box", "size": [60, 30, 12]}],
         "at": [[battery_x, 0, 6, 0, 0, 0]]},
        {"id": "prop", "label": "Propeller", "make": "buy", "grams": 10, "usd": 3, "shapes": [{"kind": "cylinder", "d": 203, "h": 10}],
         "at": [[260, 0, 0, 0, 90, 0]]},
    ]  # fmt: skip
    if tail:
        pieces.append({"id": "tail", "label": "Tailplane", "shapes": [{"kind": "box", "size": [100, 400, 3]}], "at": [[-390, 0, 6, 0, 0, 0]]})
    rotor = {"piece": "prop", "d": 203, "pitch": 152, "volts": 10.8, "kv": 1500}
    return {"name": "Plane", "pieces": pieces, "stands": False,
            "air": {"rotors": [rotor], "wings": ["left", "right"] + ["tail"] * tail, "speed": speed} | air}  # fmt: skip


def look(d):
    w = judge.work(Wish(drawn=Thing.model_validate(d), printer_mm=(2000, 2000, 2000)))
    return w, {c.id: c for c in w.checks}


def test_a_copter_hovers():
    w, c = look(copter())
    assert c["level"].status == c["lifts"].status == c["hover"].status == "PASS"
    assert 2 < w.totals["spare"] < 6 and 40 < w.totals["hover"] < 160 and w.totals["cruise"] == 0
    assert c["goal_0"].value == pytest.approx(60 * 1.5 * 14.8 * 0.8 / w.totals["hover"], abs=0.01) and c["amps_prop"].status == "PASS"


def test_weight_off_the_middle():
    a = look(copter(20))[1]["level"]
    assert a.value > 1.05 and "more than an even share" in a.detail
    b = look(copter(0))[0].totals["hover"]
    assert look(copter(20))[0].totals["hover"] > b
    c = look(copter(300, 900))[1]
    assert c["level"].status == "FAIL" and "towards +x" in c["level"].detail and c["lifts"].status == "FAIL"


def test_too_heavy_and_too_much_for_the_motor():
    _, c = look(copter(0, 4000))
    assert c["lifts"].status == "FAIL"
    _, c = look(copter(kv=3500, amps=30))
    assert c["amps_prop"].status == "FAIL" and "smaller propeller" in c["amps_prop"].detail


def test_propellers_that_overlap():
    assert "overlap" not in look(copter())[1]
    assert "overlap by" in look(copter(reach=55))[1]["overlap"].detail


def test_a_plane_flies():
    w, c = look(plane())
    assert {k: c[k].status for k in ("speed", "climbs", "cruise")} == dict.fromkeys(("speed", "climbs", "cruise"), "PASS")
    assert 8 < w.totals["stall"] < 14 and 40 < w.totals["cruise"] < 120 and 0 < w.totals["spare"] < 4
    assert look(plane(speed=0.9 * w.totals["stall"]))[1]["speed"].status == "FAIL"


def test_the_balance_of_a_plane():
    at = {x: look(plane(x))[1]["balance"] for x in (-300, 200, 260)}
    assert at[-300].status == "FAIL" and "behind" in at[-300].detail and "forward" in at[-300].detail
    assert at[-300].value < at[200].value < at[260].value and at[200].status == "PASS"


def test_a_tail_makes_it_steadier():
    main, tail = air.Wing(0.2, 1, 0.05, 0.2, True), air.Wing(0.04, 0.4, -0.4, 0.1, False)
    alone, both = air.Plane([main], 0.5, 10), air.Plane([main, tail], 0.6, 10)
    assert alone.neutral == pytest.approx(0.05) and both.neutral < 0.03
    canard = air.Plane([main, air.Wing(0.04, 0.4, 0.5, 0.1, False)], 0.6, 10)
    assert canard.neutral > 0.08  # a small wing in front does the opposite


def test_a_wing_is_read_from_its_shape():
    from bonkbuild.things.draw import Draw

    d = Draw(Thing.model_validate(plane()))
    made = {m.piece.id: m for m in d.all()}
    main, tail = air.wings(d.k, [s for i in ("left", "right", "tail") for s, _ in made[i].placed])
    assert main.span == pytest.approx(1.04) and main.area == pytest.approx(0.208, rel=0.01) and main.curved  # with what the body covers
    assert main.at == pytest.approx(0.05, abs=0.001) and main.chord == pytest.approx(0.2)
    assert tail.area == pytest.approx(0.04) and not tail.curved


def test_a_glider_needs_no_motor():
    d = plane(rotors=[], speed=None)
    d["pieces"] = [p for p in d["pieces"] if p["id"] != "prop"]
    w, c = look(d)
    assert "for each meter of height" in c["speed"].detail and w.totals["cruise"] == 0 and "climbs" not in c


def test_what_makes_no_sense_is_said():
    with pytest.raises(ValidationError, match="rotors or wings"):
        Air()
    with pytest.raises(ValueError, match="no piece that exists: motor2"):
        look(copter(motor="motor2"))
    with pytest.raises(ValueError, match="face forward"):
        look(plane(wings=[]))
    with pytest.raises(ValueError, match="whole disc"):
        look(copter(d=300))
    with pytest.raises(ValueError, match="only when `air` is filled in"):
        look(copter() | {"air": None})


def test_code_moves_the_battery_until_a_plane_balances():
    from bonkbuild.schemas import RequirementsSpec
    from bonkbuild.things.tune import tune

    d = plane("far")
    d["sizes"] = [{"id": "far", "label": "Battery place", "value": 20, "min": -100, "max": 220, "tune": True}]
    wish = Wish(drawn=Thing.model_validate(d), printer_mm=(2000, 2000, 2000))
    assert {c.id: c for c in judge.work(wish).checks}["balance"].status == "FAIL"
    better = tune(RequirementsSpec(vehicle_type="object", object=wish), 30).object
    by = {c.id: c for c in judge.work(better).checks}
    assert by["balance"].status == "PASS" and by["balance"].value > 5
