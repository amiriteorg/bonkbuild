"""Drawings for the parts of a system: sensors, screens, pumps, motors and what feeds them.

Each function gets the part and draws it standing on z = 0, its length along x. Sizes come from the part's file.
What sits in the lid may stick out over the part's own height by the lid's thickness and a little more.
"""

from __future__ import annotations

from collections.abc import Callable
from math import pi

from ..case import LID
from ..schemas import Part
from . import elec as e
from .kit import Pen, circle, rect, ring


def _d(p: Part) -> tuple[float, float, float]:
    m = p.dimensions_mm
    return (m.l, m.w, m.h) if m else (20, 15, 5)


def _pcb(p: Part, color: str = "mask_black", t: float = 1.6, qt: bool = True) -> tuple[Pen, float, float, float]:
    """A breakout board: four holes, a row of pads, and the two I2C sockets most of them have."""
    ln, w, _ = _d(p)
    o = Pen()
    a, b = ln / 2 - 2.54, w / 2 - 2.54
    holes = [(sx * a, sy * b, 2.5, 4.2) for sx in (-1, 1) for sy in (-1, 1)]
    o.ext(rect(ln, w, 2.4), t, color, holes=[circle(d, x, y) for x, y, d, _ in holes])
    for x, y, d, c in holes:
        o.ext(circle(c), t + 0.06, "gold", (x, y, -0.03), [circle(d)])
    n = max(3, min(8, int((ln - 11) / 2.54)))
    pads = e.pins([((i - (n - 1) / 2) * 2.54, -w / 2 + 1.7) for i in range(n)])
    for x, y, d, c in pads:
        o.ext(circle(c), t + 0.06, "gold", (x, y, -0.03), [circle(d)])
    if qt and w > 15:
        o.put(e.sh(4), [[-ln / 2 + 1.2, 0, t, 0, 0, 90], [ln / 2 - 1.2, 0, t, 0, 0, -90]])
    return o, ln, w, t


def _sensor(chip: Callable[[], Pen], color: str = "mask_black", qt: bool = True) -> Callable[[Part], Pen]:
    def draw(p: Part) -> Pen:
        o, _, w, t = _pcb(p, color, qt=qt)
        o.put(chip(), (0, 1.5, t))
        o.put(e.small("0603"), [[-4.6, 5, t], [4.6, 5, t, 0, 0, 90]]).put(e.small("0402"), [[-4.6, 2.6, t], [4.6, 2.2, t], [0, w / 2 - 2.2, t]])
        return o.put(e.led(), (4.8, -1.8, t))

    return draw


def _can(w: float, h: float, t: float, hole: float = 0, m: str = "tin") -> Callable[[], Pen]:
    def draw() -> Pen:
        o = Pen().box(w, h, t, m, b=0.12, r=0.3)
        return o.cyl(hole, 0.03, "black", (0, 0, t)) if hole else o

    return draw


def _eye(w: float, h: float, t: float, *spots: float) -> Callable[[], Pen]:
    def draw() -> Pen:
        o = Pen().box(w, h, t, "chip", b=0.1)
        for x in spots:
            o.cyl(1.0, 0.03, "glass", (x, 0, t))
        return o

    return draw


def dust(p: Part) -> Pen:
    o, ln, w, t = _pcb(p, "mask_black", qt=False)
    o.box(38, 35, 11.6, "tin", (4, 0, t), b=0.5, r=0.8).box(0.05, 30, 9, "dark", (23.05, 0, t + 1.2))
    o.cyl(17, 0.3, "dark", (12, 5, t + 11.6)).cyl(6, 0.4, "black", (12, 5, t + 11.7))
    for i in range(5):
        o.box(12, 1.1, 0.2, "dark", (-6, -9 + i * 3, t + 11.6))
    return o.put(e.sh(4), (-ln / 2 + 1.2, 0, t, 0, 0, 90))


def ultrasonic(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, 1.6, "mask_blue", r=1)
    top = h + LID
    for x in (-13, 13):
        o.rev([[0, 1.6], [8, 1.6], [8, top + 1], [7.2, top + 1.6], [6.6, top + 0.6], [0, top + 0.6]], "tin", (x, 0, 0))
        o.cyl(13, 0.1, "dark", (x, 0, top + 0.6))
        for i in range(-3, 4):
            o.box(0.25, 12, 0.12, "alu", (x + i * 1.8, 0, top + 0.7)).box(12, 0.25, 0.12, "alu", (x, i * 1.8, top + 0.7))
    return o.put(e.header(5), (0, -w / 2 + 1.6, 1.6)).put(e.can(3.2, 6), (0, 5, 1.6))


def pir(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, 1.4, "mask_green", r=0.8).box(23.2, 23.2, h - 15, "nylon", (0, 0, 1.4), b=0.6)
    z, r = h - 13.6, 11.4
    dome = [[r * (1 - (k / 8) ** 2) ** 0.5, z + LID + 11 * k / 8] for k in range(9)]
    o.rev([[r, z - 3], *dome], "nylon")
    for k in (2, 4, 6):
        q = ring(6 + 6 * (6 - k) // 4, dome[k][0] * 0.99, 10 * k, z=dome[k][1])
        o.box(0.3, 1.8, 0.4, "clear", q)
    return o.box(3, 7.5, 5, "orange", (-ln / 2 + 2, 0, -5)).put(e.header(3, up=0, down=6), (0, -w / 2 + 1.5, 1.4))


def door(p: Part) -> Pen:
    o, half = (
        Pen(),
        Pen().box(28.6, 13, 8.6, "white", r=2, b=0.8).cyl(4.6, 0.2, "nylon", [[-9, 0, 8.6], [9, 0, 8.6]]).cyl(2.4, 0.3, "steel", [[-9, 0, 8.6], [9, 0, 8.6]]),
    )
    return o.put(half, [[0, 8, 0], [0, -8, 0]]).tube([[-14, 8, 4], [-22, 8.6, 2], [-32, 6, 1.2]], 2.4, "white")


def soil(p: Part) -> Pen:
    ln, w, _ = _d(p)
    tip = [[ln / 2, 0], [ln / 2 - 12, w / 2], [-ln / 2, w / 2], [-ln / 2, -w / 2], [ln / 2 - 12, -w / 2]]
    o = Pen().ext(tip, 1.6, "mask_black", b=0.2).box(0.5, w - 1, 0.05, "white", (-ln / 2 + 28, 0, 1.6))
    o.put(e.soic(4, 5, 8), (-ln / 2 + 18, 3, 1.6)).put(e.xh(3), (-ln / 2 + 4.5, 0, 1.6, 0, 0, -90))
    o.put(e.small("0603"), [[-ln / 2 + 13, y, 1.6] for y in (-7, -3, 1, 5)])
    return o.text("SOIL", 3.4, "white", (12, 0, 1.62))


def probe(p: Part) -> Pen:
    o = Pen().rev([[0, 0], [2.6, 0], [3, 0.6], [3, 30], [0, 30]], "steel", (15, 0, 3, 0, -90, 0))
    return o.cyl(5.2, 9, "black", (-15, 0, 3, 0, -90, 0), b=0.6).tube([[-23, 0, 3], [-34, 3, 2.4], [-48, -4, 2], [-60, 0, 2]], 4, "black")


def thermocouple(p: Part) -> Pen:
    pts = [[(9 + k * 0.33) * (1 if k % 2 else 1) * _c(k), (9 + k * 0.33) * _s(k), 1 + k * 0.02] for k in range(60)]
    return Pen().tube(pts, 1.5, "yellow").box(5, 0.8, 0.8, "steel", (-9, 0, 0.6))


def _c(k: int) -> float:
    from math import cos

    return cos(k * pi / 8)


def _s(k: int) -> float:
    from math import sin

    return sin(k * pi / 8)


def load_cell(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().ext(rect(ln, h), w, "alu", (0, w / 2, h / 2, 90, 0, 0), [circle(8, -5), circle(8, 5)], b=0.3)
    o.cyl(4.6, 0.1, "dark", [[s * x, 0, h] for s in (-1, 1) for x in (32, 17)])
    return o.box(17, w - 2, 0.6, "white", (0, 0, h)).tube([[-8, 5, h], [-20, 8, h - 3], [-42, 9, 2]], 1.8, "red")


def gps(p: Part) -> Pen:
    o, _, _, t = _pcb(p)
    return (
        o.box(10, 10, 2.2, "tin", (0, 1.4, t), b=0.15)
        .box(9.4, 9.4, 4, "ceramic", (0, 1.4, t + 2.2), b=0.3)
        .box(6.2, 6.2, 0.1, "tin", (0, 1.4, t + 6.2))
        .cyl(1.1, 0.4, "tin", (1, 2.2, t + 6.2))
    )


def push_button(p: Part) -> Pen:
    _, _, h = _d(p)
    o = Pen().cyl(15.8, h - 10, "black", (0, 0, 10), b=0.2)
    for k in range(int((h - 13) / 1.4)):
        o.cyl(16.1, 0.5, "satin", (0, 0, 11 + k * 1.4))
    o.cyl(12, 7, "black", (0, 0, 4)).box(0.8, 3, 5, "tin", [[-4, 0, 0], [4, 0, 0]])
    o.rev([[0, h + LID], [9, h + LID], [9, h + LID + 1.4], [8.2, h + LID + 2], [6.4, h + LID + 2], [6.4, h + LID + 1], [0, h + LID + 1]], "black")
    return o.cyl(12.4, 3.6, "red", (0, 0, h + LID + 0.6), b=0.6)


def knob(p: Part) -> Pen:
    _, _, h = _d(p)
    o = Pen().cyl(16.5, 7.5, "tin", (0, 0, h - 8), b=0.3).box(1, 3, 5, "tin", [[x, -9, h - 6] for x in (-5, 0, 5)]).cyl(7, LID + 5, "brass", (0, 0, h - 0.5))
    grip = Pen()
    grip.rev([[0, h + LID + 1], [8.4, h + LID + 1], [8, h + LID + 13], [7.2, h + LID + 14], [0, h + LID + 14]], "satin")
    for q in ring(20, 8.2, z=h + LID + 1.5):
        grip.box(0.8, 0.9, 11, "black", q)
    return o.put(grip).box(1, 6, 0.2, "white", (0, 4.6, h + LID + 14))


def keypad(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, h - 3.5, "satin", r=2, b=0.4)
    for i, row in enumerate(("123A", "456B", "789C", "*0#D")):
        for j, ch in enumerate(row):
            x, y = (j - 1.5) * 14.4, (1.5 - i) * 13.6
            m = "blue" if ch in "ABCD" else "red" if ch in "*#" else "grey"
            o.box(11, 10, LID + 6, m, (x, y, h - 3.5), r=1.6, b=0.8).text(ch, 4.6, "white", (x, y, h + LID + 2.52))
    return o


def joystick(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = (
        Pen()
        .box(ln, w, 1.6, "mask_black", r=2)
        .box(16, 16, 12, "satin", (0, 0, 1.6), b=0.6)
        .cyl(12, 4, "alu", [[-9.5, 0, 9, 0, 90, 0], [0, 9.5, 9, -90, 0, 0]])
    )
    o.cyl(6, h - 8, "black", (0, 0, 8))
    return o.rev([[0, h - 2], [7, h - 2], [11, h + LID], [12.6, h + LID + 2.4], [12, h + LID + 4.4], [9, h + LID + 4], [0, h + LID + 3.2]], "satin")


def oled(p: Part) -> Pen:
    o, ln, w, t = _pcb(p, "mask_blue", qt=False)
    _, _, h = _d(p)
    o.box(34.5, 23, h - t, "glass", (0, 1.4, t), b=0.2)
    z = h + 0.03
    for i, (a, b) in enumerate((("CO2", "612 ppm"), ("Air", "21.4 °C"), ("Humidity", "48 %"))):
        o.text(a, 2.5, "#7fd4ff", (-9.6, 7.4 - i * 5, z)).text(b, 2.8, "#e9f6ff", (6.4, 7.4 - i * 5, z))
    return o


def tft(p: Part) -> Pen:
    o, ln, w, t = _pcb(p, "mask_black", qt=False)
    _, _, h = _d(p)
    o.box(46, 33.6, h - t, "satin", (3, 0, t), r=0.6, b=0.2).box(41.6, 31.2, 0.05, "glass", (3, 0, h))
    z = h + 0.08
    o.box(41, 6.4, 0.03, "#1d4f8f", (3, 12, z)).text("BONKBUILD", 3, "white", (3, 12, z + 0.04))
    for i, (v, m) in enumerate(((22, "#ffbd2e"), (31, "#5ad19a"), (15, "#ff7a59"))):
        o.box(v, 4, 0.03, m, (-16 + v / 2, 4.6 - i * 7, z), r=1)
    return o


def piezo(p: Part) -> Pen:
    d, _, h = _d(p)
    return Pen().cyl(d, h, "black", b=0.4).cyl(2.2, 0.1, "dark", (0, 0, h)).text("+", 2.2, "white", (3.6, 0, h + 0.02))


def speaker(p: Part) -> Pen:
    ln, _, h = _d(p)
    r = ln / 2
    o = Pen().rev([[0, h - 22], [15, h - 22], [15, h - 12], [r - 6, h - 3], [r, h - 2], [r, h], [r - 4, h], [r - 7, h - 1.6], [11, h - 9], [0, h - 9]], "satin")
    o.rev([[0, h - 9], [11, h - 9], [9, h - 5.4], [0, h - 3.8]], "black").cyl(32, 8, "steel", (0, 0, 0), b=0.6)
    return o.ext(circle(ln), 1.2, "tin", (0, 0, h - 1.4), [circle(ln - 9)])


def jewel(p: Part) -> Pen:
    return _pixels(Pen().cyl(23, 1.4, "mask_black"), [[0, 0, 1.4], *ring(6, 7.6, z=1.4)])


def pixel_ring(p: Part) -> Pen:
    d, _, _ = _d(p)
    return _pixels(Pen().cyl(d, 1.4, "mask_black", hole=d - 13.2), ring(24, d / 2 - 3.3, z=1.4))


HUES = ("#ff4d6d", "#ff8a3d", "#ffd23d", "#7be05a", "#3dd6c3", "#4aa8ff", "#8f7bff", "#f06bd6")


def _pixels(o: Pen, at: list) -> Pen:
    o.box(5, 5, 1.5, "white", at, b=0.1)
    for i, q in enumerate(at):
        o.cyl(3.8, 0.05, HUES[i * len(HUES) // max(1, len(at)) % len(HUES)], [q[0], q[1], q[2] + 1.5])
    return o


def strip(p: Part) -> Pen:
    """5 m of it, on its reel."""
    o = Pen().cyl(170, 1.2, "white", (0, 0, 0), hole=30).cyl(60, 12.5, "white", (0, 0, 1.2), hole=30)
    o.cyl(150, 11.5, "clear", (0, 0, 1.3), hole=62)
    at = ring(56, 75.2, z=7)
    for i, q in enumerate(at):
        o.box(0.4, 5, 5, HUES[i % len(HUES)], [q[0], q[1], q[2] - 2.5, 0, 0, q[5]])
    return o


def relay(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, 1.6, "mask_black", r=1.5).box(15, 10.5, h - 1.6, "blue", (-3, 1, 1.6), b=0.4)
    o.text("RELAY", 1.8, "white", (-3, 1, h + 0.02))
    return o.put(e.screw_terminal(3, 3.5, "blue"), (ln / 2 - 4.5, 0, 1.6, 0, 0, 90)).put(e.led("red"), (-ln / 2 + 3, -w / 2 + 3, 1.6))


def lora(p: Part) -> Pen:
    o, _, _, t = _pcb(p, "mask_blue", qt=False)
    return o.box(16, 16, 0.8, "mask_green", (0, 1, t)).box(12.5, 11.5, 1.6, "tin", (0, 1.4, t + 0.8), b=0.2).text("RFM95W", 1.7, "dark", (0, 1.4, t + 2.42))


def _servo(m: str, trim: str) -> Callable[[Part], Pen]:
    def draw(p: Part) -> Pen:
        ln, w, h = _d(p)
        body = h * 0.76
        o = Pen().box(ln, w, body, m, b=0.5, r=0.6)
        ear = ln * 0.2
        o.ext(rect(ln + 2 * ear, w), 2.2, m, (0, 0, body * 0.7), [circle(2.2, s * (ln / 2 + ear * 0.55), 0) for s in (-1, 1)])
        x = ln / 2 - w / 2
        o.cyl(w * 0.98, h * 0.12, m, (x, 0, body), b=0.4).cyl(w * 0.32, h * 0.12, trim, (x, 0, body + h * 0.12))
        arm = [[w * 1.35, 1.6], [w * 1.35, -1.6], [0, -w * 0.3], [-w * 0.3, 0], [0, w * 0.3]]
        o.ext(arm, 1.8, "white", (x, 0, h - 2, 0, 0, 130), [circle(1, w * d) for d in (0.6, 0.85, 1.1)], b=0.2)
        for i, c in enumerate(("orange", "red", "dark")):
            o.tube(
                [[-ln / 2, (i - 1) * 1.2, 4], [-ln / 2 - 8, (i - 1) * 1.2, 2.4], [-ln / 2 - 22, 4 + (i - 1) * 1.2, 1], [-ln / 2 - 36, (i - 1) * 1.2, 0.8]],
                1.1,
                c,
            )
        return o

    return draw


def pump(p: Part) -> Pen:
    ln, d, _ = _d(p)
    r, o = d / 2, Pen()
    lie = (0, 0, r, 0, 90, 0)
    o.cyl(d - 3, ln * 0.55, "tin", (-ln / 2, 0, r, 0, 90, 0), b=1).cyl(9, 3, "tin", (-ln / 2 - 2, 0, r, 0, 90, 0))
    o.box(ln * 0.36, d + 5, d + 5, "satin", (ln * 0.22, 0, -2.5 + 2.5), r=2, b=1).cyl(d - 4, 3, "clear", (ln * 0.4, 0, r, 0, 90, 0), b=0.4)
    del lie
    for s in (-1, 1):
        o.tube([[ln * 0.24, s * 9, d + 3], [ln * 0.24, s * 10, d + 14], [ln * 0.3, s * 18, d + 24], [ln * 0.5, s * 30, d + 26]], 5, "clear")
    return o.cyl(3, 1.2, "brass", [[-ln / 2 - 1.2, s * 7, r, 0, 90, 0] for s in (-1, 1)])


def valve(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().cyl(20, ln, "nylon", (-ln / 2, 0, 12, 0, 90, 0), b=1, hole=14).box(34, 36, 20, "nylon", (0, 0, 2), r=5, b=1.5)
    for s in (-1, 1):
        for k in range(5):
            o.cyl(21.4, 1, "nylon", (s * (ln / 2 - 3 - k * 2.4), 0, 12, 0, 90, 0), hole=14)
    o.cyl(26, 5, "nylon", (0, 0, 22), b=0.6).cyl(24, h - 30, "satin", (0, 0, 27), b=1.4)
    return o.box(0.8, 6, 7, "tin", [[-4, 15, h - 12], [4, 15, h - 12]])


def lock(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln - 12, w, 1.6, "steel", (-6, 0, 0), r=2).box(ln - 14, w * 0.7, h - 1.6, "steel", (-7, 0, 1.6), b=0.8)
    o.cyl(3.4, 0.2, "dark", [[x, s * w * 0.42, 1.6] for x in (-24, 12) for s in (-1, 1)])
    o.ext([[12, 0], [0, 7], [-8, 7], [-8, -7], [0, -7]], 9, "steel", (ln / 2 - 12, 0, h / 2 - 4), b=0.4)
    return o.tube([[-ln / 2, 4, 8], [-ln / 2 - 12, 6, 4], [-ln / 2 - 26, 2, 1.4]], 2, "red").tube(
        [[-ln / 2, -4, 8], [-ln / 2 - 12, -6, 4], [-ln / 2 - 26, -2, 1.4]], 2, "black"
    )


def fan(p: Part) -> Pen:
    ln, w, h = _d(p)
    a = ln / 2 - 3
    o = Pen().ext(rect(ln, w, 2), h, "black", holes=[circle(ln - 2.4), *(circle(3, sx * a, sy * a) for sx in (-1, 1) for sy in (-1, 1))], b=0.3)
    for q in ring(7, ln * 0.29, z=1.2):
        o.box(ln * 0.3, 7, 0.8, "satin", [q[0], q[1], 1.6 + h * 0.2, 28, 0, q[5]])
    o.cyl(ln * 0.42, h - 1.2, "satin", (0, 0, 0.8), b=0.5).cyl(ln * 0.3, 0.1, "label", (0, 0, h - 0.4))
    return o.box(ln - 3, 1.4, 1, "black", [[0, 0, 0], [0, 0, 0, 0, 0, 90]])


def heating(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, h * 0.7, "white", r=2)
    for i in range(9):
        o.box(ln - 8, 0.5, 0.1, "grey", (0, (i - 4) * w * 0.095, h * 0.7))
    return o.tube([[-ln / 2, 3, 1], [-ln / 2 - 14, 5, 1], [-ln / 2 - 30, 2, 1]], 1.6, "red").tube(
        [[-ln / 2, -3, 1], [-ln / 2 - 14, -5, 1], [-ln / 2 - 30, -2, 1]], 1.6, "black"
    )


def tt_motor(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln * 0.55, w, h, "yellow", (-ln * 0.1, 0, 0), r=2, b=1).cyl(h, ln * 0.3, "tin", (ln * 0.18, 0, h / 2, 0, 90, 0), b=0.6)
    o.box(4, 12, h + 1, "white", (ln * 0.32, 0, -0.5)).cyl(5.4, w + 18, "white", (-ln * 0.25, (w + 18) / 2, h / 2, 90, 0, 0), b=0.3)
    return o.cyl(9, w + 1.4, "yellow", (-ln * 0.25, (w + 1.4) / 2, h / 2, 90, 0, 0))


def gearmotor(p: Part) -> Pen:
    ln, d, _ = _d(p)
    r, gear = d / 2, ln - 15 - 32
    o = Pen().cyl(d - 1.4, 31, "tin", (-ln / 2, 0, r, 0, 90, 0), b=1).cyl(d, gear, "alu", (-ln / 2 + 31, 0, r, 0, 90, 0), b=0.6)
    end = -ln / 2 + 31 + gear
    o.cyl(12, 6, "alu", (end, 0, r + 7, 0, 90, 0), b=0.4).cyl(6, 21, "steel", (end, 0, r + 7, 0, 90, 0), b=0.3)
    o.cyl(3, 0.3, "dark", [[end, q[0], r + q[1], 0, 90, 0] for q in ring(6, 15.5, 30)])
    return o.box(5, 1, 5, "tin", [[-ln / 2 - 2.5, s * 9, r - 2] for s in (-1, 1)]).cyl(10, 2.4, "tin", (-ln / 2 - 2.4, 0, r, 0, 90, 0))


def nema17(p: Part) -> Pen:
    """Stands on its back, shaft up."""
    a, _, h = _d(p)
    n = h - 24  # without the shaft
    face, o = rect(a, a, 4), Pen()
    o.ext(face, 9, "alu", b=0.4).ext(rect(a - 0.6, a - 0.6, 7), n - 18, "black", (0, 0, 9)).ext(face, 9, "alu", (0, 0, n - 9), b=0.4)
    o.cyl(22, 2, "alu", (0, 0, n)).cyl(5, 24, "steel", (0, 0, n), b=0.3)
    o.cyl(3, 0.2, "dark", [[sx * 15.5, sy * 15.5, n] for sx in (-1, 1) for sy in (-1, 1)])
    for i, c in enumerate(("red", "blue", "green", "black")):
        y = (i - 1.5) * 1.6
        o.tube([[-a / 2 + 1, y, 5], [-a / 2 - 5, y, 4], [-a / 2 - 14, y * 2, 1]], 1.3, c)
    return o


def actuator(p: Part) -> Pen:
    ln, w, h = _d(p)
    body = ln - 40
    x = -ln / 2 + 20
    o = Pen().box(body, 38, 34, "alu", (x + body / 2, 0, 2), r=4, b=1).cyl(20, 22, "steel", (x + body - 2, 0, 19, 0, 90, 0), b=0.5)
    o.box(56, 42, 40, "black", (x + 26, 0, 0), r=3, b=2).cyl(38, 74, "tin", (x + 6, 0, 54, 0, 90, 0), b=2).box(16, 38, 24, "black", (x + 8, 0, 34), r=3, b=1)
    o.ext(rect(22, 18, 8), 16, "steel", (x - 6, 8, 19, 90, 0, 0), [circle(6.4, -4)], b=0.5).ext(
        rect(22, 16, 7), 14, "steel", (x + body + 24, 7, 19, 90, 0, 0), [circle(6.4, 4)], b=0.5
    )
    del w, h
    return o


def lipo(p: Part) -> Pen:
    ln, w, h = _d(p)
    ma = f"{p.s.capacity_mah:.0f} mAh"
    cells = max(1, round(w / 18)) if h > 15 else 0
    if cells:  # round cells side by side
        o = Pen()
        d = min(h, w / cells)
        for i in range(cells):
            o.cyl(d, ln - 1, "wrap_blue", (-ln / 2, (i - (cells - 1) / 2) * d, d / 2, 0, 90, 0), b=0.6)
        o.box(ln * 0.5, w * 0.6, 0.1, "label", (0, 0, h))
    else:
        o = Pen().box(ln - 4, w, h, "tin", (-2, 0, 0), r=1.2, b=min(1.4, h * 0.25)).box(5, w - 2, h * 0.7, "wrap_yellow", (ln / 2 - 2.6, 0, h * 0.15), b=0.3)
    o.text(ma, min(5, w * 0.12), "dark", (0, w * 0.1, h + 0.12)).text("3.7 V", min(4, w * 0.09), "dark", (0, -w * 0.12, h + 0.12))
    return o


def jack(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = (
        Pen()
        .box(14, 9.4, 11, "black", (-ln / 2 + 7, 0, 0), b=0.4)
        .cyl(6.6, 0.4, "dark", (-ln / 2 - 0.3, 0, 6.4, 0, 90, 0))
        .cyl(2, 6, "tin", (-ln / 2, 0, 6.4, 0, 90, 0))
    )
    return o.put(e.screw_terminal(2, 5.0), (ln / 2 - 8, 0, 0, 0, 0, 90))


def feather(p: Part) -> Pen:
    ln, w, _ = _d(p)
    t, a, b = 1.6, ln / 2 - 2.6, w / 2 - 2.6
    pads = [(-ln / 2 + 7.6 + 2.54 * i, -w / 2 + 1.3) for i in range(16)] + [(-ln / 2 + 17.8 + 2.54 * i, w / 2 - 1.3) for i in range(12)]
    o = Pen().ext(rect(ln, w, 2.4), t, "mask_black", holes=[circle(2.5, sx * a, sy * b) for sx in (-1, 1) for sy in (-1, 1)])
    for x, y, d, c in e.pins(pads):
        o.ext(circle(c), t + 0.06, "gold", (x, y, -0.03), [circle(d)])
    o.put(e.usb_c(), (-ln / 2, 0, t, 0, 0, 90)).box(18, 13.6, 0.8, "black", (ln / 2 - 9.6, 0, t)).put(
        e.shield(13, 12.6, 2.2, ("ESP32-S3",), 1.5), (ln / 2 - 12.4, 0, t + 0.6)
    )
    o.put(e.xh(2), (-ln / 2 + 11, w / 2 - 4.4, t, 0, 0, 0)).put(e.sh(4), (ln / 2 - 25, 0.4, t, 0, 0, 90)).put(
        e.button(), [[-ln / 2 + 10, -4.6, t], [-ln / 2 + 16.5, 4, t]]
    )
    return o.put(e.qfn(4, 4), (-ln / 2 + 15, -2.6, t)).put(e.led("#ffbd2e"), (-ln / 2 + 4, 6.6, t)).box(2, 2, 0.8, "white", (-ln / 2 + 20, 5, t))


def qtpy(p: Part) -> Pen:
    ln, w, _ = _d(p)
    t = 1.2
    o = Pen().box(ln, w, t, "mask_black", r=1.8).put(e.usb_c(), (-ln / 2, 0, t, 0, 0, 90)).put(e.sh(4), (ln / 2 - 0.4, 0, t, 0, 0, -90))
    xy = [(-ln / 2 + 3 + 2.54 * i, s * (w / 2 - 1.2)) for i in range(7) for s in (-1, 1)]
    for x, y, d, c in e.pins(xy):
        o.ext(circle(c), t + 0.06, "gold", (x, y, -0.03), [circle(d)])
    return o.put(e.qfn(7, 7), (1.6, 0, t)).put(e.button(2.6, 2, 1.2), [[-3.4, 4.4, t], [-3.4, -4.4, t]]).box(1.8, 1.8, 0.7, "white", (6.4, 4.6, t))


def devkit(p: Part) -> Pen:
    ln, w, _ = _d(p)
    t = 10.1  # it stands on its pins
    o = Pen().box(ln, w, 1.6, "mask_black", (0, 0, t - 1.6), r=1).put(e.usb_c(), [[-ln / 2, 6, t, 0, 0, 90], [-ln / 2, -6, t, 0, 0, 90]])
    o.box(25.5, 18, 0.8, "black", (ln / 2 - 12.7, 0, t)).put(e.shield(18, 16.6, 2.4, ("ESP32-S3", "WROOM-1"), 1.8), (ln / 2 - 17, 0, t + 0.7))
    o.put(e.header(22, up=0, down=6), [[0, s * (w / 2 - 1.4), t - 4.1] for s in (-1, 1)])
    return o.put(e.button(), [[-ln / 2 + 13, 6, t], [-ln / 2 + 13, -6, t]]).put(e.qfn(4, 4), (-ln / 2 + 16, 0, t))


def _power(m: str = "mask_black", coil: float = 4.2, terminal: bool = False) -> Callable[[Part], Pen]:
    def draw(p: Part) -> Pen:
        ln, w, h = _d(p)
        t = 1.0 if h < 3 else 1.6
        o = Pen().box(ln, w, t, m, r=0.8)
        c = min(coil, w * 0.5, ln * 0.45)
        o.put(e.coil(c, c, "100"), (-ln * 0.12, 0, t)).put(e.qfn(min(3, w * 0.3), min(3, w * 0.3)), (ln * 0.2, w * 0.15, t))
        o.put(e.small("0805"), [[ln * 0.2, -w * 0.25, t], [-ln * 0.36, w * 0.22, t, 0, 0, 90]])
        for x, y, d, q in e.pins([(ln / 2 - 1.4, (i - 1) * 2.54) for i in range(3)]):
            if abs(y) < w / 2 - 0.8:
                o.ext(circle(q), t + 0.06, "gold", (x, y, -0.03), [circle(d)])
        return o.put(e.screw_terminal(2, 3.5), (ln / 2 - 4, 0, t, 0, 0, 90)) if terminal else o

    return draw


def _stage(m: str, chip: float, terminals: int) -> Callable[[Part], Pen]:
    def draw(p: Part) -> Pen:
        o, ln, w, t = _pcb(p, m, qt=False)
        o.put(e.soic(4, 5, 8) if chip < 5 else e.qfn(chip, chip), (-ln * 0.1, 0, t)).put(e.small("0805"), [[-ln * 0.32, 2, t, 0, 0, 90]])
        if terminals:
            o.put(e.screw_terminal(terminals, 3.5, "black"), (0, w / 2 - 4.4, t, 0, 0, 180))
        return o.put(e.can(5, 6), (ln * 0.32, -1, t)) if p.dimensions_mm.h > 5 else o

    return draw


def hub(p: Part) -> Pen:
    ln, w, _ = _d(p)
    t = 1.6
    o = (
        Pen()
        .box(ln, w, t, "mask_blue", r=2)
        .put(e.qfp(9.7, 1.2, 28, 0.65), (0, 4.4, t))
        .put(e.can(8, 9), (17, 4, t))
        .put(e.screw_terminal(2, 3.5, "blue"), (0, w / 2 - 3.6, t, 0, 0, 180))
    )
    for i in range(16):
        x = (i - 7.5) * 3.1 + (i // 4 - 1.5) * 1.6
        for j, m in enumerate(("yellow", "red", "black")):
            o.box(2.4, 2.4, 2.5, m, (x, -w / 2 + 2 + (2 - j) * 2.54, t)).box(0.64, 0.64, 8, "gold", (x, -w / 2 + 2 + (2 - j) * 2.54, t))
    return o


def own(p: Part) -> Pen:
    """Something the user brought. All we know is its size, and that is what we show."""
    ln, w, h = _d(p)
    o = Pen().box(ln, w, h, "#ffbd2e", r=min(ln, w) * 0.08, b=min(1, h / 5))
    return o.text("YOURS", min(ln * 0.16, w * 0.3), "black", (0, 0, h + 0.05))


def card_reader(p: Part) -> Pen:
    ln, w, _ = _d(p)
    o = Pen().box(ln, w, 1.6, "mask_blue", r=2)
    for k in range(4):  # the antenna is a flat coil on the board
        a, b = 62 - k * 3, w - 8 - k * 3
        o.ext(rect(a, b, 3), 1.66, "gold", (ln / 2 - 36, 0, -0.03), [rect(a - 1.4, b - 1.4, 2.4)])
    o.put(e.qfn(6, 6), (-ln / 2 + 26, 0, 1.6)).put(e.header(8, up=0, down=0.5), (-ln / 2 + 4, 0, 1.6, 0, 0, 90)).put(e.can(4, 2.2), (-ln / 2 + 14, 12, 1.6))
    return o.box(5, 2.4, 2.2, "black", [[-ln / 2 + 14, -10, 1.6], [-ln / 2 + 14, -15, 1.6]]).text("NFC", 8, "white", (ln / 2 - 36, 0, 1.64))


def finger(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, h - 8, "black", r=2, b=0.6).box(22, w, 8.4 + LID, "black", (ln / 2 - 14, 0, h - 8.4), r=1.5, b=0.4)
    o.box(18, 14, 0.4, "glass", (ln / 2 - 14, 0, h + LID)).box(16, 12, 0.05, "#7fd1ff", (ln / 2 - 14, 0, h + LID + 0.4))
    return o.tube([[-ln / 2, 0, 6], [-ln / 2 - 12, 3, 3], [-ln / 2 - 26, 0, 1.4]], 2.4, "white")


def infrared(p: Part) -> Pen:
    o, ln, w, t = _pcb(p, qt=False)
    bulb = Pen().box(5.6, 4.4, 5, "chip", b=0.4).cyl(4.2, 1.2, "glass", (0, 0, 4.6), b=0.5)
    return o.put(bulb, (2, 1.5, t)).put(e.xh(3), (-ln / 2 + 4, 0, t, 0, 0, -90)).box(6, 2.6, 1.6, "tin", (ln / 2 - 6, -4, t)).put(e.led("red"), (8, 5, t))


def remote(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, h, "satin", r=4, b=1)
    for i in range(7):
        for j in range(3):
            o.cyl(7, 1, "red" if (i, j) == (0, 0) else "grey", (ln / 2 - 12 - i * 10.4, (j - 1) * 11, h - 0.2), b=0.3)
    return o


def radar(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, 1.4, "mask_black", r=1).box(0.05, 0.05, 0.05, "gold")
    for x in (-8, -2.5, 3, 8.5):
        o.box(3.4, 3.4, 0.08, "gold", [[x, y, 1.4] for y in (-8, -2.6, 2.8, 8.2)])
    return o.put(e.qfn(5, 5), (12, 0, 1.4)).put(e.header(5, up=0, down=0), (0, -w / 2 + 1.4, h - 2.6))


def gas(p: Part) -> Pen:
    o, _, _, t = _pcb(p, "mask_blue", qt=False)
    _, _, h = _d(p)
    o.cyl(9.6, h - t - 1, "tin", (4, 0, t), b=0.6).cyl(6.6, 0.2, "dark", (4, 0, h - 1)).put(e.xh(4), (-13, 0, t, 0, 0, -90))
    return o.put(e.qfn(4, 4), (-5, 5, t))


def gas_big(p: Part) -> Pen:
    o, _, w, t = _pcb(p, "mask_blue", qt=False)
    _, _, h = _d(p)
    o.cyl(20, h - t - 0.6, "white", (3, 0, t), b=0.8).cyl(12, 0.4, "dark", (3, 0, h - 0.7)).put(e.xh(4), (-14, 0, t, 0, 0, -90))
    return o.text("CO", 4, "dark", (3, 7.6, h - 0.5)).box(5, 3, 2.2, "red", (-12, w / 2 - 5, t))


def ph_probe(p: Part) -> Pen:
    o, ln, _, t = _pcb(p, "mask_blue", qt=False)
    o.cyl(9.6, 12, "tin", (ln / 2 - 10, 0, 7, 0, 90, 0), b=0.4).put(e.xh(3), (-ln / 2 + 5, 0, t, 0, 0, -90)).put(e.soic(4, 5, 8), (-6, 3, t))
    o.tube([[ln / 2 + 2, 0, 7], [ln / 2 + 20, 0, 5], [ln / 2 + 28, -20, 3], [ln / 2 + 10, -34, 6]], 3, "black")
    return o.tube([[ln / 2 + 10, -34, 6], [-ln / 2 - 30, -34, 6]], 12, "clear").tube([[ln / 2 + 12, -34, 6], [ln / 2 - 12, -34, 6]], 13, "black")


def paper(p: Part) -> Pen:
    o, ln, w, t = _pcb(p, "mask_black", qt=False)
    _, _, h = _d(p)
    o.box(59, 29, h - t - 0.2, "satin", (0, 2.6, t), b=0.2).box(49, 24, 0.06, "label", (-1.5, 2.6, h - 0.2))
    z = h - 0.1
    for i, (a, b) in enumerate((("Air", "21.4 °C"), ("Humidity", "48 %"), ("Soil", "36 %"))):
        o.text(a, 4, "black", (-14, 10 - i * 7.4, z)).text(b, 4.4, "black", (9, 10 - i * 7.4, z))
    return o


def sense(p: Part) -> Pen:
    """The small board below, the one with the camera on top."""
    ln, w, h = _d(p)
    o = Pen().box(ln, w, 1.2, "mask_black", r=1.8).put(e.usb_c(), (-ln / 2, 0, 1.2, 0, 0, 90)).put(e.shield(12, 13, 2, ("ESP32-S3",), 1.4), (3, 0, 1.2))
    for x, y, d, c in e.pins([(-ln / 2 + 3 + 2.54 * i, s * (w / 2 - 1.2)) for i in range(7) for s in (-1, 1)]):
        o.ext(circle(c), 1.26, "gold", (x, y, -0.03), [circle(d)])
    o.box(ln - 4, 3, 3, "black", (0, 0, 3.6)).box(ln - 0.6, w - 0.6, 1.0, "mask_black", (0, 0, 6.6), r=1.8).box(12, 12, 1.6, "tin", (2, 0, 7.6))
    return o.box(8.5, 8.5, 2.4, "black", (0, 0, 9.2), b=0.3).cyl(7, h - 11.6, "black", (0, 0, 11.6), b=0.3).cyl(3.6, 0.2, "glass", (0, 0, h - 0.1))


def sun_panel(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(ln, w, h - 0.4, "black", r=2, b=0.3)
    nx, ny = max(2, round(ln / 38)), max(2, round(w / 34))
    a, b = (ln - 8) / nx, (w - 8) / ny
    for i in range(nx):
        for j in range(ny):
            x, y = (i - (nx - 1) / 2) * a, (j - (ny - 1) / 2) * b
            o.box(a - 1.4, b - 1.4, 0.3, "#1b2b52", (x, y, h - 0.4), r=2).box(0.4, b - 2, 0.05, "tin", [[x + d * a, y, h - 0.1] for d in (-0.25, 0, 0.25)])
    return o.tube([[-ln / 2 + 2, 0, 1], [-ln / 2 - 14, 4, 1.4], [-ln / 2 - 40, -3, 1.4]], 3, "red")


def sun_charger(p: Part) -> Pen:
    o, ln, w, t = _pcb(p, qt=False)
    _, _, h = _d(p)
    o.box(14, 9, h - t, "black", (-ln / 2 + 6, 7, t), b=0.4).cyl(6.4, 0.3, "dark", (-ln / 2 - 1.2, 7, t + 6, 0, 90, 0))
    o.put(e.usb_c(), (-ln / 2, -7, t, 0, 0, 90)).put(e.xh(2), [[ln / 2 - 4, 6, t, 0, 0, 90], [ln / 2 - 4, -6, t, 0, 0, 90]])
    return o.put(e.qfn(3, 3), (4, 0, t)).put(e.led("#ffbd2e"), (2, -9, t)).put(e.led(), (6, -9, t))


def plug(p: Part) -> Pen:
    ln, w, h = _d(p)
    o = Pen().box(16, w, h, "green", (-ln / 2 + 8, 0, 0), b=0.4).cyl(4, 0.3, "tin", [[-ln / 2 + 8, s * 3.6, h - 0.1] for s in (-1, 1)])
    return o.cyl(10, 11, "black", (-ln / 2 + 16, 0, h / 2, 0, 90, 0), b=0.4).cyl(5.5, 10, "tin", (-ln / 2 + 27, 0, h / 2, 0, 90, 0), b=0.3)


def lead(p: Part) -> Pen:
    ln, _, h = _d(p)
    o = Pen().cyl(h, 24, "black", [[-ln / 2, 0, h / 2, 0, 90, 0], [ln / 2 - 32, 0, h / 2, 0, 90, 0]], b=0.6)
    o.cyl(5.5, 9, "tin", (ln / 2 - 9, 0, h / 2, 0, 90, 0), b=0.3)
    return o.tube([[-ln / 2 + 24, 0, h / 2], [-10, 5, 2], [20, -5, 2], [ln / 2 - 32, 0, h / 2]], 3, "black")


LOOKS: dict[str, Callable[[Part], Pen]] = {
    "adafruit_sht41": _sensor(_can(1.6, 1.6, 0.6, 0.7, "chip")),
    "adafruit_bme280": _sensor(_can(2.5, 2.5, 0.95, 0.5)),
    "adafruit_scd41": _sensor(_can(10.1, 10.1, 6.0, 3.2)),
    "adafruit_sgp40": _sensor(_can(2.4, 2.4, 0.85, 0.9)),
    "adafruit_pmsa003i": dust,
    "adafruit_bh1750": _sensor(_eye(3.0, 1.6, 0.75, 0)),
    "adafruit_ltr390": _sensor(_eye(2, 2, 0.65, 0)),
    "adafruit_as7341": _sensor(_eye(3.1, 2, 1.0, -0.6, 0.7)),
    "adafruit_mpu6050": _sensor(lambda: e.qfn(4, 4)),
    "adafruit_vl53l0x": _sensor(_eye(4.4, 2.4, 1.0, -1.4, 1.4)),
    "adafruit_us100": ultrasonic, "adafruit_pir": pir, "adafruit_door_switch": door, "dfrobot_soil": soil, "adafruit_ds18b20": probe,
    "adafruit_nau7802": _sensor(lambda: e.soic(4, 10, 16)), "adafruit_load_cell_5kg": load_cell,
    "adafruit_mcp9600": _sensor(lambda: e.qfn(5, 5), qt=False), "adafruit_thermocouple_k": thermocouple,
    "adafruit_ina260": _sensor(lambda: e.soic(4.4, 5, 16)), "adafruit_gps_pa1010d": gps,
    "adafruit_button_16mm": push_button, "adafruit_knob_10k": knob, "adafruit_keypad_4x4": keypad, "adafruit_joystick": joystick,
    "adafruit_oled_13": oled, "adafruit_tft_20": tft, "adafruit_piezo": piezo, "adafruit_speaker_3in": speaker,
    "adafruit_max98357a": _stage("mask_black", 5, 0), "adafruit_pixel_shifter": _stage("mask_black", 3, 0),
    "adafruit_neopixel_jewel": jewel, "adafruit_neopixel_ring24": pixel_ring, "adafruit_neopixel_strip150": strip,
    "adafruit_mini_relay": relay, "adafruit_rfm95w": lora, "adafruit_pca9685": hub,
    "towerpro_sg92r": _servo("clear_blue", "white"), "towerpro_mg92b": _servo("satin", "brass"), "adafruit_standard_servo": _servo("black", "brass"),
    "feetech_fs5115m": _servo("black", "brass"),
    "feetech_fs5103r": _servo("black", "white"),
    "adafruit_pump_5v": pump, "adafruit_pump_12v": pump, "adafruit_valve_12v": valve, "adafruit_lock_12v": lock, "adafruit_fan_5v": fan,
    "adafruit_heating_pad": heating, "adafruit_tt_motor": tt_motor, "pololu_37d_30": gearmotor, "pololu_37d_70": gearmotor, "pololu_37d_131": gearmotor,
    "pololu_nema17": nema17, "adafruit_nema17_350": nema17,
    "adafruit_mosfet_driver": _stage("mask_black", 3, 0), "adafruit_drv8871": _stage("mask_black", 3, 2), "adafruit_drv8833": _stage("mask_blue", 5, 0),
    "pololu_g2_24v13": _stage("mask_green", 5, 0), "adafruit_a4988": _stage("mask_black", 5, 0),
    "adafruit_lipo_500": lipo, "adafruit_lipo_2500": lipo, "adafruit_liion_6600": lipo, "adafruit_dc_jack": jack,
    "adafruit_miniboost_5v": _power(), "pololu_u3v16f12": _power("mask_green", 3), "adafruit_mpm3610_5v": _power("mask_blue"),
        "pololu_d36v50f5": _power("mask_green", 9),
    "adafruit_pn532": card_reader, "adafruit_fingerprint": finger, "adafruit_ir_receiver": infrared, "adafruit_mini_remote": remote,
    "adafruit_mic_sph0645": _sensor(_can(3.5, 2.7, 1.0), qt=False), "dfrobot_radar_c4001": radar, "dfrobot_mics4514": gas, "dfrobot_co_sensor": gas_big,
    "dfrobot_ph": ph_probe, "adafruit_epaper_213": paper, "seeed_xiao_s3_sense": sense,
    "adafruit_bq24074": sun_charger, "adafruit_plug_terminal": plug, "adafruit_solar_adapter": lead,
    "adafruit_feather_s3": feather, "adafruit_qtpy_s3": qtpy, "espressif_devkitc_s3": devkit,
}  # fmt: skip


def draw(p: Part) -> Pen | None:
    if p.id.startswith("own_"):
        return own(p)
    if p.category == "panel":
        return sun_panel(p)
    if p.id.startswith("glideforce_"):
        return actuator(p)
    return LOOKS[p.id](p) if p.id in LOOKS else None
