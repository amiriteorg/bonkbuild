"""The wiring boards: does the copper match the build's wiring list, and what does KiCad say about it?"""

import re
from copy import deepcopy
from math import hypot
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from bonkbuild.db import default_db
from bonkbuild.design import board as B
from bonkbuild.design import kicad as K
from bonkbuild.pipeline import run

GOALS = {
    "drone": "Small research drone for an indoor swarm of 5, safe around people, ESP-NOW, ROS 2 friendly",
    "rover": "Rover that maps my office with a lidar, runs 2 hours, under $250, Wi-Fi",
}
CLI = K.find()
kicad = pytest.mark.skipif(not CLI, reason="KiCad is not installed (set BONKBUILD_KICAD)")


@pytest.fixture(scope="module", params=GOALS)
def made(request):
    db = default_db()
    b = run(GOALS[request.param], db).best
    return b, B.route(B.design(b, db)), db


def test_every_wire_in_the_build_is_copper_on_the_board(made):
    b, board, db = made
    assert board.failed == []
    assert B.missing_links(b, board, db) == []


def test_a_wrong_wire_is_noticed(made):
    b, board, db = made
    wrong = deepcopy(board)
    signal = next(p for c in wrong.comps if c.part and c.part.category in ("radio", "mcu") for p in c.pads if p.net.startswith(("RX", "ENC")))
    signal.net = "GND"
    assert B.missing_links(b, wrong, db)


def test_power_tracks_are_wide_enough(made):
    _, board, _ = made
    for net, amps in board.amps.items():
        mine = [t for t in board.tracks if t[0] == net]
        if amps >= 1:
            assert mine and max(t[2] for t in mine) >= B.trace_width(amps), net


def _beside(board, gap):
    """A ground track laid along the longest signal track, with this much between them."""
    _, layer, w, x0, y0, x1, y1 = max(board.tracks, key=lambda t: hypot(t[3] - t[5], t[4] - t[6]))
    n = (w + gap) / hypot(x1 - x0, y1 - y0)
    return ("GND", layer, w, x0 + (y1 - y0) * n, y0 - (x1 - x0) * n, x1 + (y1 - y0) * n, y1 - (x1 - x0) * n)


def test_nothing_is_too_close(made):
    board = made[1]
    assert B.too_close(board) == []
    for gap in (-0.15, 0.1):
        bad = deepcopy(board)
        bad.tracks.append(_beside(board, gap))
        assert B.too_close(bad)


@kicad
def test_kicad_finds_nothing(made, tmp_path):
    r = K.check(K.write(made[1], tmp_path), CLI)
    assert r["errors"] == []
    assert r["warnings"] == []


@kicad
def test_kicad_does_notice_damage(made, tmp_path):
    """A clean result only counts if the same check fails on a broken board."""
    cut = deepcopy(made[1])
    cut.tracks = [t for t in cut.tracks if t[0] != "5V"]
    assert any(e.startswith("unconnected_items") for e in K.check(K.write(cut, tmp_path / "cut"), CLI)["errors"])
    # A stray track that touches one net only is that net's copper, and KiCad rightly renames it. A short joins two.
    short = deepcopy(made[1])
    at = {net: next((x, y) for _, p, x, y, *_ in short.pads() if p.net == net) for net in ("GND", "5V")}
    short.tracks.append(("GND", 0, 0.25, *at["GND"], *at["5V"]))
    assert any(e.startswith(("shorting_items", "clearance")) for e in K.check(K.write(short, tmp_path / "short"), CLI)["errors"])


@kicad
def test_kicad_notices_two_outputs_tied_together(tmp_path):
    db = default_db()
    board = B.design(run(GOALS["drone"], db).best, db)
    radio = next(c for c in board.comps if c.part and c.part.category == "radio")
    a, z = (p for p in radio.pads if re.match(r"[RT]X\d", p.net))
    a.net, z.net = z.net, a.net
    assert any("pin_to_pin" in e for e in K.check(K.write(B.route(board), tmp_path), CLI)["errors"])


@kicad
def test_kicad_reads_the_circuit_of_a_new_thing(tmp_path):
    """The same connections, and nothing that KiCad calls an error. Two sources on one wire do count as one."""
    import json
    import subprocess

    from bonkbuild.things import circuit
    from bonkbuild.things.model import Circuit

    from .test_design import CAR

    def errors(c, name):
        f = tmp_path / f"{name}.kicad_sch"
        f.write_text(circuit.schematic(c, "Car"), encoding="utf-8")
        subprocess.run([CLI, "sch", "erc", "--format", "json", "--severity-error", "-o", str(f.with_suffix(".json")), str(f)], check=True, capture_output=True)
        return [v["type"] for s in json.loads(f.with_suffix(".json").read_text())["sheets"] for v in s["violations"]], f

    c = Circuit.model_validate(CAR)
    bad, f = errors(c, "car")
    assert bad == []
    subprocess.run([CLI, "sch", "export", "netlist", "-o", str(f.with_suffix(".net")), str(f)], check=True, capture_output=True)
    text = f.with_suffix(".net").read_text()
    nets = {m[1].strip("/"): m[2].count("(node") for m in re.finditer(r'\(net\s+\(code "\d+"\)\s+\(name "([^"]+)"\)(.*?)(?=\(net\s|\Z)', text, re.S)}
    assert {n: k for n, k in nets.items() if not n.startswith("unconnected")} == {w.id: len(w.pins) for w in c.wires}
    drives = c.model_copy(update={"devices": [d.model_copy(update={"pins": [p.model_copy(update={"does": "out"}) if p.name.startswith("AIN") else p for p in d.pins]}) for d in c.devices]})
    assert "pin_to_pin" in errors(drives, "short")[0]


@kicad
def test_kicad_finds_nothing_on_the_board_of_a_new_thing(tmp_path):
    from bonkbuild.things import hub
    from bonkbuild.things.model import Circuit

    from .test_design import CAR
    from .test_hub import boat

    for name, c in {"boat": boat(), "car": Circuit.model_validate(CAR)}.items():
        r = K.check(K.write(hub.made(c, name), tmp_path / name), CLI)
        assert (name, r["errors"], r["warnings"]) == (name, [], [])
    cut = deepcopy(hub.made(boat(), "boat"))
    cut.tracks = [t for t in cut.tracks if t[0] != "THROTTLE"]
    assert any(e.startswith("unconnected_items") for e in K.check(K.write(cut, tmp_path / "cut"), CLI)["errors"])


def _pads(text: str) -> dict:
    out = {}
    for m in re.finditer(r'\(pad\s+"(\w+)"\s+\w+\s+\w+\s+\(at\s+([-\d. ]+)\)\s+\(size\s+([\d.]+)\s+([\d.]+)\)', text):
        x, y = map(float, m[2].split()[:2])
        out.setdefault(m[1], []).append((x, y, float(m[3]), float(m[4])))
    return out


@kicad
@pytest.mark.parametrize(
    "mine, lib",
    [
        (B.sh("J1", 0, 0, 0, [(str(i), "") for i in range(6)], ""), "Connector_JST.pretty/JST_SH_SM06B-SRSS-TB_1x06-1MP_P1.00mm_Horizontal"),
        (B.xh("J1", 0, 0, 0, [(str(i), "") for i in range(6)], ""), "Connector_JST.pretty/JST_XH_B6B-XH-A_1x06_P2.50mm_Vertical"),
        (B.chip("R1", "0805", 0, 0, 0, "a", "b", "", ""), "Resistor_SMD.pretty/R_0805_2012Metric"),
        (B.chip("D1", "SMA", 0, 0, 0, "a", "b", "", ""), "Diode_SMD.pretty/D_SMA"),
        (B.chip("F1", "NANO2", 0, 0, 0, "a", "b", "", ""), "Fuse.pretty/Fuse_Littelfuse-NANO2-451_453"),
        (B.screw_terminal("J1", 0, 0, [("a", ""), ("b", "")], ""), "TerminalBlock_Phoenix.pretty/TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal"),
    ],
    ids=["sh", "xh", "0805", "sma", "fuse", "terminal"],
)
def test_pads_sit_where_kicads_own_library_puts_them(mine, lib):
    """Pin spacing and row distance, against footprints we didn't draw. Pad sizes may differ a little."""
    root = next((p for p in (Path(CLI).resolve().parents[1] / "SharedSupport/footprints", Path("/usr/share/kicad/footprints")) if p.is_dir()), None)
    if not root:
        pytest.skip("KiCad's footprint library is not installed")
    theirs = _pads((root / f"{lib}.kicad_mod").read_text(encoding="utf-8"))
    ours = {}
    for p in mine.pads:
        ours.setdefault(p.name, []).append((p.x, p.y, p.w, p.h))
    assert ours.keys() == theirs.keys()
    dx, dy = (theirs["1"][0][k] - ours["1"][0][k] for k in (0, 1))  # they may count from another origin
    for name in ours:
        for a, z in zip(sorted(ours[name]), sorted(theirs[name]), strict=True):
            assert (a[0] + dx, a[1] + dy) == pytest.approx(z[:2], abs=0.12), name
            assert a[2:] == pytest.approx(z[2:], abs=0.45), name
