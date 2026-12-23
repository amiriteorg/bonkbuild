"""Tubes, sections and plates of steel and aluminium: what they weigh, carry, and which bar they come out of."""

import csv
import io

import pytest

from bonkbuild import invent
from bonkbuild.library.find import get
from bonkbuild.library.item import Item
from bonkbuild.schemas import RequirementsSpec
from bonkbuild.things import paper
from bonkbuild.things.build import judge, steps
from bonkbuild.things.judge import bars, grams, usd, work
from bonkbuild.things.model import Thing, Wish


def beam(material="steel", side=40, wall=4, long=1000, kg=100, part="square-40-4.0", **more):
    inner = side - 2 * wall
    return Thing.model_validate({
        "name": "Beam", "about": "One tube on two supports.", "stands": False,
        "pieces": [{"id": "tube", "label": "Tube", "make": "saw", "material": material, "part": part, "shapes": [
            {"kind": "box", "size": [long, side, side]}, {"do": "cut", "kind": "box", "size": [long + 2, inner, inner], "at": [0, 0, wall]}]}],
        "loads": [{"kg": kg, "how": "span", "held": [-long / 2, 0, side / 2], "pulls": [long / 2, 0, side / 2]}],
    } | more)  # fmt: skip


def check(w, id):
    return next(c for c in w.checks if c.id == id)


def test_a_tube_carries_what_the_formula_says():
    w = work(Wish(drawn=beam()))
    inertia = (40**4 - 32**4) / 12
    by_hand = 100 * 9.81 * 1000 / 4 / (inertia / 20)  # MPa
    assert w.beams[0].mpa == pytest.approx(by_hand, rel=0.05) and check(w, "hold_0").status == "PASS"
    assert w.beams[0].bend == pytest.approx(100 * 9.81 * 1000**3 / 48 / 210000 / inertia, rel=0.05)
    assert "springs back" not in check(w, "bend_0").detail
    assert grams(w.made[0], w.numbers) == pytest.approx(get("square-40-4.0").grams, rel=0.05)  # sharp corners weigh a little more


def test_aluminium_carries_half_and_bends_three_times_as_much():
    a, s = (work(Wish(drawn=beam(m, part=None))).beams[0] for m in ("aluminium", "steel"))
    assert a.stress == pytest.approx(2 * s.stress) and a.bend == pytest.approx(3 * s.bend) and a.metal and not a.plastic


def test_a_tube_longer_than_a_bar():
    assert check(work(Wish(drawn=beam(long=6500))), "bar").status == "FAIL"


def test_lengths_share_a_bar():
    got = bars([("a", "x", 2500, 2), ("b", "x", 900, 2), ("c", "y", 100, 1)])
    assert got == [("x", [("a", 2500), ("a", 2500), ("b", 900)]), ("x", [("b", 900)]), ("y", [("c", 100)])]


def test_what_the_files_and_steps_say():
    w = work(Wish(ready="steel_table"))
    assert all(c.status != "FAIL" for c in w.checks) and check(w, "hold_0").status == "PASS"
    rows = list(csv.DictReader(io.StringIO(paper.saw_list(w))))
    assert len(rows) == 8 and sum(r["piece"] == "Leg" for r in rows) == 4 and rows[0]["of"] == "steel 50 × 50 mm with 3.0 kg per meter"


def test_a_model_has_to_draw_the_tube_it_names():
    thing, bad = invent.fill(beam())
    assert not bad and thing.pieces[0].part == "square-40-4.0" and "40 × 40 × 4 mm" in thing.pieces[0].note
    assert not invent.wrong(thing, Wish(drawn=thing), first=False)
    solid = beam(wall=0.01).model_copy()
    solid = solid.model_copy(update={"pieces": [solid.pieces[0].model_copy(update={"shapes": solid.pieces[0].shapes[:1]})]})
    assert any("Draw it hollow" in t for t in invent.wrong(solid, Wish(drawn=solid), first=False))
    assert any("40 × 40" in t for t in invent.wrong(beam(side=60), Wish(drawn=beam(side=60)), first=False))
    thing, bad = invent.fill(beam(part="iso4762-m3x10"))
    assert thing.pieces[0].part is None and "isn't a tube" in bad[0]


def test_plates_go_to_a_laser_cutter():
    plate = {"id": "plate", "label": "Plate", "make": "cut", "material": "steel", "shapes": [
        {"kind": "box", "size": [200, 100, 3]}, {"do": "cut", "kind": "cylinder", "d": 6, "h": 5, "at": [0, 0, -1]}]}  # fmt: skip
    b = judge(RequirementsSpec(vehicle_type="object", object=Wish(drawn=beam(pieces=[plate], loads=[]))))
    s = steps(b)
    assert s[0]["title"] == "Have the metal plates cut" and "3 mm steel" in s[0]["text"]
    assert "plate.dxf" in paper.files(b)


def tube(out=16, inside=14, long=600, material="carbon", part=None, **more):
    piece = {"id": "tube", "label": "Tube", "make": "saw", "material": material, "part": part, "shapes": [
        {"kind": "cylinder", "d": out, "h": long}, {"do": "cut", "kind": "cylinder", "d": inside, "h": long + 2, "at": [0, 0, -1]}]}  # fmt: skip
    return beam(pieces=[piece], loads=[], **more)


def test_carbon_tubes_weigh_what_the_shop_says():
    for out, inside, a_meter in ((16, 14, 74.2), (20, 17, 139), (25, 22, 178), (20, 18, 86.5)):  # g, from Easy Composites
        m = work(Wish(drawn=tube(out, inside, 1000))).made[0]
        assert a_meter * 0.98 < grams(m, {}) < a_meter * 1.12  # a little on the heavy side


def test_carbon_comes_in_short_lengths():
    assert check(work(Wish(drawn=tube(long=2100))), "bar").status == "FAIL"
    assert "2 m of carbon" in check(work(Wish(drawn=tube())), "bar").detail
    b = judge(RequirementsSpec(vehicle_type="object", object=Wish(drawn=tube())))
    assert "mask" in steps(b)[0]["text"] and "Metal shops" not in steps(b)[0]["text"]


def test_a_listed_tube_brings_its_price(monkeypatch):
    item = Item(id="t", name="20mm Carbon Fibre Tube, 2 m", kind="profile", size_mm=[2000, 16, 16], grams=148.4, usd=60, url="https://example.com/t")
    monkeypatch.setattr(invent, "get", lambda id: item if id == "t" else None)
    thing, bad = invent.fill(tube(part="t"))
    assert not bad and thing.pieces[0].usd == 30 and thing.pieces[0].note == "20mm Carbon Fibre Tube."
    w = work(Wish(drawn=thing))
    assert usd(w.made[0], {}) == pytest.approx(18) and not invent.wrong(thing, Wish(drawn=thing), first=False)
    solid = invent.fill(tube(inside=0.5, part="t"))[0]
    assert any("Draw it hollow" in t for t in invent.wrong(solid, Wish(drawn=solid), first=False))
    steel = invent.fill(tube(material="steel", part="t"))[0]
    assert any("made of carbon" in t for t in invent.wrong(steel, Wish(drawn=steel), first=False))


def test_pine_comes_as_boards_by_length_and_not_as_sheets():
    b = judge(RequirementsSpec(vehicle_type="object", object=Wish(ready="table")))
    f = paper.files(b)
    assert "pine 60 × 60 mm" in f["sawing.csv"] and "Leg" in f["sawing.csv"]
    assert "Leg" not in f["cutting.svg"] and "Top" in f["cutting.svg"]
    assert "pine 60 × 60 mm" in f["shopping.csv"] and "pine 60 mm, 2440" not in f["shopping.csv"]
    bed = judge(RequirementsSpec(vehicle_type="object", object=Wish(ready="garden_bed", own={"l": 3600})))
    assert bed.status == "FEASIBLE" and "cutting.svg" not in paper.files(bed)  # nothing in it is a sheet
    wide = Thing.model_validate({"name": "Board", "pieces": [{"id": "a", "label": "A", "make": "cut", "material": "pine", "shapes": [{"kind": "box", "size": [900, 400, 18]}]}]})
    assert check(work(Wish(drawn=wide)), "sheet").status == "PASS" and "bar" not in {c.id for c in work(Wish(drawn=wide)).checks}  # glued up, sold as a panel
