"""The STEP file: is it the same thing as the one that was checked, and is round really round?"""

import pytest

pytest.importorskip("build123d")
from build123d import GeomType, import_step

from bonkbuild.api import handle
from bonkbuild.things import kernel, ready, solids
from bonkbuild.things.draw import Draw
from bonkbuild.things.judge import work
from bonkbuild.things.model import Thing, Wish


def opened(wish, tmp_path):
    text, flat, out = solids.step(wish)
    (tmp_path / "a.step").write_text(text, encoding="utf-8")
    return import_step(tmp_path / "a.step"), flat, out


@pytest.mark.parametrize("id", sorted(ready.all_ready()))
def test_every_ready_thing_is_the_same_in_cad(id, tmp_path):
    a, _, out = opened(Wish(ready=id), tmp_path)
    w = work(Wish(ready=id))
    assert out == []
    assert len(a.solids()) == sum(len(m.placed) for m in w.made)
    assert list(a.bounding_box().size) == pytest.approx([w.totals[k] for k in ("long", "wide", "high")], abs=0.4)


def drawn(*shapes, **kw):
    return Wish(drawn=Thing.model_validate({"name": "Test", "stands": False, "pieces": [{"id": "a", "label": "Part", "shapes": list(shapes)} | kw]}))


def test_holes_are_cylinders_and_corners_are_arcs(tmp_path):
    a, flat, _ = opened(drawn({"kind": "box", "size": [60, 40, 10], "round": 5}, {"do": "cut", "kind": "cylinder", "d": 12, "h": 12, "at": [0, 0, -1]}), tmp_path)
    round_ = sorted(round(f.radius, 3) for f in a.faces() if f.geom_type == GeomType.CYLINDER)
    assert round_ == [5, 5, 5, 5, 6] and flat == []
    assert len(a.faces()) == 11
    assert sum(s.volume for s in a.solids()) == pytest.approx((60 * 40 - (4 - 3.14159265) * 25 - 3.14159265 * 36) * 10)


@pytest.mark.parametrize("shape", [
    {"kind": "cylinder", "d": 30, "h": 20}, {"kind": "cylinder", "d": 30, "d2": 10, "h": 20}, {"kind": "cylinder", "d": 10, "d2": 30, "h": 20}, {"kind": "cylinder", "d": 30, "d2": 0, "h": 20},
    {"kind": "ball", "d": 30}, {"kind": "outline", "h": 5, "round": 3, "points": [[0, 0], [40, 0], [40, 15], [15, 15], [15, 40], [0, 40]]},
    {"kind": "outline", "h": 5, "points": [[0, 40], [40, 0], [0, 0]]}, {"kind": "outline", "h": 30, "twist": 40, "points": [[-9, -9], [9, -9], [9, 9], [-9, 9]]},
    {"kind": "outline", "h": 30, "top": 0.5, "points": [[-9, -9], [9, -9], [9, 9], [-9, 9]]}, {"kind": "spin", "points": [[0, 0], [20, 0], [20, 5], [5, 30], [0, 30]]},
    {"kind": "gear", "teeth": 20, "module": 1.5, "h": 6}, {"kind": "hull", "of": [{"kind": "ball", "d": 10}, {"kind": "ball", "d": 20, "at": [30, 0, 0]}]},
    {"kind": "loft", "of": [{"kind": "box", "size": [20, 20, 1]}, {"kind": "cylinder", "d": 10, "h": 1, "at": [0, 0, 20]}]},
    {"kind": "box", "size": [30, 10, 4], "at": [20, 5, 3], "turn": [20, 30, 40], "mirror": "xy"}, {"kind": "box", "size": [30, 4, 4], "at": [20, 0, 0], "n": 5, "ring": True},
])  # fmt: skip
def test_each_kind_of_shape_against_its_mesh(shape):
    """Where a kind is drawn by both, they have to agree in place and volume, not only after falling back to the mesh."""
    d = Draw(drawn(shape, make="buy", grams=1, usd=1).drawn)
    m = d.all()[0]
    e = solids.Exact(d)
    a = e.piece(m.piece).solid
    want = kernel.volume(m.mesh)[0]
    assert all(s.is_valid for s in a) and sum(map(solids._volume, a)) == pytest.approx(want, rel=0.02)
    assert e.k.bounds(a) == pytest.approx(d.k.bounds(m.solid), abs=0.3)
    assert e.corners == (shape["kind"] in ("hull", "loft") or "twist" in shape or "top" in shape)


def test_a_cone_with_grooves():
    """The CAD kernel gets the volume of this one wrong by 3 %, so it is measured by its surface."""
    d = Draw(ready.thing_of(Wish(ready="knob")))
    m = d.all()[0]
    a = solids.Exact(d).piece(m.piece).solid
    assert sum(map(solids._volume, a)) == pytest.approx(kernel.volume(m.mesh)[0], rel=0.01)


def test_a_piece_that_came_out_wrong_is_taken_from_the_mesh(monkeypatch):
    d = Draw(drawn({"kind": "cylinder", "d": 30, "h": 20}).drawn)
    m = d.all()[0]
    e = solids.Exact(d)
    assert e.checked(m.piece, m)[1]
    monkeypatch.setattr(solids._Kernel, "put", lambda self, a, turn, at: [s.scale(1.1) for s in a])
    body, real = e.checked(m.piece, m)
    assert not real and sum(s.volume for s in body) == pytest.approx(kernel.volume(m.mesh)[0], rel=1e-3)


def test_the_page_asks_for_it():
    r = handle({"op": "solve", "goal": "A wall hook that holds 3 kg"})
    a = handle({"op": "step", "spec": r["spec"], "key": r["builds"][0]["key"]})
    assert a["text"].startswith("ISO-10303-21") and a["flat"] == [] and "Hook" in a["text"]
    r = handle({"op": "solve", "goal": "A wall hook that holds 60 kg"})
    with pytest.raises(ValueError, match="every check passes"):
        handle({"op": "step", "spec": r["spec"], "key": r["builds"][0]["key"]})
