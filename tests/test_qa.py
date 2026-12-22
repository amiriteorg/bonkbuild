"""The quality record must be impossible to talk into "approved"."""

import pytest

pytest.importorskip("build123d")
from bonkbuild import cli  # noqa: E402
from bonkbuild.design import board, direction, firmware, kicad, qa, shape, sitl, slicer, stage  # noqa: E402

LOOK = direction.Direction(form="faceted", vents="hex")


@pytest.fixture
def offline(monkeypatch):
    """As on a computer with none of the outside tools."""
    for m in (kicad, slicer, sitl, firmware):
        monkeypatch.setattr(m, "find", lambda: None)


@pytest.fixture
def made(solved, db, tmp_path, offline):
    return stage.run(solved("swarm")[0], db, LOOK, tmp_path / "d"), tmp_path / "d"


def _bench(folder):
    for t in qa.load(folder).bench:
        good = "yes" if not t.unit else str(t.low if t.low is not None else t.high)
        assert qa.measure(folder, t.id, good, "Ada").result == "pass"


def test_missing_tools_are_never_a_pass(made):
    d, folder = made
    assert {c.id for c in d.record.checks if c.result == "not run"} == {"erc", "drc", "parity", "slice", "flight"}
    assert qa.state(d.record, folder) == "designed"
    _bench(folder)
    with pytest.raises(ValueError, match="can't sign"):
        qa.sign(folder, "Ada")


def test_the_whole_way_to_approved_and_back(made):
    folder = made[1]
    for c in ("erc", "drc", "parity", "slice", "flight"):
        qa.waive(folder, c, "Ada", "Checked by hand on another computer.")
    assert qa.state(qa.load(folder), folder) == "machine-checked"
    with pytest.raises(ValueError, match="can't sign"):
        qa.sign(folder, "Ada")
    _bench(folder)
    assert qa.state(qa.load(folder), folder) == "bench-tested"
    with pytest.raises(ValueError, match="who"):
        qa.sign(folder, " ")
    qa.sign(folder, "Ada")
    assert qa.state(qa.load(folder), folder) == "approved"
    assert "Signed by Ada" in (folder / "QA.md").read_text(encoding="utf-8")

    f = folder / "bom.csv"
    was = f.read_text(encoding="utf-8")
    f.write_text(was + "x", encoding="utf-8")
    assert qa.state(qa.load(folder), folder) == "changed"
    f.write_text(was, encoding="utf-8")
    assert qa.state(qa.load(folder), folder) == "approved"
    grams = made[0].build.physics["auw_g"] + 1
    qa.measure(folder, "weight", f"{grams:.0f}", "Ada")  # a new measurement after signing needs a new signature
    assert qa.state(qa.load(folder), folder) == "bench-tested"


def test_a_bad_measurement_fails_the_design(made):
    _, folder = made
    assert qa.measure(folder, "hover_current", "9", "Ada").result == "fail"
    assert qa.state(qa.load(folder), folder) == "failed"
    with pytest.raises(ValueError):
        qa.measure(folder, "nothing", "1", "Ada")


def test_a_failed_check_cannot_be_waived(made):
    d, folder = made
    d.record.checks[0].result = "fail"
    qa.save(d.record, folder)
    with pytest.raises(ValueError, match="fail"):
        qa.waive(folder, d.record.checks[0].id, "Ada", "It looks fine to me, honestly.")


def test_running_again_keeps_other_peoples_work(made, solved, db):
    d, folder = made
    again = stage.run(solved("swarm")[0], db, LOOK, folder)
    assert again.record.files.keys() == d.record.files.keys()
    (folder / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(FileExistsError, match="notes.txt"):
        stage.run(solved("swarm")[0], db, LOOK, folder)
    (folder / "notes.txt").unlink()
    qa.measure(folder, "weight", "126", "Ada")
    with pytest.raises(FileExistsError, match="bench results"):
        stage.run(solved("swarm")[0], db, LOOK, folder)


def test_made_parts_weigh_on_the_machine(made, solved):
    before, after = solved("swarm")[0].physics, made[0].build.physics
    grams = sum(p.mass_g for p in made[0].build.made)
    assert grams > 4
    assert after["auw_g"] == pytest.approx(before["auw_g"] + grams, abs=0.2)
    assert after["time_min"] < before["time_min"]
    assert after["wash_blocked_pct"] > before["wash_blocked_pct"]


def test_a_lost_wire_fails_the_design(solved, db, tmp_path, offline, monkeypatch):
    real = board.route

    def broken(b, step=0.2):
        real(b, step)
        for c in b.comps:
            for p in c.pads:
                if p.net == "SDA" and (c.part or c.ref == "J4"):  # the compass, soldered in or on its pads
                    p.net = ""
        return b

    monkeypatch.setattr(board, "route", broken)
    r = stage.run(solved("swarm")[0], db, LOOK, tmp_path / "x")
    assert r.state == "failed"
    assert any(c.id == "wires" and "SDA" in c.detail for c in r.record.checks)


@pytest.mark.parametrize("name", ["arm", "wing"])
def test_says_so_when_there_is_nothing_to_design(name, solved, db, tmp_path):
    with pytest.raises(ValueError, match="nothing to design"):
        stage.run(solved(name)[0], db, LOOK, tmp_path / "x")


@pytest.fixture(scope="module")
def gear_board(solved, db):
    return board.design(solved("swarm")[0], db)


@pytest.mark.parametrize("form", ["soft", "crisp", "faceted"])
@pytest.mark.parametrize("vents", ["slots", "hex", "round", "none"])
def test_every_look_gives_a_sound_part(form, vents, gear_board, db):
    look = direction.Direction(form=form, vents=vents, mark=[[(-0.5, -0.5), (0.5, -0.5), (0.0, 0.5)]])
    for part in (shape.canopy(gear_board, look, 22.5, db["radiomaster_ep1"]), shape.canopy(gear_board, look, 22.5), shape.bracket(db["slamtec_rplidar_c1"], look)):
        assert all(ok for _, ok, _ in part.checks), part.checks


@pytest.mark.parametrize("form", ["soft", "crisp", "faceted"])
def test_the_receivers_antenna_gets_out(form, gear_board, db):
    """A 1.6 mm antenna comes down the wall and out between the two cable plugs."""
    b3 = pytest.importorskip("build123d")
    c = shape.canopy(gear_board, direction.Direction(form=form), 0, db["radiomaster_ep1"])
    plugs = [(x, w) for n, (x, y, _), (w, _, _) in shape.keepouts(gear_board) if n.startswith("plug") and y > 0]
    left, right = max(x + w / 2 for x, w in plugs if x < 0), min(x - w / 2 for x, w in plugs if x > 0)
    assert right - left > 2
    wall = b3.Pos((left + right) / 2, 22, 1.5) * b3.Rot(90, 0, 0) * b3.Cylinder(0.8, 12)
    assert not (hit := c.solid & wall) or sum(s.volume for s in hit.solids()) == 0


def test_command_line(offline, tmp_path, capsys):
    out = tmp_path / "cli"
    assert cli.main(["design", "indoor swarm research drone", "--look", "soft, white", "-o", str(out)]) == 0
    assert "Designed." in capsys.readouterr().out
    assert cli.main(["qa", "measure", str(out), "short", "20000", "--by", "Ada"]) == 0
    assert cli.main(["qa", "sign", str(out), "--by", "Ada"]) == 2


def test_the_logo_can_be_seen(gear_board):
    """Traced outlines can turn either way round. One way used to bury the logo inside the roof."""
    square = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    for loop in (square, square[::-1]):
        c = shape.canopy(gear_board, direction.Direction(form="faceted", mark=[loop]), 0)
        assert c.inlay.bounding_box().max.Z == pytest.approx(c.solid.bounding_box().max.Z, abs=0.01)


def test_a_hidden_hollow_is_not_a_sound_part():
    from build123d import Box

    assert shape._whole(Box(10, 10, 10))[1]
    assert not shape._whole(Box(10, 10, 10) - Box(2, 2, 2))[1]
