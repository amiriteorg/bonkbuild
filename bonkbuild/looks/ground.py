"""What drives and what grips: chassis, gearmotors, cells, the SO-101 arm."""

from __future__ import annotations

from math import cos, hypot, pi, sin

from ..schemas import Part
from .kit import Matrix, Pen, arc, circle, euler, mul, on, rect, ring, rpy, turned

# ------------------------------------------------------------------- Pololu Romi. x forward, y left, z = 0 on the floor.
# Positions measured in Pololu's CAD file; the model itself is drawn here, because that file has no licence to share it.

ROMI_R, ROMI_SIDE = 81.6, 72.4


def _romi_outline(grow: float = 0) -> list:
    """The round plate with a notch for each wheel."""
    out: list = []
    a = 26.5
    for s in (0, 180):
        out += arc(ROMI_R + grow, s - 90 + a, s + 90 - a, steps=36)
        for x, y in ((36.5, ROMI_SIDE), (36.5, 60.0), (-36.5, 60.0), (-36.5, ROMI_SIDE)):
            out.append(list(turned(x, y, s)))
    return out


def _romi_holes() -> list:
    """The plate's grid: rows of round holes and short slots, kept off the battery box, the motors and the casters."""
    out: list = []
    for r, n in ((77.4, 64), (71.4, 58), (64.8, 52), (58.4, 44)):
        for x, y, *_ in ring(n, r, 180 / n):
            if abs(y) < 58 and (x > 24 or x < -51) and hypot(abs(x) - 62, y) > 16:
                out.append(circle(3.1, x, y))
    for x0, s in ((29.0, 1), (-55.5, -1)):
        for j in range(3):
            for i in range(-6, 7):
                x, y = x0 + s * 7.6 * j, i * 7.6 + (3.8 if j % 2 else 0)
                if hypot(x, y) < 54 and hypot(abs(x) - 62, y) > 17 and abs(y) < 50:
                    out.append(rect(2.6, 6.0, 1.25, x, y, steps=3) if (i + j) % 2 else circle(3.1, x, y))
    return out


def romi() -> Pen:
    p = Pen()
    p.ext(_romi_outline(), 2.0, "pa_black", (0, 0, 23.0), _romi_holes())
    slots = [rect(4.4, 38, 2.1, x, y, steps=4) for x in (-38.5, -13.5, 11.5) for y in (-24, 24)]
    dots = [circle(2.6, x, y) for x in (-32, -26, -20, -7, -1, 5) for y in (-48, -36, -24, -12, 0, 12, 24, 36, 48)] + [
        circle(3.1, x, y) for x in (-43, 16) for y in (-52, 0, 52)
    ]
    p.ext(rect(65, 112.2, 1.5, -13.5, 0), 1.6, "pa_black", (0, 0, 33.4), slots + dots)
    for x, y, w, h in ((-45.2, 0, 1.6, 112.2), (18.2, 0, 1.6, 112.2), (-13.5, 55.3, 65, 1.6), (-13.5, -55.3, 65, 1.6)):
        p.box(w, h, 17.9, "pa_black", (x, y, 15.5))
    p.box(63, 109, 1.8, "satin", (-13.5, 0, 15.6), r=1).box(1.4, 109, 14, "pa_black", [[-13.5 + 15 * i, 0, 17.4] for i in (-0.5, 0.5)])
    for s in (1, -1):  # the clips that hold each motor
        for x in (12.2, -12.2):
            p.box(3.2, 7.0, 39, "pa_black", (x, s * 57.0, 25), b=0.4).box(4.6, 5.0, 2.4, "pa_black", (x * 0.93, s * 57.0, 64), b=0.5).box(
                3.2, 5.0, 16, "pa_black", (x, s * 42.0, 25), b=0.4
            )
        p.box(27.6, 27, 2.4, "pa_black", (0, s * 49, 25))
        p.put(wheel(), (0, s * 68.9, 35, 90, 0, 0))
    ball = Pen().rev([[0, -12.7], [4.9, -11.7], [9.0, -9.0], [11.7, -4.9], [12.7, 0], [11.7, 4.9], [9.0, 9.0], [0, 12.7]], "satin")
    for s in (1, -1):
        p.put(ball, (s * 62, 0, 12.7)).rev([[14.4, 14], [17, 14], [17, 25.4], [14.4, 25.4]], "pa_black", (s * 62, 0, 0)).box(
            6, 33, 3, "pa_black", (s * 62, 0, 24.6), b=0.5
        )
    return p


def wheel(d: float = 70.0, w: float = 8.0) -> Pen:
    """Along its own z axis, centred."""
    p, r = Pen(), d / 2
    p.rev([[r - 4.0, -w / 2 + 0.6], [r - 0.4, -w / 2], [r, -w / 2 + 0.5], [r, w / 2 - 0.5], [r - 0.4, w / 2], [r - 4.0, w / 2 - 0.6]], "tread")
    p.box(0.5, 1.1, w - 1.4, "rubber", ring(60, r, z=-w / 2 + 0.7))
    p.rev([[r - 6.4, -w / 2 + 0.4], [r - 3.9, -w / 2 + 0.4], [r - 3.9, w / 2 - 0.4], [r - 6.4, w / 2 - 0.4], [r - 5.4, 0]], "pla_white")
    spoke = [[4, -2.6], [r - 5.6, -4.6], [r - 5.6, -1.9], [12, -0.9], [12, 0.9], [r - 5.6, 1.9], [r - 5.6, 4.6], [4, 2.6]]
    p.ext(spoke, 3.0, "pla_white", ring(5, 0, 18, z=-1.5), b=0.3).cyl(12, w - 0.6, "pla_white", (0, 0, -w / 2 + 0.3), b=0.4, hole=3.2)
    return p


ROMI_AXIS = 19.0  # the motor's own shaft above the wheel's


def plastic_gearmotor(side: int) -> Pen:
    """Pololu's 120:1 mini plastic gearmotor, upright as in the Romi: gears below, the motor on top with its tail shaft towards the middle
    of the robot. `side` is the way its output points. Origin on the output shaft, in the middle of the housing."""
    p = Pen()
    p.box(19.8, 23.0, 36.5, "pla_white", (0, side * 2.0, -7.5), r=1.2, b=0.6).box(18.6, 4.4, 17.0, "pla_white", (0, -side * 11.4, 11.0), r=1.0, b=0.5)
    p.cyl(7.0, 2.2, "pla_white", (0, side * 13.4, 0, -90 * side, 0, 0)).cyl(3.0, 12.0, "pla_white", (0, side * 13.4, 0, -90 * side, 0, 0))
    back = (90 * side, 0, 0)  # away from the wheel
    can = arc(9.9, -38, 38) + arc(9.9, 142, 218)
    p.ext([[x * 0.86, y * 0.86] for x, y in can], 0.8, "brass", (0, -side * 13.4, ROMI_AXIS, *back)).cyl(
        5.0, 1.4, "brass", (0, -side * 13.6, ROMI_AXIS, *back)
    ).cyl(1.5, 5.6, "steel", (0, -side * 13.6, ROMI_AXIS, *back))
    return p.box(2.4, 3.2, 0.5, "copper", [[s * 6.6, -side * 15.0, ROMI_AXIS - 0.3] for s in (1, -1)])


def micro_gearmotor(part: Part, side: int) -> Pen:
    """A micro metal gearmotor along y, the shaft towards side * y. Origin at the middle of its body."""
    p, out = Pen(), Pen()
    d = part.dimensions_mm
    can = [q for q in arc(6.0, -56, 56)] + [q for q in arc(6.0, 124, 236)]
    long = (d.l if d else 25) - 9.4
    out.ext([[x, y] for x, y in can], long, "alu", (0, 0, -long + 3.2), b=0.3)
    out.box(10, 12, 0.8, "brass", [[0, 0, 3.2], [0, 0, 7.4], [0, 0, 11.8]]).cyl(2.0, 8.0, "steel", [[3.6, 4.6, 3.6], [-3.6, -4.6, 3.6]])
    out.cyl(7.0, 1.6, "brass", (0, 1.0, 4.2)).cyl(4.6, 1.8, "steel", (1.6, -2.6, 5.8)).cyl(8.4, 1.6, "brass", (0, 0, 9.6)).cyl(4.0, 0.8, "brass", (0, 0, 12.6))
    out.ext([[1.5 * cos(t * pi / 12), min(1.0, 1.5 * sin(t * pi / 12))] for t in range(24)], 9.5, "steel", (0, 0, 12.6)).box(
        1.6, 0.4, 2.0, "gold", [[2.6, 0, -long + 1.4], [-2.6, 0, -long + 1.4]]
    ).cyl(5, 1.0, "white", (0, 0, -long + 2.4))
    return p.put(out, (0, -side * 3.2, 0, -90 * side, 0, 0))


def zumo(part: Part) -> Pen:
    """Pololu's Zumo: a black tub between two rubber tracks. z = 0 on the floor."""
    p, t = Pen(), part.s.track_mm / 2
    r = part.s.effective_radius_mm + 2.0
    l = part.dimensions_mm.l if part.dimensions_mm else 86  # noqa: E741
    k = l / 2 - r
    for s in (1, -1):
        belt = arc(r, -90, 90, k) + arc(r, 90, 270, -k)
        p.ext(belt, 12.5, "rubber", (0, s * t + 6.25, r, 90, 0, 0), [arc(r - 2.2, -90, 90, k) + arc(r - 2.2, 90, 270, -k)])
        n = int((4 * k + 2 * pi * r) / 7.2)
        pads = []
        for i in range(n):
            d = i * (4 * k + 2 * pi * r) / n
            if d < 2 * k:
                pads.append([-k + d, s * t, 0.3, 0, 0, 0])
            elif d < 2 * k + pi * r:
                a = (d - 2 * k) / r - pi / 2
                pads.append([k + r * cos(a), s * t, r + r * sin(a), 0, -90 - a * 180 / pi, 0])
            elif d < 4 * k + pi * r:
                pads.append([k - (d - 2 * k - pi * r), s * t, 2 * r - 0.3, 0, 0, 0])
            else:
                a = (d - 4 * k - pi * r) / r + pi / 2
                pads.append([-k + r * cos(a), s * t, r + r * sin(a), 0, -90 - a * 180 / pi, 0])
        p.box(3.0, 12.5, 1.1, "tread", [[*q[:2], q[2] - 0.55, *q[3:]] for q in pads])
        for x in (k, -k):
            w = (
                Pen()
                .cyl(2 * (r - 2.4), 9.0, "satin", (0, 0, -4.5), b=0.6, hole=2 * (r - 5.4))
                .cyl(9, 9.4, "satin", (0, 0, -4.7), hole=3)
                .box(r - 6, 2.6, 5, "satin", ring(6, r / 2, z=-2.5))
            )
            p.put(w, (x, s * t, r, 90, 0, 0))
    wide = 2 * t - 15
    p.box(l - 8, wide, 2.2, "satin", (0, 0, 7.4), r=2).box(l - 8, 2.0, 19, "satin", [[0, wide / 2 - 1, 8], [0, -wide / 2 + 1, 8]]).box(
        2.0, wide, 19, "satin", [[l / 2 - 5, 0, 8], [-l / 2 + 5, 0, 8]]
    )
    return p


def acrylic(w: float, h: float) -> Pen:
    return Pen().ext(
        rect(w, h, 3),
        2.0,
        "acrylic",
        (0, 0, -1),
        [circle(3.2, x, y) for x in (-w / 2 + 6, -w / 6, w / 6, w / 2 - 6) for y in (-h / 2 + 6, 0, h / 2 - 6)],
        b=0.1,
    )


def cell(part: Part) -> Pen:
    """An AA cell along y, the plus end towards +y."""
    d = part.dimensions_mm
    h, r = (max(d.l, d.w), min(d.l, d.w) / 2) if d else (50.5, 7.25)
    p = Pen()
    p.rev([[0, 0], [r - 0.6, 0], [r, 0.5], [r, h * 0.26], [0, h * 0.26]], "wrap_black").rev(
        [[r - 1, h * 0.26], [r, h * 0.26], [r, h - 2.4], [r - 0.8, h - 1.4], [0, h - 1.4]], "#3F7F3A"
    ).rev([[0, h - 1.4], [2.7, h - 1.4], [2.7, h - 0.2], [2.4, h], [0, h]], "steel")
    return Pen().put(p, (0, -h / 2, 0, -90, 0, 0))


# --------------------------------------------------------------------------- the SO-101 arm
# Joint places from SO-ARM100's so101_new_calib.urdf: mm, then roll, pitch, yaw in degrees about fixed axes.

ARM_BASE = (-38.8, 0.0, 2.4)  # puts the pan axis over x = 0 and the feet on z = 0
JOINTS = [
    ("shoulder", (38.8353, 0, 62.4), (180, 0, -180)), ("upper_arm", (-30.3992, -18.2778, -54.2), (-90, -90, 0)), ("lower_arm", (-112.57, -28, 0), (0, 0, 90)),
    ("wrist", (-134.9, 5.2, 0), (0, 0, -90)), ("gripper", (0, -61.1, 18.1), (90, 2.789, 180)), ("jaw", (20.2, 18.8, -23.4), (90, 0, 0)),
]  # fmt: skip
SERVOS = {
    "base": ((26.3353, 0, 43.7), (0, 0, 0), "servo"),
    "shoulder": ((-30.3992, 0.422, -41.7), (90, 90, 0), "servo"),
    "upper_arm": ((-112.57, -15.5, 18.7), (-180, 0, -90), "servo"),
    "lower_arm": ((-122.4, 5.2, 18.7), (-180, 0, -180), "servo"),
    "wrist": ((0, -42.4, 30.6), (90, 90, 0), "servo_plain"),
    "gripper": ((7.7, 0.1, -23.4), (-90, 0, 0), "servo"),
}
TIP = (-7.9, -0.2, -98.1)  # where the jaws meet, on the gripper
REACHING = {"upper_arm": -8.0, "lower_arm": -14.0, "wrist": 40.0, "jaw": 25.0}  # degrees: how the arm is shown


def arm_links(pose: dict[str, float] | None = None) -> dict[str, tuple[list[float], Matrix]]:
    pose = REACHING if pose is None else pose
    at, turn = list(ARM_BASE), rpy(0, 0, 0)
    out = {"base": (at, turn)}
    for name, xyz, turns in JOINTS:
        at = [a + b for a, b in zip(at, on(turn, xyz), strict=True)]
        turn = mul(mul(turn, rpy(*turns)), rpy(0, 0, pose.get(name, 0.0)))
        out[name] = (at, turn)
    return out


def arm_place(link: str, xyz: tuple, turns: tuple = (0, 0, 0), pose: dict[str, float] | None = None) -> list[float]:
    at, turn = arm_links(pose)[link]
    return [a + b for a, b in zip(at, on(turn, xyz), strict=True)] + euler(mul(turn, rpy(*turns)))
