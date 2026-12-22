"""The whole machine as one STEP assembly, for Fusion, FreeCAD, Onshape and the rest. The same drawings as the web page, as solids.

Needs build123d. Words printed on parts are left out, and so are the open meshes, whose makers publish their own CAD.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .kit import rgb


def _place(at: list[float]):
    from build123d import Location

    return Location(tuple(at[:3]), tuple(at[3:6]) if len(at) > 3 else (0, 0, 0))


def _face(o: Any, holes: list = ()):
    from build123d import Face, Plane, Pos, Wire

    def wire(p: Any):
        if isinstance(p, dict):
            x, y, r = p["c"]
            return Pos(x, y, 0) * Wire.make_circle(r, Plane.XY)
        clean = [q for i, q in enumerate(p) if abs(q[0] - p[i - 1][0]) + abs(q[1] - p[i - 1][1]) > 1e-3]
        return Wire.make_polygon([(x, y, 0) for x, y in clean], close=True)

    try:
        face = Face(wire(o), [wire(h) for h in holes])
        if face.is_valid:
            return face
    except Exception:  # noqa: BLE001, S110
        pass
    return Face(wire(o)) - [Face(wire(h)) for h in holes]  # a hole that runs over the edge is no hole to the kernel, so it is cut out


def solid(s: dict) -> Any | None:
    """One shape at its own origin. None for what has no place in a CAD file."""
    from build123d import Axis, Plane, Solid, Wire, extrude, revolve

    k = s["k"]
    if k == "ext" and not s.get("wrap"):
        return extrude(_face(s["o"], s.get("h", [])), s["t"], dir=(0, 0, 1))
    if k == "rev":
        return revolve(Plane.XZ * _face(s["p"]), Axis.Z, 360)
    if k == "loft":
        make = getattr(Solid, "loft", None) or Solid.make_loft  # the name changed
        return make([Wire.make_polygon([tuple(p) for p in ring], close=True) for ring in s["r"]], ruled=True)
    if k == "tube":
        return _wire(s)
    return None


def _fewer(p: list[tuple], off: float) -> list[tuple]:
    """The points a line needs to stay within `off` mm of where it was (Douglas-Peucker)."""
    if len(p) < 3:
        return p
    a, b = p[0], p[-1]
    way = [b[k] - a[k] for k in range(3)]
    long = sum(v * v for v in way) or 1e-9

    def far(q: tuple) -> float:
        t = max(0.0, min(1.0, sum((q[k] - a[k]) * way[k] for k in range(3)) / long))
        return sum((q[k] - a[k] - t * way[k]) ** 2 for k in range(3))

    i = max(range(1, len(p) - 1), key=lambda i: far(p[i]))
    return [a, b] if far(p[i]) <= off * off else [*_fewer(p[: i + 1], off)[:-1], *_fewer(p[i:], off)]


def _wire(s: dict) -> Any:
    """Straight pieces with a ball at every bend: an eighth of the file size of a swept curve, and it never fails."""
    from build123d import Compound, Plane, Pos, Solid, Vector

    r, pts = s["d"] / 2, _fewer([tuple(p) for p in s["p"]], min(0.3, s["d"] / 4))
    pieces = [Pos(*q) * Solid.make_sphere(r, angle1=-90) for q in pts[1:-1]]
    for p, q in zip(pts, pts[1:], strict=False):
        way = Vector(*q) - Vector(*p)
        if way.length > 0.01:
            pieces.append(Solid.make_cylinder(r, way.length, Plane(origin=p, z_dir=way)))
    return Compound(pieces)


def bodies(look: list[dict]) -> list[tuple[str, Any]]:
    """Every solid of a drawing with its material."""
    out: list[tuple[str, Any]] = []
    for s in look:
        places = [_place(a) for a in s.get("at", [[0, 0, 0]])]
        if s["k"] == "set":
            inner = bodies(s["s"])
            out += [(m, p * b) for p in places for m, b in inner]
        else:
            body = solid(s)
            if body is not None:
                out += [(s["m"], p * one) for p in places for one in body.solids()]
    return out


def assembly(scene: dict[str, Any], names: dict[str, str], real: dict[str, list[tuple[Any, str]]] | None = None) -> Any:
    """`names` are the parts' full names. `real` holds true solids, already in place, for the parts that were designed here."""
    from build123d import Color, Compound

    looks: dict[int, list[tuple[str, Any]]] = {}
    children = []
    done: set[str] = set()
    for i in scene["items"]:
        label = (
            f"{names[i['part']]}: {i['label']}"
            if i["part"] in names and i["label"].lower() not in names[i["part"]].lower()
            else names.get(i["part"], i["label"])
        )
        if real and i["part"] in real:
            if i["part"] in done:
                continue
            done.add(i["part"])
            parts = [(c, b) for whole, c in real[i["part"]] for b in whole.solids()]
        else:
            if i["look"] not in looks:
                looks[i["look"]] = bodies(scene["looks"][i["look"]])
            at = _place([*i["pos"], *i.get("turn", [0, 0, 0])])
            parts = [(m, at * b) for m, b in looks[i["look"]]]
        if not parts:
            continue
        by: dict[str, list] = {}
        for m, b in parts:
            by.setdefault(m, []).append(b)
        group = []
        for m, list_ in by.items():  # one coloured body per material keeps the tree short
            c = Compound(list_)
            c.label, c.color = m if not m.startswith("#") else "plastic", Color(*(v / 255 for v in rgb(m)))
            group.append(c)
        children.append(Compound(label=label, children=group))
    return Compound(label="machine", children=children)


def export(scene: dict[str, Any], names: dict[str, str], path: Path, real: dict[str, list[tuple[Any, str]]] | None = None) -> None:
    from build123d import export_step

    path.parent.mkdir(parents=True, exist_ok=True)
    export_step(assembly(scene, names, real), str(path), write_pcurves=False)
