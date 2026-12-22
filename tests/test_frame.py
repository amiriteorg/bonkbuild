"""The printed frame: does the drawing match the numbers it was chosen by, and can the strength model be trusted?"""

from math import pi, sqrt

import pytest

from bonkbuild import frame as fr
from bonkbuild.intake import parse_goal
from bonkbuild.solver import apply, rebuild, solve

SIZES = [(p, m, w) for p, m in ((40, "3xM1.4@6.6"), (45, "3xM1.4@6.6"), (55.9, "4xM2@9")) for w in fr.WIDER]
SPEC = "Indoor swarm drone under 120 mm, more than 7 min of flight, under $160 each, optical flow and ToF, ESP-NOW, 6 drones"


def test_ids_come_back_as_the_same_part():
    for x in SIZES:
        assert fr.by_id(fr.part(*x).id) == fr.part(*x)
    for bad in ("printed", "printed_450_3xm14_66_x", "printed_0450_3xm14_66_6", "betafpv_meteor75_pro_frame"):
        assert fr.by_id(bad) is None


def test_it_is_offered_only_when_asked_for_or_needed(db):
    asked = parse_goal(SPEC)
    no = solve(asked, db)[0]
    assert no.status == "INFEASIBLE"
    assert any(r.changes == {"can_print": True} for r in no.relaxations), [r.text for r in no.relaxations]
    yes = solve(apply(asked, {"can_print": True}), db)[0]
    assert yes.status == "FEASIBLE" and yes.key[0].startswith("printed_")
    p = yes.physics
    assert p["cost_usd"] <= 160 and p["footprint_mm"] <= 120 and p["time_min"] >= 7
    assert rebuild(yes.spec, yes.key, db).physics == p
    assert parse_goal(SPEC + ". I have a 3D printer").constraints.can_print
    assert yes.key[0] not in [b.key[0] for b in solve(yes.spec, db, exclude=[yes.key[0]])]


class TestSolid:
    @pytest.fixture(autouse=True)
    def _needs(self):
        pytest.importorskip("build123d")

    @pytest.mark.parametrize(("prop", "mount", "wider"), SIZES)
    def test_weighs_what_the_parts_list_says(self, prop, mount, wider):
        from bonkbuild.design import direction, guard

        p = guard.draw(fr.Frame(prop, mount, wider), [], direction.Direction())
        assert all(ok for _, ok, _ in p.checks), p.checks
        box = p.solid.bounding_box()
        assert max(box.size.X, box.size.Y) == pytest.approx(fr.Frame(prop, mount, wider).across, abs=0.2)

    def test_the_whole_design(self, db, tmp_path, monkeypatch):
        """Six drones have no grams left for a canopy, but they do for the circuit board."""
        from bonkbuild.design import direction, firmware, guard, kicad, qa, sitl, slicer, stage

        for m in (kicad, slicer, sitl, firmware):
            monkeypatch.setattr(m, "find", lambda: None)
        monkeypatch.setattr(guard, "there", lambda: False)
        before = solve(parse_goal(SPEC + ". I have a 3D printer"), db)[0]
        d = stage.run(before, db, direction.Direction(), tmp_path / "d")
        by = {c.id: c for c in d.record.checks}
        assert d.build.status == "FEASIBLE" and "No canopy" in by["whole"].detail
        assert by["frame_clear"].result == by["frame_solid"].result == "pass"
        assert by["frame_strength"].result == by["frame_slice"].result == "not run"
        assert d.state == "designed"
        frame = before.key[0]
        assert [p.id for p in d.prints] == [frame] and (tmp_path / "d" / "print" / f"{frame}.stl").exists()
        board = next(m for m in d.build.made if m.process == "circuit board")
        assert d.build.physics["auw_g"] == pytest.approx(before.physics["auw_g"] + board.mass_g, abs=0.2), "the frame is weighed once"
        tests = {t.id for t in qa.bench_plan(d.build)}
        assert {"frame_weight", "frame_press", "frame_motors"} <= tests and "canopy" not in tests

    def test_it_is_strong_enough_and_a_flimsy_one_is_not(self, db, monkeypatch):
        pytest.importorskip("gmsh")
        pytest.importorskip("skfem")
        from bonkbuild.design import direction, guard

        b = solve(parse_goal(SPEC + ". I have a 3D printer"), db)[0]
        f = fr.read(b.key[0])
        good = guard.judge(guard.loads(guard.draw(f, b.solids, direction.Direction()), f, b.solids, b.physics["max_thrust_g"], 5), "PETG")
        assert all(ok for *_, ok, _ in good), good
        monkeypatch.setattr(fr, "FLOOR", 0.6)
        monkeypatch.setattr(fr, "RIB_H", 1.2)
        x = guard.loads(guard.draw(f, b.solids, direction.Direction()), f, b.solids, b.physics["max_thrust_g"], 5)
        bad = {id: ok for id, _, ok, _ in guard.judge(x, "PETG")}
        assert not bad["stiff"], x

    def test_a_strength_model_that_gets_a_beam_right(self):
        """A 100 x 10 x 4 mm cantilever against Euler and Bernoulli."""
        pytest.importorskip("gmsh")
        pytest.importorskip("skfem")
        from build123d import Align, Box

        from bonkbuild.design import guard

        e, rho, i, area, long = guard.STIFF["PETG"], guard.DENSITY["PETG"] * 1e-6, 10 * 4**3 / 12, 40, 100
        x = guard.Model(Box(long, 10, 4, align=(Align.MIN, Align.CENTER, Align.CENTER)), "PETG", 4)
        root, tip = x.faces(lambda q: q[0] < 1e-6), x.faces(lambda q: q[0] > long - 1e-6)
        assert x.lowest_hz(root) == pytest.approx(1.875**2 / 2 / pi * sqrt(e * i / rho / area / long**4), rel=0.03)
        x.hold(root)
        bent, work = x.push(tip, (0, 0, 1), 1.0)
        assert work == pytest.approx(long**3 / 3 / e / i, rel=0.03)
        assert 0.7 * long * 2 / i < x.worst(bent) < 1.15 * long * 2 / i


def test_a_wider_pack_only_goes_where_its_strap_fits(db):
    """The 18 mm pack needs hoops far enough apart, and doesn't fit the 16.1 mm slot of a bought whoop frame."""
    assert fr.Frame(45, "3xM1.4@6.6", 6).pack == 18 and fr.Frame(45, "3xM1.4@6.6", 0).pack == 15.5
    pack = db["gnb_2s_850"].dimensions_mm.w
    assert pack > db["betafpv_meteor75_pro_ii_frame"].s.battery_slot_mm
