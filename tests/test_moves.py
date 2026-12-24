"""What turns or slides: is the whole way free, and is the motor strong enough? Against sums done by hand."""

from math import cos, radians, sin, sqrt

import pytest

from bonkbuild.schemas import RequirementsSpec
from bonkbuild.things import moves
from bonkbuild.things.build import scene, solve
from bonkbuild.things.judge import work
from bonkbuild.things.model import Thing, Wish


def block(id, size, at=(0, 0, 0), **kw):
    return {"id": id, "label": id.title(), "make": "buy", "grams": 100, "usd": 1, "shapes": [{"kind": "box", "size": size}], "at": [[*at, 0, 0, 0]]} | kw


def built(pieces, *moving, **kw):
    drawn = Thing.model_validate({"name": "Test", "stands": False, "pieces": pieces, "moves": list(moving)} | kw)
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=drawn))
    b = solve(spec)
    return b, work(b.spec.object), {c.id: c for c in b.checks}


BASE = block("base", [100, 100, 10])
LID = block("lid", [100, 100, 5], (0, 0, 10))
OPEN = {"label": "Open", "joints": [{"pieces": ["lid"], "axis": [0, 1, 0], "at": [-50, 0, 15], "by": -110}]}


def test_a_size_the_page_hides_is_no_advice():
    """Changing a drawn tricopter ended in a KeyError: the search for what would make it work tried a size that the page doesn't list."""
    sizes = [{"id": "w", "label": "Width", "value": 100, "min": 10}, {"id": "d", "label": "Depth", "value": 100, "min": 10, "hide": True}]
    goals = [{"label": "Area", "value": "w * d", "at_most": 9000}]
    b, *_ = built([block("base", ["w", "d", 10])], sizes=sizes, goals=goals)
    assert b.status != "FEASIBLE" and [r.text.split(":")[0] for r in b.relaxations] == ["Width"]


def test_what_is_taken_off_before_is_not_in_the_way():
    """The arms of a tricopter folded while its propellers, which have to come off for that, stayed in the air."""
    wall = block("wall", [10, 100, 80]) | {"at": [[-65, 0, 0, 0, 0, 0], [300, 0, 0, 0, 0, 0]]}
    b, w, by = built([BASE, LID, wall], OPEN | {"off": ["wall.1"]})
    assert by["move_0"].status == "PASS" and "with the wall taken off" in by["move_0"].detail
    shown = scene(b)
    assert [shown["items"][i]["label"] for i in shown["moves"][0]["off"]] == ["Wall 1"]
    assert "off" not in scene(built([BASE, LID], OPEN)[0])["moves"][0]
    with pytest.raises(ValueError, match="mast"):
        built([BASE, LID], OPEN | {"off": ["mast"]})


def test_a_lid_that_opens_and_one_that_hits_something():
    b, w, by = built([BASE, LID], OPEN)
    assert by["move_0"].status == "PASS" and "from -110° to 0°" in by["move_0"].detail
    wall = block("wall", [10, 100, 80], (-65, 0, 0))  # from x -70 to -60, 10 mm behind the shaft
    b, w, by = built([BASE, LID, wall], OPEN)
    far, a, z, deep, box = w.moves[0].hit
    assert b.status != "FEASIBLE" and by["move_0"].status == "FAIL" and {a, z} == {"Lid", "Wall"}
    # As it swings past 90°, its upper side comes to x = -60 where 100 * sin(a - 90) reaches 10
    first = w.moves[0].first / w.moves[0].steps * 110
    assert 94 < first < 104 and "Lid and wall are in the same place" in by["move_0"].detail


def test_it_is_caught_between_the_ends_too():
    """At the start and at the end the arm is free. Only on the way is there a post."""
    arm = block("arm", [60, 6, 6], (30, 0, 0))
    post = block("post", [6, 6, 20], (35, 35, 0))
    _, w, by = built([arm, post], {"label": "Swing", "joints": [{"pieces": ["arm"], "by": 90}]})
    assert by["move_0"].status == "FAIL" and 35 < w.moves[0].hit[0] < 55


def test_a_shin_goes_along_with_its_thigh():
    thigh = block("thigh", [100, 10, 10], (50, 0, 0))
    shin = block("shin", [80, 10, 10], (142, 0, 0))
    joints = [{"pieces": ["shin"], "at": [101, 0, 0], "by": "40 * way"}, {"pieces": ["thigh", "shin"], "by": "30 * way"}]
    _, w, _ = built([thigh, shin], {"label": "Step", "joints": joints})
    turn, at = w.moves[0].shown[-1][1]["shin", 0]
    x, y = 101 + 41 * cos(radians(40)), 41 * sin(radians(40))
    assert at[:2] == pytest.approx([x * cos(radians(30)) - y * sin(radians(30)), x * sin(radians(30)) + y * cos(radians(30))])
    assert moves.angles(turn)[2] == pytest.approx(70)


def test_a_crank_pushes_a_slider():
    """The slide is a sum, so linkages work without anything special."""
    way = "20 * cos(360 * way) + sqrt(60 ^ 2 - (20 * sin(360 * way)) ^ 2) - 80"
    m = {"label": "Pump", "loop": True, "joints": [{"pieces": ["crank"], "by": 360}, {"pieces": ["head"], "how": "slide", "axis": [2, 0, 0], "by": way}]}
    _, w, by = built([block("crank", [20, 5, 5], (10, 0, 0)), block("head", [10, 10, 10], (90, 0, 0))], m)
    assert by["move_0"].status == "PASS"
    quarter = w.moves[0].shown[6][1]["head", 0][1][0]
    assert quarter == pytest.approx(90 + sqrt(60**2 - 20**2) - 80)


def test_what_the_motor_has_to_hold():
    arm = block("arm", [200, 10, 10], (100, 0, 0))
    joint = {"pieces": ["arm"], "axis": [0, 1, 0], "at": [0, 0, 5], "by": -180}
    for gives, status in ((0.05, "FAIL"), (0.11, "WARN"), (0.2, "PASS")):
        _, w, by = built([arm], {"label": "Lift", "joints": [joint | {"gives": gives}]})
        assert by["push_0_0"].status == status, gives
        assert w.moves[0].needs[0][1] == pytest.approx(0.1 * 9.81 * 0.1, rel=0.01)  # 100 g, 100 mm out
    _, w, _ = built([arm], {"label": "Lift", "joints": [joint | {"gives": 1, "load": 0.3}]})
    assert w.moves[0].needs[0][1] == pytest.approx(0.3981, rel=0.01)
    _, w, _ = built([arm], {"label": "Turn", "joints": [{"pieces": ["arm"], "by": 90, "gives": 1}]})
    assert w.moves[0].needs[0][1] == pytest.approx(0, abs=1e-6)  # a turntable carries nothing
    _, w, _ = built([arm], {"label": "Up", "joints": [{"pieces": ["arm"], "how": "slide", "by": 50, "gives": 1}]})
    assert w.moves[0].needs[0][1] == pytest.approx(0.981)


def test_a_shaft_in_a_hole_of_its_size_turns():
    ring = {"id": "ring", "label": "Ring", "shapes": [{"kind": "cylinder", "d": 40, "h": 30}, {"do": "cut", "kind": "cylinder", "d": 20, "h": 32, "at": [0, 0, -1]}]}
    shaft = {"id": "shaft", "label": "Shaft", "make": "buy", "grams": 50, "usd": 1, "shapes": [{"kind": "cylinder", "d": 20, "h": 60}], "at": [[0, 0, -10, 0, 0, 0]]}
    assert built([ring, shaft], {"label": "Spin", "loop": True, "joints": [{"pieces": ["shaft"], "by": 360}]})[2]["move_0"].status == "PASS"


@pytest.mark.parametrize("own", [{}, {"z": 17, "z2": 31}, {"z": 40, "z2": 8}, {"z2": 0}])
def test_gears_roll_on_each_other(own):
    b = solve(RequirementsSpec(vehicle_type="object", object=Wish(ready="gear", own=own)))
    assert next(c for c in b.checks if c.id == "move_0").status == "PASS"


def test_gears_with_the_wrong_ratio_dont():
    from bonkbuild.things.ready import all_ready

    raw = all_ready()["gear"].thing.model_dump(exclude_defaults=True)
    raw["moves"][0]["joints"][1]["by"] = -500
    b = solve(RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(raw))))
    assert next(c for c in b.checks if c.id == "move_0").status == "FAIL"


def test_one_copy_of_several():
    legs = block("leg", [10, 10, 40]) | {"at": [[-30, 0, 0, 0, 0, 0], [30, 0, 0, 0, 0, 0]]}
    _, w, _ = built([legs], {"label": "Step", "joints": [{"pieces": ["leg.2"], "axis": [0, 1, 0], "at": [30, 0, 40], "by": 20}]})
    assert set(w.moves[0].shown[0][1]) == {("leg", 1)}


def test_what_is_wrong_with_a_move_is_said():
    with pytest.raises(ValueError, match="don't exist: door"):
        built([BASE], {"label": "Open", "joints": [{"pieces": ["door"], "by": 90}]})
    for joint, says in (({"axis": [0, 0, 0]}, "can't be 0, 0, 0"), ({"pieces": ["lid.3"]}, "there is no `lid.3`"), ({"by": "asin(2 * way)"}, "there is no asin of")):
        with pytest.raises(ValueError, match=says):
            built([BASE, LID], {"label": "Open", "joints": [{"pieces": ["lid"], "by": 90} | joint]})


def test_the_page_gets_where_everything_is():
    b, w, _ = built([BASE, LID], OPEN)
    s = scene(b)
    q = s["moves"][0]
    assert list(q["items"]) == [1] and len(q["items"][1]) == len(q["far"]) == 25
    first, last = q["items"][1][0], q["items"][1][-1]
    assert first == pytest.approx([*s["items"][1]["pos"], 0, 0, 0, 1])
    assert last[3:] == pytest.approx([0, sin(radians(-55)), 0, cos(radians(55))], abs=1e-4)
    assert "moves" not in scene(built([BASE])[0])


def test_every_turn_can_be_written_as_three():
    from bonkbuild.looks.kit import rpy

    for a in ((10, 20, 30), (-170, 80, 100), (0, 90, 45), (30, -90, 0), (180, 0, 90)):
        m = rpy(*a)
        assert [v for r in rpy(*moves.angles(m)) for v in r] == pytest.approx([v for r in m for v in r], abs=1e-6)
