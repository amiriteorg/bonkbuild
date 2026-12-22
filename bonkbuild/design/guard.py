"""The printed guard frame as a solid, and whether it is stiff and strong enough.

frame.py decides the numbers. This draws them, checks the drawing against everything mounted on it, and loads it in a finite
element model: gmsh makes the mesh, scikit-fem solves it.
"""

from __future__ import annotations

from math import atan2, degrees

from .. import frame as fr
from ..schemas import Solid
from .direction import Direction
from .shape import DENSITY, Printed, _apart, _printable, _whole


def draw(f: fr.Frame, solids: list[Solid], d: Direction, material: str = "PETG") -> Printed:
    """The guard frame, in the machine's own axes: x forward, y left, the motors stand on z = 1. Same numbers as bonkbuild/frame.py."""
    from build123d import Align, Box, Circle, Cylinder, Pos, Rectangle, Rot, Sketch, SlotOverall, extrude

    low = (Align.CENTER, Align.CENTER, Align.MIN)
    tall, a, at = fr.HIGH - fr.LOW, f.a, [(sx * f.a, sy * f.a) for sx in (-1, 1) for sy in (-1, 1)]
    n, hole, circle = f.screws
    x0, x1 = f.tail

    # the flat floor: a star between the hoops and a pad behind them for the flow sensor
    flat = Sketch() + Rectangle(2 * a, 2 * a) + Pos((x0 + x1) / 2 + 1, 0) * Rectangle(x1 - x0 + 2, 16)
    flat -= [Pos(x, y) * Circle(f.inner + fr.WALL / 2) for x, y in at]
    flat -= [Pos(0, s * (fr.PACK_W / 2 + 0.5 + fr.SLOT_W / 2)) * SlotOverall(fr.SLOT_L, fr.SLOT_W) for s in (-1, 1)]
    body = Pos(0, 0, fr.LOW) * extrude(flat, fr.FLOOR)
    for i in range(4):  # the board's holes lie on the axes
        body += Rot(0, 0, 90 * i) * Pos(f.post, 0, fr.LOW) * Cylinder(fr.POST_R, tall, align=low)
    body -= [Pos(x, y, fr.LOW - 1) * Cylinder(f.inner + fr.WALL / 2, tall + 2, align=low) for x, y in at]

    for x, y in at:
        hoop = Cylinder(f.outer, tall, align=low) - Cylinder(f.inner, tall, align=low)
        for turn in f.windows(x, y):
            hoop -= Rot(0, 0, turn) * Pos(f.outer, 0, tall / 2) * Rot(45, 0, 0) * Box(6, fr.WINDOW, fr.WINDOW)
        disc = Cylinder(f.disc, fr.FLOOR, align=low)
        for k in range(fr.RIBS):
            arm = Rot(0, 0, degrees(atan2(-y, -x)) + 360 / fr.RIBS * k)
            long = f.inner + fr.WALL / 2
            disc += arm * Pos(long / 2, 0, 0) * Box(long, fr.RIB_W, fr.FLOOR, align=low)
            disc += arm * Pos((fr.CAN + long) / 2, 0, 0) * Box(long - fr.CAN, fr.RIB_W, fr.RIB_H, align=low)
        disc -= Pos(0, 0, -1) * Cylinder(2.5, fr.FLOOR + 6, align=low)
        for k in range(n):
            disc -= Rot(0, 0, 360 / n * k + 60) * Pos(circle, 0, -1) * Cylinder(hole / 2, fr.FLOOR + 6, align=low)
        body += Pos(x, y, fr.LOW) * (hoop + disc)
    for i in range(4):
        body -= Rot(0, 0, 90 * i) * Pos(f.post, 0, fr.HIGH - 8) * Cylinder(fr.SCREW / 2, 9, align=low)

    out = Printed(f.id, "Guard frame", body, material, d.body, (0, 0, 0), 0)
    out.upright = True
    props = [(s.pos, s.size[0] / 2) for s in solids if s.label == "Prop"]
    swept = [(f"prop {i + 1}", Pos(p[0], p[1], p[2] - 2.25) * Cylinder(r + 0.8, 4.5, align=low)) for i, (p, r) in enumerate(props)]
    cans = [(f"motor {i + 1}", Pos(s.pos[0], s.pos[1], s.pos[2] - s.size[2] / 2) * Cylinder(s.size[0] / 2 + 0.3, s.size[2], align=low))
            for i, s in enumerate(s for s in solids if s.label == "Motor")]  # fmt: skip
    boxes = [(s.label, Pos(*s.pos) * Rot(0, 0, s.yaw_deg) * Box(*s.size)) for s in solids if s.shape == "box" and s.collides]
    out.checks += [_whole(body), _apart(body, [], swept + cans + boxes), _printable(body, upright=True), _weighs(f, body, material)]
    flow = next((s for s in solids if s.label == "Flow sensor"), None)
    if flow:
        pad = (max(x0, flow.pos[0] - flow.size[0] / 2), min(x1, flow.pos[0] + flow.size[0] / 2))
        on = pad[1] - pad[0]
        out.checks.append(("sensor", on >= 0.6 * flow.size[0], f"{on:.0f} of its {flow.size[0]:.0f} mm stick to the pad behind the hoops."))
    bed = next((s.pos[2] + s.size[2] / 2 for s in solids if s.label.startswith("Gear board")), None)
    screw = 8 if bed is None else min((n for n in range(8, 41, 2)), key=lambda n: abs(n - (bed - fr.HIGH) - 6))  # 6 mm bite in an 8 mm hole
    out.notes = [f"Print it standing on its flat floor in {material}: 0.2 mm layers, 0.4 mm nozzle, walls only, no supports.",
                 f"Motors screw on from below. The {'board goes' if bed is None else 'boards go'} on the four posts "
                 f"with M2 x {screw} screws through the rubber grommets.",
                 "A 9 mm hook-and-loop strap through the two slots holds the battery. The flow sensor sticks under the pad at the back."]  # fmt: skip
    return out


def _weighs(f: fr.Frame, body, material: str) -> tuple[str, bool, str]:
    real, plan = body.volume * DENSITY[material], f.mass_g
    return ("weight", abs(real - plan) <= 0.06 * plan, f"The solid weighs {real:.1f} g. The parts list counted on {plan:.1f} g.")


# ------------------------------------------------------------------- stiff and strong

STIFF = {"PETG": 1700.0, "PLA": 2600.0}  # MPa as printed, below the bulk figure
STRONG = {"PETG": 30.0, "PLA": 35.0}  # MPa along the layers. Across them a print holds perhaps half
LIFTS_LAYERS = 0.5
SAFETY = 3.0  # vibration, heat from the motors, prints that came out worse
MIN_HZ = 80.0  # below this a frame moves in the band the flight controller steers in
MIN_BUMP = 1.0  # m/s, a brisk indoor speed, one hoop straight into a wall


class Model:
    """One solid piece of plastic with things bolted on. Quadratic tetrahedra. Units mm, N, MPa, tonnes."""

    def __init__(self, solid, material: str, size: float = 4.0):
        import tempfile
        from pathlib import Path

        import numpy as np
        from build123d import export_step
        from skfem import Basis, BilinearForm, ElementTetP2, ElementVector
        from skfem.helpers import ddot, dot, eye, sym_grad, trace

        with tempfile.TemporaryDirectory() as tmp:
            export_step(solid, str(Path(tmp) / "part.step"))
            self.mesh = _mesh(Path(tmp) / "part.step", size)
        e, nu, rho = STIFF[material], 0.38, DENSITY[material] * 1e-6
        lam, mu = e * nu / (1 + nu) / (1 - 2 * nu), e / 2 / (1 + nu)
        self.stress = lambda u: lam * eye(trace(sym_grad(u)), 3) + 2 * mu * sym_grad(u)
        self.basis = Basis(self.mesh, ElementVector(ElementTetP2()), intorder=2)
        self.k = BilinearForm(lambda u, v, w: ddot(self.stress(u), sym_grad(v))).assemble(self.basis).tocsc()
        self.m = BilinearForm(lambda u, v, w: rho * dot(u, v)).assemble(self.basis)
        self.np = np

    def faces(self, test, what: str = ""):
        found = self.mesh.facets_satisfying(test, boundaries_only=True)
        if not len(found):
            raise ValueError(f"the mesh has no faces for the {what}")
        return found

    def _on(self, where):
        from skfem import FacetBasis

        fb = FacetBasis(self.mesh, self.basis.elem, facets=where, intorder=4)
        return fb, float(fb.dx.sum())

    def weigh_down(self, where, grams: float) -> None:
        from skfem import BilinearForm
        from skfem.helpers import dot

        fb, area = self._on(where)
        self.m = self.m + BilinearForm(lambda u, v, w: grams * 1e-6 / area * dot(u, v)).assemble(fb)

    def lowest_hz(self, held=None) -> float:
        """The first frequency at which it bends. Free in the air there are six rigid motions at zero before it."""
        from scipy.sparse.linalg import eigsh

        np, k, m = self.np, self.k, self.m.tocsc()
        if held is not None:
            free = np.setdiff1d(np.arange(k.shape[0]), self.basis.get_dofs(held).all())
            k, m = k[free][:, free], m[free][:, free]
        w2 = eigsh(k, k=8, M=m, sigma=-((2 * np.pi * 15) ** 2), which="LM", return_eigenvectors=False)
        return float(sorted(np.sqrt(np.abs(w2)) / 2 / np.pi)[6 if held is None else 0])

    def hold(self, where) -> None:
        from scipy.sparse.linalg import splu

        np = self.np
        self.free = np.setdiff1d(np.arange(self.k.shape[0]), self.basis.get_dofs(where).all())
        self.lu = splu(self.k[self.free][:, self.free])

    def push(self, where, way: tuple[float, float, float], newton: float):
        """(shape it bends into, work done by the load in N mm)"""
        from skfem import LinearForm

        fb, area = self._on(where)
        load = LinearForm(lambda v, w: newton / area * sum(way[i] * v[i] for i in range(3))).assemble(fb)
        x = self.np.zeros(self.k.shape[0])
        x[self.free] = self.lu.solve(load[self.free])
        return x, float(load @ x)

    def worst(self, x) -> float:
        """Von Mises stress that only 0.1 % of the volume exceeds, from element averages. The very peak sits in a sharp
        inside corner and grows with every finer mesh, so it says nothing."""
        from skfem.helpers import ddot, eye, trace

        np = self.np
        s = self.stress(self.basis.interpolate(x))
        dev = s - eye(trace(s) / 3, 3)
        vol = self.basis.dx.sum(axis=1)
        mean = (np.sqrt(1.5 * ddot(dev, dev)) * self.basis.dx).sum(axis=1) / vol
        order = np.argsort(mean)[::-1]
        return float(mean[order][np.searchsorted(np.cumsum(vol[order]), 0.001 * vol.sum())])


def loads(p: Printed, f: fr.Frame, solids: list[Solid], thrust_g: float, size: float = 4.0) -> dict[str, float]:
    """{"hz", "thrust_mpa", "thrust_mm", "bump_mps", "bump_n", "nodes"}"""
    import numpy as np

    x = Model(p.solid, p.material, size)
    top = fr.LOW + fr.FLOOR
    discs = [x.faces(lambda q, a=a, b=b: (abs(q[2] - top) < 1e-3) & (np.hypot(q[0] - a, q[1] - b) < f.disc), "motors")
             for a in (-f.a, f.a) for b in (-f.a, f.a)]  # fmt: skip
    near = lambda q: np.minimum(np.hypot(abs(q[0]) - f.post, q[1]), np.hypot(q[0], abs(q[1]) - f.post))  # noqa: E731
    posts = x.faces(lambda q: (abs(q[2] - fr.HIGH) < 1e-3) & (near(q) < fr.POST_R), "board")
    under = x.faces(lambda q: (abs(q[2] - fr.LOW) < 1e-3) & (abs(q[1]) < fr.PACK_W / 2) & (abs(q[0]) < f.a), "battery")

    def grams(*labels: str) -> float:
        return sum(s.mass_g for s in solids if s.label in labels)

    motor, low, own = grams("Motor", "Prop"), grams("Battery", "Flow sensor"), grams("Duct", "Frame")
    total = sum(s.mass_g for s in solids)
    for d in discs:
        x.weigh_down(d, motor / 4)
    x.weigh_down(under, low)
    x.weigh_down(posts, total - motor - low - own)
    hz = x.lowest_hz()

    x.hold(posts)
    lift = sum(x.push(d, (0, 0, 1), thrust_g / 4000 * 9.81)[0] for d in discs)
    side = x.mesh.p[0].max()
    wall = x.faces(lambda q: (q[0] > side - 0.6) & (q[1] > 0), "front hoop")
    bent, give = x.push(wall, (-1, 0, 0), 1.0)  # under one newton, so the work is also the give in mm
    newton = STRONG[p.material] / x.worst(bent)
    bump = newton * float(np.sqrt(give / (total * 1e-6))) / 1000  # all the speed goes into bending the hoop: m v2 = F2 / k
    return {"hz": hz, "thrust_mpa": x.worst(lift), "thrust_mm": float(abs(lift[x.basis.nodal_dofs[2]]).max()), "bump_mps": bump,
            "bump_n": newton, "nodes": int(x.mesh.p.shape[1])}  # fmt: skip


def there() -> bool:
    """Really loads them: on a bare Linux gmsh is installed but misses a system library."""
    try:
        import gmsh  # noqa: F401
        import skfem  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def judge(x: dict[str, float], material: str) -> list[tuple[str, str, bool, str]]:
    """(id, what it means, good enough, the numbers) from `loads`."""
    may = STRONG[material] * LIFTS_LAYERS / SAFETY
    return [
        ("stiff", "Stiffer than the flight controller needs", x["hz"] >= MIN_HZ, f"First bends at {x['hz']:.0f} Hz. {MIN_HZ:.0f} Hz is the least."),
        ("thrust", "Carries full thrust", x["thrust_mpa"] <= may,
         f"{x['thrust_mpa']:.1f} MPa with all four motors at full. {may:.0f} MPa allowed across the layers. A motor lifts {x['thrust_mm']:.1f} mm."),
        ("bump", "Survives a bump into a wall", x["bump_mps"] >= MIN_BUMP,
         f"A hoop starts to crack at {x['bump_mps']:.1f} m/s, or {x['bump_n']:.0f} N. {MIN_BUMP:g} m/s is the least. Faster than that it breaks."),
    ]  # fmt: skip


def _mesh(step, size: float):
    import gmsh
    import numpy as np
    from skfem import MeshTet

    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MeshSizeMin", size / 4)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 8)
        gmsh.model.occ.importShapes(str(step))
        gmsh.model.occ.synchronize()
        gmsh.model.mesh.generate(3)
        tags, xyz, _ = gmsh.model.mesh.getNodes()
        _, nodes = gmsh.model.mesh.getElementsByType(4)
    finally:
        gmsh.finalize()
    at = np.zeros(int(tags.max()) + 1, dtype=np.int64)
    at[tags.astype(np.int64)] = np.arange(len(tags))
    t = at[nodes.astype(np.int64)].reshape(-1, 4).T
    used, t = np.unique(t, return_inverse=True)
    return MeshTet(xyz.reshape(-1, 3).T[:, used], t.reshape(4, -1))
