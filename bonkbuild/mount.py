"""Printable brackets for the motors of a system, and a hinge for whatever they open.

Boxes only, like the case, so the same mesh code draws them. A round hole is a stack of boxes that touch the circle.
"""

from __future__ import annotations

from math import sqrt

from .case import PLA, Box, volume
from .case import mesh as _mesh
from .schemas import Mount, Part

PLATE, BASE, DEEP = 4.0, 5.0, 34.0  # the plate the motor sits on, the foot, and how far the foot reaches back
SIDE, EAR = 4.0, 13.0  # the walls beside the motor, and the foot beyond them, where the screws go
STEPS = 14
SCREW = 4.5  # in the foot: a wood screw of 4 mm or an M4
LAYERS_MPA = 15.0  # what we count on where printed layers are pulled apart. Test bars take two to three times that
STALL = 3.0  # we rate motors at about a third of the force they stall at
Op = tuple[bool, Box]


def _hole(x: float, y: float, z0: float, z1: float, d: float, long: float = 0) -> list[Op]:
    """Along z. `long` makes a slot of it, in x."""
    r, n = d / 2, 2 if d < 8 else 5
    at = [r * sqrt(1 - ((k + 0.5) / (n + 0.5)) ** 2) for k in range(n)] + [r * 0.2]
    ops: list[Op] = []
    for k, half in enumerate(at):
        up = r * (k + 0.5) / (n + 0.5) if k < n else r
        ops.append((False, (x - half - long / 2, y - up, z0, x + half + long / 2, y + up, z1)))
    return ops


def _across(ops: list[Op]) -> list[Op]:
    """The same with y and z swapped, for holes that run along y."""
    return [(add, (b[0], b[2], b[1], b[3], b[5], b[4])) for add, b in ops]


def bracket(m: Mount) -> list[Op]:
    """Lies on its face, as it is printed: x across, y up when it stands, z toward the motor's back."""
    w, h = m.body_mm
    if m.straps:
        return _cradle(w, m.long_mm)
    low = max([h / 2] + [m.hole_mm / 2 + 2 - y for _, y in m.holes])
    mid = BASE + 1.5 + low
    top = mid + max([h / 2] + [y + m.hole_mm / 2 for _, y in m.holes]) + 3.5
    wide = max([w / 2 + 1] + [abs(x) + (m.hole_mm + m.slot_mm) / 2 + 3 for x, _ in m.holes])
    out, foot = wide + SIDE, wide + SIDE + EAR
    ops: list[Op] = [(True, (-foot, 0, 0, foot, BASE, DEEP)), (True, (-out, 0, 0, out, top, PLATE))]
    for s in (-1, 1):
        x0, x1 = sorted((s * wide, s * out))
        for k in range(STEPS):  # a sloping wall, in steps
            y0, y1 = (BASE + (top - BASE) * q / STEPS for q in (k, k + 1))
            ops.append((True, (x0, y0, 0, x1, y1, PLATE + (DEEP - PLATE) * (1 - k / STEPS))))
        for z in (DEEP * 0.3, DEEP - 7):
            ops += _across(_hole(s * (foot - EAR / 2), z, 0, BASE, SCREW))
    (cw, ch), (cx, cy) = m.cut_mm, m.cut_at
    if m.round:
        ops += _hole(cx, mid + cy, 0, PLATE, cw)
    else:
        ops.append((False, (cx - cw / 2, mid + cy - ch / 2, 0, cx + cw / 2, mid + cy + ch / 2, PLATE)))
    for x, y in m.holes:
        ops += _hole(x, mid + y, 0, PLATE, m.hole_mm, m.slot_mm)
    return ops


def _cradle(w: float, long: float) -> list[Op]:
    """A trough with cable ties around it, for a motor without screw holes. Here y runs along the motor and z is up."""
    a, wall, ln = w / 2 + 0.3, 3.0, min(long * 0.6, 44)
    foot = a + wall + 5 + EAR
    ops: list[Op] = [(True, (-foot, 0, 0, foot, ln, BASE))]
    for s in (-1, 1):
        x0, x1 = sorted((s * a, s * (a + wall)))
        ops.append((True, (x0, 0, BASE, x1, ln, BASE + 6)))
        for y in (8.0, ln - 8):
            t0, t1 = sorted((s * (a + wall), s * (a + wall + 2.4)))
            ops.append((False, (t0, y - 2.5, 0, t1, y + 2.5, BASE)))
            ops += _hole(s * (foot - EAR / 2), y, 0, BASE, SCREW)
    for y in (8.0, ln - 8):  # the tie runs under the foot
        ops.append((False, (-a - wall, y - 2.5, 0, a + wall, y + 2.5, 1.6)))
    return ops


def hinge() -> list[Op]:
    """Both halves side by side, flat on the bed. An M3 × 40 screw is the pin."""
    ops: list[Op] = []
    half, tall, gap, reach = 18.0, 8.0, 0.3, 30.0
    for at, spans in ((-20.0, ((-half, -half / 3 - gap), (half / 3 + gap, half))), (20.0, ((-half / 3 + gap, half / 3 - gap),))):
        s = -1 if at < 0 else 1
        ops.append((True, (*sorted((at + s * 6.5, at + s * reach))[:1], -half, 0, *sorted((at + s * 6.5, at + s * reach))[1:], half, 3)))
        for y0, y1 in spans:
            x0, x1 = sorted((at - s * tall / 2, at + s * 7))
            ops.append((True, (x0, y0, 0, x1, y1, 3)))
            ops.append((True, (at - tall / 2, y0, 0, at + tall / 2, y1, tall)))
        ops += _across(_hole(at, tall / 2, -half, half, 3.4))
        for y in (-half + 6, half - 6):
            ops += _hole(at + s * (reach - 8), y, 0, 3, SCREW)
    return ops


def stands(m: Mount) -> list[Op]:
    """The bracket on its foot, the way it is used, motor behind it."""
    return bracket(m) if m.straps else [(add, (b[2], b[0], b[1], b[5], b[3], b[4])) for add, b in bracket(m)]


def size(ops: list[Op]) -> tuple[float, float, float]:
    boxes = [b for add, b in ops if add]
    return tuple(max(b[k + 3] for b in boxes) - min(b[k] for b in boxes) for k in range(3))  # type: ignore[return-value]


def mass_g(ops: list[Op]) -> float:
    return PLA * volume(_mesh(ops))


def stress_mpa(m: Mount, kgcm: float) -> float:
    """Where the plate meets the foot, with the motor stalled and its whole force pulling the plate backward.
    The two side walls carry it alone."""
    moment = kgcm * STALL * 98.07  # N·mm
    return moment / (2 * SIDE * DEEP**2 / 6)


def of(p: Part) -> Mount | None:
    return p.s.mount if p.category in ("module", "load") else None
