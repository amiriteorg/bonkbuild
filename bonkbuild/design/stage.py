"""Runs the whole design stage: draw, weigh, check again with the new parts on board, write the files and the record."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from .. import export as ex
from .. import frame as fr
from .. import looks
from ..db import PartsDB
from ..draft import Made
from ..looks import made as made_look
from ..report import markdown
from ..schemas import MadePart, Solid, VerifiedBuild
from ..solver import rebuild
from ..vehicles.rover import ROMI_DECK_Z
from . import board as bo
from . import firmware, guard, kicad, qa, shape, sitl, slicer
from .direction import Direction

MASKS = {"Black": (25, 25, 28), "White": (240, 240, 240), "Green": (20, 100, 50), "Blue": (25, 60, 150), "Red": (170, 25, 30), "Yellow": (225, 180, 20),
         "Purple": (80, 30, 110)}  # fmt: skip
STANDOFF = 10.0  # M3, between the Romi's deck and the carrier board
NOTHING = ("There is nothing to design for this machine yet. The design stage covers drones built around a MicoAir743 V2 board with a radio and a compass, "
           "and the Romi rover with a TB6612 driver and a lidar.")  # fmt: skip


@dataclass
class Design:
    build: VerifiedBuild  # the machine with its made parts on board
    record: qa.Record
    board: bo.Board
    prints: list[shape.Printed]
    direction: Direction
    model: dict  # for the 3D view

    @property
    def state(self) -> str:
        return qa.state(self.record)


def _mask(color: str) -> str:
    want = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
    return min(MASKS, key=lambda k: sum((a - b) ** 2 for a, b in zip(want, MASKS[k], strict=True)))


def _plate(b: bo.Board, at: tuple[float, float, float], yaw: float, mass: float) -> Solid:
    xs, ys = [p[0] for p in b.outline], [p[1] for p in b.outline]
    return Solid(part_id=b.name, label=b.title.split(" for ")[0], shape="box", size=(max(xs) - min(xs), max(ys) - min(ys), b.thickness), pos=at, yaw_deg=yaw,
                 mass_g=mass, collides=False)  # fmt: skip


def draw(b: VerifiedBuild, db: PartsDB, d: Direction) -> tuple[bo.Board, shape.Printed, Made]:
    board = bo.design(b, db)
    if board is None:
        raise ValueError(NOTHING)
    board.mask = _mask(d.body)
    bo.route(board)
    parts = {x.category: db[x.part_id] for x in b.bom if not x.shared}
    made = Made()
    if b.vehicle_type == "multirotor":
        fc = next(s for s in b.solids if s.label == "Flight controller")
        fc_top = fc.pos[2] + fc.size[2] / 2
        printed = shape.canopy(board, d, fc_top, parts.get("receiver"))
        mid, yaw, top = (0.0, 0.0), -45.0, printed.at[2]
        for kind, m, size in shape.riding(board, parts.get("receiver")):
            x, y = shape.turn(m[0], m[1], yaw)
            p = parts[kind]
            made.moved[p.id] = Solid(part_id=p.id, label=p.name, shape="box", size=size, pos=(x, y, top + m[2]), yaw_deg=yaw, mass_g=p.mass_g or 0)
    else:
        printed = shape.bracket(parts["lidar"], d)
        mid, yaw, top = (45.75, 0.0), -90.0, ROMI_DECK_Z + STANDOFF + board.thickness
        li, floor = parts["lidar"], printed.at[2] + 15.0
        made.moved[li.id] = Solid(part_id=li.id, label=li.name, shape="cylinder", size=(li.dimensions_mm.l, li.dimensions_mm.w, li.dimensions_mm.h),
                                  pos=(shape.ROMI_COVER_X, 0, floor + li.dimensions_mm.h / 2), mass_g=li.mass_g or 0)  # fmt: skip
    for c in board.comps:
        if c.part:
            made.moved[c.part.id] = shape.comp_solid(c, (*mid, 0), yaw, top)
    grams = bo.bare_mass_g(board)
    made.solids = [_plate(board, (*mid, top - board.thickness / 2), yaw, grams), printed.box()]
    made.parts = [
        MadePart(id=board.name, label=board.title, process="circuit board", mass_g=round(grams, 1), how=board.notes,
                 material=f"FR4 {board.thickness:g} mm, {board.mask.lower()}"),
        MadePart(id=printed.id, label=printed.label, process="3D print", material=printed.material, mass_g=round(printed.mass_g, 1), how=printed.notes),
    ]  # fmt: skip
    return board, printed, made


def run(b: VerifiedBuild, db: PartsDB, d: Direction, folder: Path, *, say: Callable[[str], None] = lambda s: None) -> Design:
    """Everything into `folder`, which must be new, empty, or the output of an earlier run."""
    if b.status != "FEASIBLE":
        raise ValueError("The parts don't meet the goal yet, so there is nothing to design around.")
    if folder.exists() and any(folder.iterdir()) and not (folder / qa.RECORD).exists():
        raise FileExistsError(f"{folder} has other files in it. Pick a new folder.")
    if (folder / qa.RECORD).exists():
        old = qa.load(folder)
        if any(t.value is not None for t in old.bench) or old.waivers or old.signed_by:
            raise FileExistsError(f"{folder} holds bench results or a signature. Pick a new folder and keep that one.")
        if diff := [f for f in qa.changed(old, folder) if (folder / f).exists()]:
            raise FileExistsError(f"{diff[0]} in {folder} was changed or added by hand. Pick a new folder.")
    checks: list[qa.MachineCheck] = []

    def check(id: str, group: str, label: str, tool: str, ok: bool | None, detail: str) -> None:
        checks.append(qa.MachineCheck(id=id, group=group, label=label, tool=tool, result="not run" if ok is None else "pass" if ok else "fail", detail=detail))
        say(f"{'  --  ' if ok is None else '  ok  ' if ok else ' FAIL '} {label}: {detail}")

    say("Drawing what no shop sells")
    board, printed, made = draw(b, db, d)
    bought, prints, left_out = b, [printed], ""
    b = rebuild(bought.spec, bought.key, db, made)
    if b.status != "FEASIBLE" and printed.id == "canopy":  # it only covers things, so it is the first to go
        bare = replace(made, parts=[p for p in made.parts if p.id != printed.id], solids=[s for s in made.solids if s.part_id != printed.id])
        if (without := rebuild(bought.spec, bought.key, db, bare)).status == "FEASIBLE":
            left_out = f" No canopy: with it, {_misses(b)}."
            b, made, prints = without, bare, []
    frame = fr.read(b.key[0])
    if frame:  # drawn last: it has to clear everything that is on the machine by now
        prints.append(p := guard.draw(frame, b.solids, d))
        b.made.append(MadePart(id=p.id, label=p.label, process="3D print", material=p.material, mass_g=round(p.mass_g, 1), how=p.notes, listed=True))

    if (folder / qa.RECORD).exists():  # remove what the last run wrote, and nothing else
        for name in old.files:
            (folder / name).unlink(missing_ok=True)
        (folder / qa.RECORD).unlink()
        (folder / qa.REPORT).unlink(missing_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    texts = ex.files(b, db) | {"report.md": markdown(b, db), "direction.json": d.model_dump_json(indent=2) + "\n"}
    texts["verified_build.json"] = b.model_dump_json(indent=2) + "\n"
    for name, text in texts.items():
        (folder / name).write_text(text, encoding="utf-8")

    # the machine as a whole
    grams = made.mass_g
    check("whole", "Machine", "Still meets the goal with the made parts on it", "bonkbuild", b.status == "FEASIBLE",
          _misses(b) or f"{grams:.1f} g of made parts. {b.physics['auw_g']:.0f} g in all, {b.physics['time_min']:.1f} min.{left_out} "
          "What a board factory charges isn't in the price.")  # fmt: skip

    # the board
    lost = bo.missing_links(b, board, db)
    check("wires", "Circuit board", "Every wire in the wiring list is on the board", "bonkbuild", not lost and not board.failed,
          "; ".join(lost + [f"no route for {n}" for n in board.failed])
          or f"{len(board.nets())} nets, {len(board.tracks)} tracks, {len(board.vias)} vias.")  # fmt: skip
    near = bo.too_close(board)
    check("gaps", "Circuit board", "Copper keeps its distance", "bonkbuild", not near, "; ".join(near[:4]) or f"Nothing closer than {bo.CLEARANCE:g} mm.")
    project = kicad.write(board, folder / "board")
    if cli := kicad.find():
        r = kicad.check(project, cli)
        three = [("erc", "Electrical rules on the schematic", ("electrical",)), ("drc", "Design rules on the layout", ("layout", "unconnected")),
                 ("parity", "Layout and schematic agree", ("parity",))]  # fmt: skip
        for id, label, kinds in three:
            count = sum(sum(r["counts"][k].values()) for k in kinds)
            text = "No errors, no warnings." if not count else f"{count} findings: " + "; ".join((r["errors"] + r["warnings"])[:3])
            check(id, "Circuit board", label, r["tool"], not count, text)
        kicad.fabricate(project, cli, board)
    else:
        why = "KiCad isn't installed here. Get it from kicad.org or set BONKBUILD_KICAD."
        check("erc", "Circuit board", "Electrical rules on the schematic", "KiCad", None, why)
        check("drc", "Circuit board", "Design rules on the layout", "KiCad", None, why)
        check("parity", "Circuit board", "Layout and schematic agree", "KiCad", None, why)

    # the printed parts
    names = {"solid": "One closed solid", "clear": "Clears everything around it", "clips": "Clips bend without breaking", "overhang": "Prints without support",
             "lidar screws": "Screws don't reach too deep", "view": "The lidar sees over the wheels",
             "weight": "Weighs what the parts list says", "sensor": "The flow sensor has something to stick to"}  # fmt: skip
    binary = slicer.find()
    for p in prints:
        files, tag = shape.export(p, folder / "print"), "frame_" if frame and p.id == frame.id else ""
        group = "Guard frame" if tag else "Printed parts"
        for id, ok, text in p.checks:
            check(f"{tag or 'print_'}{id.replace(' ', '_')}", group, names[id], "build123d", ok, text)
        if binary:
            s = slicer.slice_part(next(f for f in files if f.suffix == ".stl"), p.material, binary)
            text = f"{s['grams']:.1f} g and {s['minutes']:.0f} min on a generic printer. {s['said'] or 'No warnings.'}" if s["grams"] else s["said"]
            check(f"{tag}slice", group, "A slicer accepts it", s["tool"], s["ok"], text)
        else:
            why = "PrusaSlicer isn't installed here. Get it from prusa3d.com or set BONKBUILD_SLICER."
            check(f"{tag}slice", group, "A slicer accepts it", "PrusaSlicer", None, why)
        if tag:
            _strength(b, frame, p, check)

    if b.vehicle_type == "multirotor":
        _software_drone(b, db, check)
    else:
        _software_rover(b, db, folder / "firmware", check)
    say("Drawing the whole machine")
    scene = model(b, board, prints, db)
    _step(b, prints, scene, folder / "model" / "machine.step")
    return Design(b, qa.new(b, checks, folder), board, prints, d, scene)


def _misses(b: VerifiedBuild) -> str:
    bad = [c for c in b.checks if c.status == "FAIL" or (c.status == "UNKNOWN" and c.requirement)]
    return "; ".join(f"{c.label.lower()} {c.value:g} {c.unit}, wanted {c.limit:g}" if c.limit is not None and c.value is not None else f"{c.label}: {c.detail}"
                     for c in bad)  # fmt: skip


def _strength(b: VerifiedBuild, f: fr.Frame, p: shape.Printed, check: Callable) -> None:
    if not guard.there():
        why = "gmsh and scikit-fem aren't installed here: pip install 'bonkbuild[design,strength]'"
        return check("frame_strength", "Guard frame", "Stiff and strong enough", "scikit-fem", None, why)
    import gmsh
    import skfem

    for id, label, ok, text in guard.judge(guard.loads(p, f, b.solids, b.physics["max_thrust_g"]), p.material):
        check(f"frame_{id}", "Guard frame", label, f"gmsh {gmsh.__version__}, scikit-fem {skfem.__version__}", ok, text)


def _software_drone(b: VerifiedBuild, db: PartsDB, check: Callable) -> None:
    label = "ArduPilot flies it with our settings file"
    try:
        import pymavlink  # noqa: F401

        there = sitl.find()
    except ImportError:
        there = None
    if not there:
        return check("flight", "Software", label, "ArduPilot SITL", None, "ArduPilot's simulator isn't here. docs/TOOLS.md has the commands that build it.")
    ok, text = sitl.verdict(sitl.fly(b, db))
    check("flight", "Software", label, f"ArduPilot SITL {sitl.VERSION}", ok, text)


def _software_rover(b: VerifiedBuild, db: PartsDB, folder: Path, check: Callable) -> None:
    if not firmware.supported(b):
        return check("firmware", "Software", "Firmware", "bonkbuild", None, "Firmware is only written for the Pico 2 W with encoders and a lidar.")
    for name, text in firmware.files(b, db).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    if pio := firmware.find():
        r = firmware.compile_it(folder, pio)
        text = f"No warnings. {r['flash_pct']:g} % of flash, {r['ram_pct']:g} % of memory." if r["ok"] else r["said"]
        check("compile", "Software", "Firmware compiles for the controller", r["tool"], r["ok"], text)
    else:
        check("compile", "Software", "Firmware compiles for the controller", "PlatformIO", None, "PlatformIO isn't installed here: pip install platformio")
    try:
        import mujoco

        if not (shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")):
            raise ImportError
        for name, ok, text in firmware.drive(b, db):
            check("drive_" + "_".join(name.lower().replace("'", "").split()), "Software", name, f"MuJoCo {mujoco.__version__}", ok, text)
    except ImportError:
        check("drive", "Software", "Drives in simulation", "MuJoCo", None, "Needs a C++ compiler and: pip install mujoco")


def _step(b: VerifiedBuild, prints: list[shape.Printed], scene: dict, path: Path) -> None:
    """The finished machine as one CAD assembly, with the printed parts as the true solids they were cut from."""
    from build123d import Location

    from ..looks import cad

    real = {p.id: [(Location(tuple(p.at), (0, 0, p.yaw_deg)) * body, color) for body, color in ((p.solid, p.color), (p.inlay, p.accent)) if body is not None]
            for p in prints}  # fmt: skip
    names = {x.part_id: x.name for x in b.bom} | {m.id: m.label for m in b.made}
    cad.export(scene, names, path, real)


def model(b: VerifiedBuild, board: bo.Board, prints: list[shape.Printed], db: PartsDB) -> dict:
    """The finished machine for the 3D view: the board from its own layout, the printed parts from their solids."""
    drawn = {}
    for p in prints:
        bodies = []
        for body, color in ((p.solid, p.color), (p.inlay, p.accent)):
            if body is not None:
                pts, tris = shape.mesh(body, 0.05)
                placed = [(*shape.turn(x, y, p.yaw_deg), z + p.at[2]) for x, y, z in pts]
                bodies.append((made_look.triangles([(x + p.at[0], y + p.at[1], z) for x, y, z in placed], tris, color), color))
        drawn[p.id] = (p.label, bodies)
    top = next(s for s in b.solids if s.part_id == board.name)
    at = (top.pos[0], top.pos[1], top.pos[2] + top.size[2] / 2)
    return looks.scene(b, db, made_look.Made(board, at, top.yaw_deg, drawn))
