"""Things that are printed, sawn or drawn new: the arithmetic, the shapes, the checks, the reader and the files."""

from math import pi

import pytest
from pydantic import ValidationError

from bonkbuild.api import handle
from bonkbuild.intake import parse_goal
from bonkbuild.schemas import RequirementsSpec
from bonkbuild.solver import apply, solve
from bonkbuild.things import build, kernel, paper, ready, sums
from bonkbuild.things.draw import Draw
from bonkbuild.things.judge import sheets, work
from bonkbuild.things.model import Thing, Wish

ALL = sorted(ready.all_ready())


def spec(**kw):
    limits = kw.pop("limits", {})
    return RequirementsSpec(vehicle_type="object", constraints=limits, object=Wish(**kw))


def drawn(*pieces, **kw):
    return Wish(drawn=Thing.model_validate({"name": "Test", "stands": False, "pieces": list(pieces)} | kw))


def status(w, id):
    return next(c for c in work(w).checks if c.id == id)


def box(x, y, z, **kw):
    return {"kind": "box", "size": [x, y, z]} | kw


# ------------------------------------------------------------------------------------ sums


def test_sums():
    assert sums.value("w / 2 - 3", {"w": 20}) == 7
    assert sums.value("max(2, ceil(w / 7))", {"w": 20}) == 3
    assert sums.value("sin(30)", {}) == pytest.approx(0.5)
    assert sums.value("3 * 2 ^ w + 1", {"w": 3}) == sums.value("3 * 2 ** w + 1", {"w": 3}) == 25
    assert sums.value("10 * log10(100)", {}) == 20
    with pytest.raises(ValueError, match="can't be worked out"):
        sums.value("9 ^ 9 ^ 9", {})


@pytest.mark.parametrize("bad", ["__import__('os')", "w.real", "(1).__class__", "[1][0]", "[w for w in (1,)]", "lambda: 1", "9**9**9**9", "1/0", "x", "'a'*9", "w" * 500, "open('a')"])
def test_a_sum_is_only_arithmetic(bad):
    with pytest.raises(ValueError):
        sums.value(bad, {"w": 1})


# ---------------------------------------------------------------------------------- shapes


def one(*shapes, sizes=()):
    d = Draw(Thing.model_validate({"name": "Test", "sizes": list(sizes), "pieces": [{"id": "a", "label": "A", "shapes": list(shapes)}]}))
    return d.all()[0]


def test_volumes_match_the_formulas():
    assert kernel.volume(one(box(10, 20, 30)).mesh)[0] == pytest.approx(6000)
    assert kernel.volume(one({"kind": "cylinder", "d": 40, "h": 10}).mesh)[0] == pytest.approx(pi * 400 * 10, rel=0.01)
    assert kernel.volume(one({"kind": "cylinder", "d": 40, "d2": 20, "h": 30}).mesh)[0] == pytest.approx(pi * 30 / 3 * (400 + 200 + 100), rel=0.01)
    assert kernel.volume(one({"kind": "ball", "d": 40}).mesh)[0] == pytest.approx(pi * 40**3 / 6, rel=0.03)
    assert kernel.volume(one(box(20, 20, 10), {"do": "cut", "kind": "cylinder", "d": 10, "h": 12, "at": [0, 0, -1]}).mesh)[0] == pytest.approx(4000 - pi * 250, rel=0.01)


def test_two_gears_of_one_module_mesh():
    g = Draw(ready.get("gear").thing)
    made = {m.piece.id: m for m in g.all()}
    z, m = g.known["z"], g.known["m"]
    assert max(v[0] for v in made["gear"].mesh[0]) == pytest.approx(m * (z + 2) / 2, rel=0.01)  # tip circle
    assert not [c for c in work(Wish(ready="gear")).checks if c.id == "clash" and c.status != "PASS"]


@pytest.mark.parametrize("id", ALL)
def test_every_ready_thing_passes_and_has_files(id):
    b = solve(spec(ready=id))[0]
    assert b.status == "FEASIBLE", [c.detail for c in b.checks if c.status == "FAIL"]
    f = paper.files(b)
    for m in work(b.spec.object).made:
        assert m.piece.make == "buy" or f[{"print": f"{m.piece.id}.stl", "cut": f"{m.piece.id}.dxf", "saw": "sawing.csv", "board": f"{m.piece.id}.kicad_pcb"}[m.piece.make]]
    model = handle({"op": "model", "spec": b.spec.model_dump(mode="json"), "key": b.key})
    assert len(model["model"]["items"]) == sum(p.n for p in b.thing.pieces) and model["steps"]


@pytest.mark.parametrize("id", ALL)
def test_ready_things_work_at_their_smallest_and_largest(id):
    """Not that they hold or fit, only that every size gives a drawing or a reason."""
    t = ready.get(id).thing
    for s in t.sizes:
        for v in (s.min, s.max):
            if v is not None and not s.result:
                b = solve(spec(ready=id, own={s.id: v}))[0]
                assert b.checks or "can't be drawn" in b.summary


def test_only_the_first_word_of_a_label_gets_small():
    from bonkbuild.things.build import _low

    assert [_low(x) for x in ("5 V buck regulator", "Fuse 40 A", "GPS and compass", "Marine ESC 60 A (V3)", "Main plate")] == [
        "5 V buck regulator", "fuse 40 A", "GPS and compass", "marine ESC 60 A (V3)", "main plate"]


def test_every_size_of_a_ready_thing_changes_something():
    """A number on the page that does nothing is a lie."""
    for id in ALL:
        t = ready.get(id).thing
        base = work(Wish(ready=id))
        for s in t.sizes:
            if s.result:
                continue
            now = base.numbers[s.id]
            v = now + 1 if s.whole else now * 1.15 or (s.max or 1) / 2  # 15 % more of nothing is nothing
            v = v if s.max is None or v <= s.max else now - 1 if s.whole else now * 0.85
            v = next((x for x in s.only or () if x != now), v)  # what the page offers instead
            then = work(Wish(ready=id, own={s.id: v}))
            same = then.totals == base.totals and [c.detail for c in then.checks] == [c.detail for c in base.checks] and len(then.placed) == len(base.placed)
            assert not same or then.views != base.views, f"{id}: {s.id}"


# ---------------------------------------------------------------------------------- checks


def test_a_beam_bends_like_the_formula():
    """A shelf 1000 mm long, 200 × 18 mm plywood, 20 kg spread out: 5 q L^4 / 384 E I, and q L² / 8 over its section."""
    w = drawn({"id": "a", "label": "A", "make": "cut", "material": "plywood", "shapes": [box(1000, 200, 18)]},
        loads=[{"kg": 20, "how": "span", "piece": "a", "spread": True, "held": [-500, 0, 9], "pulls": [500, 0, 9]}])
    q, inertia = 20 * 9.81 / 1000, 200 * 18**3 / 12
    b = work(w).beams[0]
    assert b.bend == pytest.approx(5 * q * 1000**4 / (384 * 6000 * inertia), rel=0.03)
    assert b.mpa == pytest.approx(q * 1000**2 / 8 * 9 / inertia, rel=0.02)


def test_an_arm_bends_like_the_formula():
    """100 mm out from the wall, 20 mm wide and 10 mm high, 3 kg at the end: F L³ / 3 E I."""
    w = drawn({"id": "a", "label": "A", "shapes": [box(100, 20, 10, at=[50, 0, 0])]}, loads=[{"kg": 3, "held": [0, 0, 5], "pulls": [100, 0, 5]}])
    b, inertia, force = work(w).beams[0], 20 * 10**3 / 12, 3 * 9.81
    assert b.bend == pytest.approx(force * 100**3 / (3 * 1400 * inertia), rel=0.03)
    assert b.mpa == pytest.approx(force * 100 * 5 / inertia, rel=0.03)


def test_standing_up_makes_a_print_weaker():
    flat = drawn({"id": "a", "label": "A", "shapes": [box(80, 20, 10, at=[40, 0, 0])]}, loads=[{"kg": 1, "held": [0, 0, 5], "pulls": [80, 0, 5]}])
    tall = drawn({"id": "a", "label": "A", "shapes": [box(10, 20, 80)], "at": [[0, 0, 5, 0, 90, 0]]}, loads=[{"kg": 1, "held": [0, 0, 5], "pulls": [80, 0, 5]}])
    a, b = work(flat).beams[0], work(tall).beams[0]
    assert a.mpa == pytest.approx(b.mpa, rel=0.02) and b.stress > a.stress * 1.5 and "layers" in b.where


def test_plastic_is_warned_about_a_load_that_stays():
    """Between two thirds of the limit and the limit printed plastic gets a warning. Wood doesn't."""
    load = [{"kg": 0.8 * 15 * (20 * 10**2 / 6) / (98 * 9.81), "held": [0, 0, 5], "pulls": [100, 0, 5]}]  # 80 % of what we load PLA with
    printed, sawn = ({c.id: c for c in work(drawn({"id": "a", "label": "A", "shapes": [box(100, 20, 10, at=[50, 0, 0])], **kw}, loads=load)).checks}["hold_0"]
                     for kw in ({}, {"make": "cut", "material": "plywood"}))  # fmt: skip
    assert printed.status == "WARN" and "above 40 °C" in printed.detail
    assert "°C" not in sawn.detail


def test_what_is_wrong_is_found():
    a = {"id": "a", "label": "A", "shapes": [box(20, 20, 20)]}
    assert status(drawn(a, {"id": "b", "label": "B", "shapes": [box(20, 20, 20)], "at": [[10, 0, 0, 0, 0, 0]]}), "clash").status == "FAIL"
    assert status(drawn(a, {"id": "b", "label": "B", "shapes": [box(20, 20, 20)], "at": [[60, 0, 0, 0, 0, 0]]}), "loose").status == "WARN"
    assert status(drawn({"id": "a", "label": "A", "shapes": [box(20, 20, 20), box(5, 5, 5, at=[40, 0, 0])]}), "whole_a").status == "FAIL"
    assert status(drawn({"id": "a", "label": "A", "shapes": [box(300, 20, 20)]}), "bed").status == "FAIL"
    assert status(drawn({"id": "a", "label": "A", "shapes": [box(20, 20, 0.4)]}), "thin").status == "WARN"
    assert status(drawn({"id": "a", "label": "A", "shapes": [box(20, 20, 20), box(80, 80, 5, at=[0, 0, 20])]}), "over").status == "WARN"
    assert status(drawn({"id": "a", "label": "A", "shapes": [box(10, 10, 20), box(60, 10, 5, at=[25, 0, 20])]}, stands=True), "stands").status == "FAIL"
    assert status(drawn(a, {"id": "b", "label": "B", "make": "buy", "inside": "a", "shapes": [box(5, 5, 25)]}), "inside_b").status == "FAIL"
    assert status(drawn({"id": "a", "label": "A", "make": "cut", "material": "plywood", "shapes": [box(3000, 20, 20)]}), "sheet").status == "FAIL"


def test_goals_are_sums():
    g = {"label": "Runs", "value": "wh / watt", "at_least": 8, "unit": "h"}
    sizes = [{"id": "wh", "label": "Battery", "value": 20, "unit": "Wh"}, {"id": "watt", "label": "Uses", "value": 5, "unit": "W"}]
    w = drawn({"id": "a", "label": "A", "shapes": [box(20, 20, 20)]}, sizes=sizes, goals=[g])
    c = status(w, "goal_0")
    assert (c.status, c.value, c.limit) == ("FAIL", 4, 8)
    b = solve(RequirementsSpec(vehicle_type="object", object=w))[0]
    assert {"Battery", "Uses"} <= {r.text.split(":")[0] for r in b.relaxations}


@pytest.mark.parametrize("kw", [
    {"ready": "stool", "own": {"kg": 250, "t": 18}}, {"ready": "box", "own": {"l": 400}}, {"ready": "table", "own": {"l": 2400, "kg": 150, "rail": 90}},
    {"ready": "bracket", "limits": {"max_mass_g": 50}}, {"ready": "box", "limits": {"max_budget_usd": 0.5}},
])
def test_every_suggestion_works(kw):
    s = spec(**kw)
    b = solve(s)[0]
    assert b.status == "INFEASIBLE" and b.relaxations
    for r in b.relaxations:
        assert solve(apply(s, r.changes))[0].status == "FEASIBLE", r.text


@pytest.mark.parametrize("ready_, own", [("gear", {"hole": 100}), ("table", {"l": 300, "leg": 120}), ("vase", {"h": 40, "foot": 20, "t": 8}), ("spacer", {"out": 4})])
def test_what_cant_be_drawn_says_which_size_to_change(ready_, own):
    s = spec(ready=ready_, own=own)
    b = solve(s)[0]
    assert "can't be drawn" in b.summary and b.relaxations
    for r in b.relaxations:
        assert solve(apply(s, r.changes))[0].status == "FEASIBLE", r.text
        assert "instead of" in r.text


def test_the_strip_of_a_wall_shelf_ends_above_the_next_shelf():
    for own in ({"n": 8}, {"n": 6, "h": 260}, {"n": 1, "h": 60}):
        w = work(Wish(ready="wall_shelf", own=own))
        assert not [c.detail for c in w.checks if c.id == "clash" and c.status == "FAIL"], own


def test_boards_dont_overlap_on_the_sheet():
    for _, _, cuts in sheets([("a", "plywood", (600, 300, 18), 9), ("b", "plywood", (300, 700, 18), 5), ("c", "plywood", (90, 90, 18), 20)]):
        for i, (_, x, y, w, h, _) in enumerate(cuts):
            assert x + w <= 2440 and y + h <= 1220
            assert not [1 for _, p, q, u, v, _ in cuts[i + 1 :] if x < p + u and p < x + w and y < q + v and q < y + h]


def test_a_drawing_has_limits():
    with pytest.raises(ValidationError):
        Thing.model_validate({"name": "T", "pieces": []})
    with pytest.raises(ValidationError):
        Thing.model_validate({"name": "T", "pieces": [{"id": "a", "label": "A", "shapes": [box(1, 1, 1)]}], "evil": 1})
    t = Thing.model_validate({"name": "<script>alert(1)</script>", "pieces": [{"id": "a", "label": "A`<b>", "shapes": [box(9, 9, 9)]}]})
    assert "<" not in t.name + t.pieces[0].label
    many = drawn({"id": "a", "label": "A", "shapes": [box(1, 1, 1, n=100000, step=[2, 0, 0])]})
    b = solve(RequirementsSpec(vehicle_type="object", object=many))[0]
    assert b.status == "INFEASIBLE" and "can't be drawn" in b.summary


# ---------------------------------------------------------------------------------- reading


@pytest.mark.parametrize(("goal", "id", "own"), [
    ("A phone stand at 70 degrees, 80 mm wide, for a phone that is 14 mm thick", "phone_stand", {"thick": 14, "w": 80, "tilt": 70}),
    ("A wall hook that holds 5 kg and reaches out 60 mm", "hook", {"kg": 5, "reach": 60}),
    ("A box 10 x 6 x 4 cm with a lid, three compartments, walls 3 mm thick", "box", {"l": 100, "w": 60, "h": 40, "t": 3, "parts": 3}),
    ("two brackets that hold 15 lb", "bracket", {"kg": 6.804, "n": 2}),
    ("A gear with 24 teeth, module 1.5, 5 mm bore, 10 mm thick", "gear", {"z": 24, "m": 1.5, "h": 10, "hole": 5}),
    ("A replacement knob for my oven, 6 mm D shaft", "knob", {"shaft": 6}),
    ("A desk 1400 x 700 mm, 720 high", "table", {"l": 1400, "w": 700, "h": 720}),
    ("A bookshelf 80 cm wide, 2 m high with 5 shelves from 21 mm plywood", "bookshelf", {"w": 800, "h": 2000, "n": 5, "t": 21}),
    ("A 3/4 inch spacer", "spacer", {"out": 19.05}),
])  # fmt: skip
def test_sizes_are_read(goal, id, own):
    s = parse_goal(goal)
    assert s.object and s.object.ready == id and not s.unread
    assert s.object.own == pytest.approx(own)


@pytest.mark.parametrize("goal", ["A plant pot that waters itself", "A box with a lid that locks with a keypad", "A lamp for my desk", "A thermometer for my raised garden bed",
    "A shelf that lights up when I come near", "An alarm for my garden table"])
def test_what_senses_or_moves_is_no_thing(goal):
    s = parse_goal(goal)
    assert s.vehicle_type == "system" and s.functions


def test_reads_how_many_what_for_and_the_printer():
    assert parse_goal("4 coat hooks for my hallway").fleet_size == 4
    assert parse_goal("A 20 mm spacer").fleet_size == 1
    assert parse_goal("A plant pot for my balcony").object.plastic == "petg"
    assert parse_goal("A box 100 x 60 x 40 mm, my printer bed is 180 x 180 x 200").object.printer_mm == (180, 180, 200)
    assert parse_goal("A vase under $3").constraints.max_budget_usd == 3
    assert "ladder" in parse_goal("A bookshelf with a cat ladder").unread


def test_a_size_out_of_range_is_said():
    b = build.solve(parse_goal("A wall hook that holds 60 kg"))
    assert b.status == "INFEASIBLE" and "You asked for 60 kg. This design goes up to 25 kg" in b.checks[0].detail
    assert b.relaxations[0].text == "Holds: 25 instead of 60 kg"
    assert build.solve(RequirementsSpec.model_validate(b.spec.model_dump() | b.relaxations[0].changes)).status == "FEASIBLE"


# ------------------------------------------------------------------------------------ files


def test_what_fails_its_checks_gives_no_files_to_make_it_from():
    f = paper.files(solve(parse_goal("A wall hook that holds 60 kg"))[0])
    assert {"report.md", "drawing.svg", "thing.json"} <= set(f) and not any(n.endswith((".stl", ".dxf", ".kicad_pcb")) for n in f)


def test_the_board_file_and_the_dxf_are_closed():
    w = drawn({"id": "a", "label": "Main board", "make": "board", "shapes": [box(60, 40, 1.6, round=3), {"do": "cut", "kind": "cylinder", "d": 3, "h": 4, "at": [25, 15, -1]}]})
    b = solve(RequirementsSpec(vehicle_type="object", object=w))[0]
    f = paper.files(b)
    k = f["a.kicad_pcb"]
    assert k.count("(") == k.count(")") and k.count('"Edge.Cuts"') == 3  # the layer, the outline and the hole
    ezdxf = pytest.importorskip("ezdxf")
    import io

    d = ezdxf.read(io.StringIO(paper.dxf(work(w).flats["a"])))
    assert not d.audit().errors and all(e.is_closed for e in d.modelspace()) and len(d.modelspace()) == 2


def test_the_report_says_everything_open():
    w = drawn({"id": "a", "label": "A", "shapes": [box(20, 20, 20)]}, new=True, open=[{"what": "Does it float?", "test": "Put it in water."}], plan=[{"title": "First", "text": "Print it."}])
    b = solve(RequirementsSpec(vehicle_type="object", object=w))[0]
    assert "nobody has built it" in paper.verdict(b)
    assert "Does it float?" in paper.report(b) and "Put it in water." in paper.report(b)
    assert build.key(w) == ["thing", "drawn"]


def test_a_loft_follows_its_stations():
    station = lambda w, z: {"kind": "box", "size": [w, 10, 0.5], "at": [0, 0, z]}  # noqa: E731
    w = work(Wish.model_validate({"drawn": {"name": "Waist", "pieces": [{"id": "a", "label": "A", "shapes": [{"kind": "loft", "of": [station(40, 0), station(10, 30), station(40, 60)]}]}]}}))
    v = kernel.volume(w.made[0].mesh)[0]
    assert v == pytest.approx(25 * 10 * 60, rel=0.03)  # a hull around all three would be a box of 40 × 10 × 60
    with pytest.raises(ValueError, match="at least two"):
        work(Wish.model_validate({"drawn": {"name": "One", "pieces": [{"id": "a", "label": "A", "shapes": [{"kind": "loft", "of": [station(40, 0)]}]}]}}))


def test_what_is_kept_apart_doesnt_count_as_weight_or_size():
    case = {"id": "case", "label": "Case", "shapes": [{"kind": "box", "size": [50, 50, 20]}]}
    remote = {"id": "remote", "label": "Remote", "make": "buy", "grams": 500, "usd": 30, "apart": True, "shapes": [{"kind": "box", "size": [150, 80, 30]}]}
    alone, both = (work(Wish.model_validate({"drawn": {"name": "Car", "pieces": p}})) for p in ([case], [remote, case]))
    assert [both.totals[k] for k in ("grams", "long", "wide", "high")] == pytest.approx([alone.totals[k] for k in ("grams", "long", "wide", "high")])
    assert both.totals["usd"] == pytest.approx(alone.totals["usd"] + 30)
    by = {c.id: c for c in both.checks}
    assert by["clash"].status == "PASS" and "loose" not in by  # drawn in the same place, and code put it aside
    assert max(p[1] for id, _, (v, _) in both.placed if id == "remote" for p in v) < min(p[1] for id, _, (v, _) in both.placed if id == "case" for p in v)
    with pytest.raises(ValueError, match="nothing is left of the thing itself"):
        work(Wish.model_validate({"drawn": {"name": "Car", "pieces": [remote]}}))


def test_soil_pushes_a_bed_apart_and_the_strips_hold_it():
    def bed(**own):
        b = build.judge(RequirementsSpec(vehicle_type="object", object=Wish(ready="garden_bed", own=own)))
        return b, {c.id: c for c in b.checks}

    b, c = bed()
    assert b.status == "FEASIBLE" and c["hold_0"].limit == pytest.approx((290 - 72.5) * 145 * 900 / 1e6, rel=0.01)  # pressed like by water
    flat = c["hold_0"].value
    assert bed(t=18)[1]["hold_0"].value == pytest.approx(flat * (18 / 28) ** 2, rel=0.03)  # bent across its thickness, not its height
    weak, c = bed(w=1500, h=800, t=18)
    assert weak.status == "INFEASIBLE" and c["hold_1"].status == "FAIL"
    assert "tie" in {p.id for p in b.thing.pieces} and not any(p.id == "tie" and p.n for p in bed(l=800)[0].thing.pieces)


# ------------------------------------------------------------------------------------ people on it


def _post(top, foot, **load):
    """A board on a post on a foot, 450 high, like a piano stool."""
    board = lambda id, s, z: {"id": id, "label": id, "make": "cut", "material": "plywood", "shapes": [box(s, s, 18)], "at": [[0, 0, z, 0, 0, 0]]}  # noqa: E731
    post = {"id": "post", "label": "Post", "make": "cut", "material": "pine", "shapes": [box(60, 60, 414)], "at": [[0, 0, 18, 0, 0, 0]]}
    sits = {"kg": 100, "how": "span", "piece": "seat", "held": [-30, 0, 441], "pulls": [30, 0, 441]} | load
    return drawn(board("foot", foot, 0), post, board("seat", top, 432), stands=True, loads=[sits])


def test_someone_at_the_edge_of_a_narrow_foot_tips_it():
    """EN 1022: 60 mm in from the edge and 20 N outward. The seat reaches 200 mm, the foot 100, so they sit 40 mm outside it."""
    c = status(_post(400, 200, edge=100), "edge")
    assert c.status == "FAIL" and "40 mm outside its feet" in c.detail
    kg = work(_post(400, 200, edge=100)).totals["grams"] / 1000
    assert c.value == pytest.approx(max(0, (kg * 100 - 20 / 9.81 * 450) / 40), abs=0.1)
    wide = status(_post(400, 300, edge=100), "edge")
    assert wide.status == "PASS" and wide.value is None  # they sit 10 mm inside its foot
    assert all(c.id != "edge" for c in work(_post(400, 200)).checks)  # nobody said that someone sits on it


def test_a_push_outward_counts_when_they_sit_right_above_the_edge_of_the_foot():
    c = status(_post(400, 282, edge=1), "edge")  # 1 mm inside, and 1 kg holds nothing down
    kg = work(_post(400, 282, edge=1)).totals["grams"] / 1000
    assert (c.status == "PASS") == (kg * 141 + 1 >= 20 / 9.81 * 450)


def test_tall_furniture_says_what_pushes_it_over():
    c = status(Wish(ready="bookshelf"), "pushed")
    assert c.status == "WARN" and "wall" in c.detail and c.limit == 44.5
    assert status(Wish(ready="workbench"), "pushed").status == "PASS"
    round_ = Wish(ready="round_table", own={"d": 900})
    assert status(round_, "edge").limit == 22.9 and status(round_, "edge").status == "PASS"  # what EN 12521 asks of a top that long
    assert all(c.id != "pushed" for c in work(Wish(ready="stool")).checks)  # too low to fall on anyone
