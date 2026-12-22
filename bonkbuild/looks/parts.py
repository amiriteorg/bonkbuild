"""Circuit boards and sensors. Origin: middle of the part's box in plan, the lowest point at z = 0.

Outlines, holes and pin positions come from the makers' drawings and pin tables, the rest is read off product photos.
"""

from __future__ import annotations

from collections.abc import Callable

from ..schemas import Part
from . import elec as e
from .kit import Pen, circle, rect, ring, rounded
from .wires import curve

PCB = 1.0


def _scatter(p: Pen, z: float, *spots: tuple) -> Pen:
    """Small parts: (x, y, turn[, kind])."""
    for kind, make in (("0402", e.small), ("r", e.resistor), ("0603", e.small), ("0805", e.small)):
        at = [[s[0], s[1], z, 0, 0, s[2]] for s in spots if (s[3] if len(s) > 3 else "0402") == kind]
        if at:
            p.put(make("0402" if kind == "r" else kind), at)
    return p


def micoair743(part: Part) -> Pen:
    """MicoAir743 V2 AIO. Drawn as in the maker's top photo, then turned so the arrow corner looks along x = -y."""
    p, z = Pen(), 0.0
    notch = [circle(1.2, x, s * 18.0) for x in (-9.2, -5.4, -1.7) for s in (1,)] + [circle(1.2, x, -18.0) for x in (1.9, 5.7, 9.3)]
    notch += [circle(1.2, -18.0, y) for y in (9.4, 5.7, 1.9)] + [circle(1.2, 18.0, y) for y in (-1.7, -5.4, -9.1)]
    holes = e.rings4(12.75, 3.9, 5.2)
    p.ext(rect(36, 36, 4.2), 1.2, "mask_black", (0, 0, -1.2), [circle(d, x, y) for x, y, d, _ in holes])
    for x, y, d, c in holes:
        p.ext(circle(c), 1.28, "gold", (x, y, -1.24), [circle(d)])
    pad = Pen().ext(rect(2.7, 1.9, 0.2), 1.3, "gold", (0, -0.9, -1.25), [circle(1.3)])
    motors = [[x, 18.0, 0] for x in (-9.2, -5.4, -1.7)] + [[-18.0, y, 0, 0, 0, 90] for y in (9.4, 5.7, 1.9)]
    motors += [[18.0, y, 0, 0, 0, -90] for y in (-1.7, -5.4, -9.1)] + [[x, -18.0, 0, 0, 0, 180] for x in (1.9, 5.7, 9.3)]
    p.put(pad, motors)
    p.put(Pen().ext(rect(4.2, 2.9, 0.2), 1.3, "gold", (0, 0.9, -1.25), [circle(1.7, 0, -1.4)]), [[-8.6, -17.2, 0], [-3.4, -17.2, 0]])
    fet = Pen().put(e.qfn(3.1, 3.3, 0.85, False)).box(0.5, 0.35, 0.05, "tin", [[(i - 1.5) * 0.65, -1.75, 0] for i in range(4)])
    p.put(
        fet,
        [
            [-9.2, 14.7, z],
            [-5.4, 14.7, z],
            [-1.7, 14.7, z],
            [1.9, -14.7, z, 0, 0, 180],
            [5.7, -14.7, z, 0, 0, 180],
            [9.3, -14.7, z, 0, 0, 180],
            [-14.7, 9.4, z, 0, 0, 90],
            [-14.7, 5.7, z, 0, 0, 90],
            [-14.7, 1.9, z, 0, 0, 90],
            [14.7, -1.7, z, 0, 0, -90],
            [14.7, -5.4, z, 0, 0, -90],
            [14.7, -9.1, z, 0, 0, -90],
        ],
    )
    p.box(8.8, 8.8, 0.9, "chip", (0, 0, z), r=0.3, b=0.06).text("STM32H743", 1.1, "grey", (0, 0.6, z + 0.92)).text("VIH6", 1.0, "grey", (0, -1.2, z + 0.92))
    p.box(11.6, 5.7, 1.5, "tin", (-1.5, 8.2, z), r=0.3, b=0.15).box(10.2, 0.25, 0.05, "steel", (-1.5, 10.2, z + 1.5))
    p.put(e.sh(6), [[6.2, 18.0, z], [18.0, 6.0, z, 0, 0, -90]])
    p.put(e.usb_c(), (-18.0, -5.6, z, 0, 0, 90))
    p.put(e.coil(4.3, 2.8, "6R8"), [[9.2, -1.7, z], [-8.1, -7.7, z]])
    p.put(e.shunt(7.0, 4.1), (-5.8, -13.0, z))
    p.put(e.qfn(3.0), (9.9, 10.3, z, 0, 0, 45)).put(e.qfn(3.6, 4.6, 0.8), (7.8, 6.0, z, 0, 0, -45))
    p.box(1.9, 2.5, 0.9, "tin", (6.4, 10.4, z), r=0.4).cyl(0.3, 0.02, "dark", (6.4, 10.9, z + 0.9))
    p.put(e.button(2.4, 3.2, 1.6), (-9.9, 8.3, z)).put(e.led(), (-9.9, 3.9, z))
    p.box(1.4, 3.6, 0.8, "tin", (-5.8, 1.8, z), r=0.6, b=0.1)
    p.put(e.soic(4.0, 3.2, 8, 1.0, 0.65), [[-8.1, -2.6, z], [9.5, -5.9, z]])
    p.put(Pen().box(2.6, 1.7, 1.0, "black", b=0.1).box(3.5, 1.2, 0.3, "tin"), [[1.2, -5.9, z], [1.2, -7.9, z]])
    caps = [(x, 11.9, 90, "0805") for x in (-9.2, -5.4, -1.7)] + [(x, -11.9, 90, "0805") for x in (1.9, 5.7, 9.3)]
    caps += [(-12.0, y, 0, "0805") for y in (9.4, 5.7, 1.9)] + [(12.0, y, 0, "0805") for y in (-8.0,)] + [(12.6, 1.9, 0, "0603"), (11.6, 4.0, 90, "0603")]
    caps += [(-3.6, -6.6, 90, "0603"), (-3.6, -8.6, 90, "0603"), (5.6, -8.0, 0), (5.6, -9.2, 0), (5.6, -6.8, 0), (7.2, -7.8, 90, "r"), (8.4, -9.4, 90, "r")]
    caps += [
        (-6.0, 5.2, 0, "r"),
        (-7.6, 4.8, 90),
        (-7.6, 6.4, 90),
        (6.1, -0.6, 90),
        (6.1, 1.4, 90, "r"),
        (4.0, 4.9, 0),
        (2.4, 5.0, 0, "r"),
        (-11.4, -2.4, 90),
        (-10.8, -10.6, 0),
    ]
    _scatter(p, z, *caps)
    silk = "label"
    p.text("3", 1.8, silk, (-12.0, 16.2, 0.01)).text("2", 1.8, silk, (-16.4, 12.0, 0.01)).text("1", 1.8, silk, (16.6, -12.2, 0.01)).text(
        "4", 1.8, silk, (12.0, -16.3, 0.01)
    )
    p.text("GPS", 1.0, silk, (0.9, 15.6, 0.01, 0, 0, 90)).text("BOOT", 1.0, silk, (-9.9, 6.0, 0.01)).text("+", 1.6, silk, (-0.8, -16.4, 0.01)).text(
        "−", 1.6, silk, (-11.3, -16.4, 0.01)
    )
    p.ext([[15.9, 16.0], [12.9, 15.9], [15.8, 13.0], [14.9, 15.0]], 0.02, silk, (0, 0, 0))
    # below: two more plugs, a memory chip and the drivers
    under = (
        Pen()
        .put(e.sh(6), (-4.0, 18.0, 0))
        .put(e.sh(4), (18.0, 5.0, 0, 0, 0, -90))
        .put(e.qfn(4.0), [[-6, -6, 0], [6, -6, 0], [-6, 6, 0]])
        .put(e.soic(6.0, 4.9, 8), (4, 5, 0))
    )
    p.put(_scatter(under, 0, (0, 0, 0), (2, -2, 90), (-2, -3, 0), (0, -8, 90, "0603"), (9, -10, 0, "0603"), (-9, 1, 90)), (0, 0, -1.2, 180, 0, 0))
    return Pen().put(p, (0, 0, 4.2, 0, 0, -90))


def whoop_board(part: Part) -> Pen:
    """BETAFPV's 1S boards, 31 mm across with the holes close to the corners. Laid out from the usual whoop board, not from a drawing."""
    p, z = Pen(), 0.0
    ears = e.rings4(12.75, 3.6, 4.6)
    p.ext(rect(30.6, 30.6, 2.55), PCB, "mask_black", (0, 0, -PCB), [circle(d, x, y) for x, y, d, _ in ears])
    for x, y, d, c in ears:
        p.ext(circle(c), PCB + 0.06, "gold", (x, y, -PCB - 0.03), [circle(d)])
    p.put(e.qfp(9.0, 1.2, 12, 0.6), (0, 1, z, 0, 0, 45)).put(e.qfn(3.0), [[7, 6, z], [-7.5, 5, z]]).put(e.qfn(4.0), (-6.5, -5.5, z))
    p.put(e.qfn(3.0, 3.0, 0.8, False), [[x, y, z] for x, y in ((-12.4, 5), (-12.4, -5), (12.4, 5), (12.4, -5), (-5, 12.4), (5, 12.4), (-5, -12.4), (5, -12.4))])
    p.put(e.usb_c(), (15.3, 0, z, 0, 0, -90)).put(e.coil(3.0, 1.6, "2R2"), (6.5, -6.5, z)).put(e.button(2.4, 2.4, 1.4), (0, 9.2, z))
    p.box(3.0, 1.0, 0.8, "ceramic", (0, -9.5, z)).box(1.1, 0.9, 0.1, "gold", [[x, -13.4, z] for x in (-1.4, 0, 1.4)])
    _scatter(
        p, z, (-3, -8, 0), (-1, -8, 90), (9, 2, 90), (9, -2, 90), (-9, 0, 90, "0603"), (3, 9, 0), (-4, 8, 90), (4, -9, 0, "0603"), (-10, 9, 0), (10, 9.5, 0)
    )
    p.put(Pen().put(e.sh_plug(3), (0, 0, 0)), [[-15.3, 0, -3.4, 0, 0, 90]])
    return Pen().put(p, (0, 0, 3.0))


def f405_wing(part: Part) -> Pen:
    """SpeedyBee's F405 Wing Mini: three boards in a stack, plugs on the long sides."""
    p = Pen()
    w, h = 37, 26
    p.box(w, h, 1.6, "mask_black", (0, 0, 0), r=1.5).box(w, h, 1.2, "mask_black", (0, 0, 5.6), r=1.5).box(w - 6, h - 5, 1.0, "mask_black", (0, 0, 10.2), r=1.5)
    p.cyl(3.2, 4.0, "brass", [[x * 15.6, y * 10.3, 1.6] for x in (1, -1) for y in (1, -1)])
    p.put(e.header(9, 2, up=3.0, down=1.0), (0, 9.4, 6.8)).put(e.sh(6), [[-9, -13, 6.8, 0, 0, 180], [2, -13, 6.8, 0, 0, 180]]).put(
        e.sh(4), (11, -13, 6.8, 0, 0, 180)
    )
    p.put(e.qfp(9, 1.2, 12, 0.6), (-6, 0, 11.2)).put(e.usb_c(), (15.5, 0, 6.8, 0, 0, -90)).put(e.shield(8, 6.4, 1.2, ("WIFI",), 1.2), (8, 0, 11.2))
    p.put(e.shunt(6.3, 3.1, "R0002"), (-12, 0, 1.6)).box(5, 4, 1.8, "gold", [[-18, 6, 0], [-18, -6, 0]])
    return _scatter(p, 11.2, (0, 6, 0), (2, 6, 0), (-12, 6, 90), (-13, 3, 90), (0, -6, 0, "0603"), (3, -6, 0))


def _xiao(chip: str, model: str) -> Callable[[Part], Pen]:
    def draw(part: Part) -> Pen:
        p, z = Pen(), PCB
        side = [(sx * 8.9, 7.62 - 2.54 * i) for sx in (-1, 1) for i in range(7)]
        p.ext(rect(17.8, 21, 1.9), PCB, "mask_black").put(e.castles(side, 1.9, PCB))
        p.put(e.usb_c(), (0, 10.5, z - 0.4)).put(e.shield(11.6, 10.4, 1.4, (model, chip), 1.25), (0, -1.6, z))
        p.put(e.button(2.2, 1.7, 0.9), [[-5.4, -8.9, z], [5.4, -8.9, z]]).put(
            Pen().box(2.6, 2.6, 0.5, "white").cyl(2.0, 1.2, "gold", hole=1.4).cyl(0.6, 1.1, "gold"), (0, -8.8, z)
        )
        return _scatter(p, z, (6.8, 5.0, 90), (-6.8, 5.0, 90), (6.8, 3.4, 90, "r"), (-6.8, 3.4, 90, "r"))

    return draw


def pico2w(part: Part) -> Pen:
    p, z = Pen(), PCB
    side = [(sx * 10.2, 24.13 - 2.54 * i) for sx in (-1, 1) for i in range(20)]
    holes = [(sx * 5.7, sy * 23.5, 2.1, 3.0) for sx in (-1, 1) for sy in (-1, 1)]
    p.put(e.bare(rect(21, 51, 0.6), PCB, "green", drills=holes + [(x * 8.89 / 10.2, y, 1.02, 1.7) for x, y in side])).put(e.castles(side, 1.4, PCB))
    p.put(e.micro_usb(), (0, 25.5, z)).put(e.qfn(7.0, 7.0, 0.85), (0, 0.5, z)).text("RP2350", 1.1, "grey", (0, 0.5, z + 0.87))
    p.put(e.shield(11.6, 9.8, 1.5, ("Pico 2 W",), 1.6), (0, -11.8, z)).put(e.button(3.4, 2.6, 1.6), (-4.4, 13.0, z)).put(
        e.led("green"), (-7.0, 21.2, z, 0, 0, 90)
    )
    p.put(e.coil(2.5, 1.2), (4.0, 14.8, z)).put(e.soic(5.0, 4.0, 8, 0.8, 0.9), (4.2, 8.6, z)).box(3.2, 2.5, 0.8, "tin", (-3.8, 6.6, z), r=0.3)
    p.box(8, 3.4, 0.05, "mask_black", (0, -22.4, z)).text("BOOTSEL", 0.9, "label", (-4.4, 10.8, z + 0.01))
    return _scatter(
        p,
        z,
        (4.6, 3, 90),
        (4.6, 1, 90, "r"),
        (-4.8, 2, 90),
        (-4.8, 0, 90),
        (0, 6.0, 0),
        (1.6, 6.0, 0, "r"),
        (0.5, 12, 90, "0603"),
        (6.6, 12.4, 90, "0603"),
        (-1, 16, 0),
        (-4.6, -3, 0),
        (4.6, -3.4, 90),
    )


def qmc5883p(part: Part) -> Pen:
    p, z = Pen(), PCB + 0.6
    p.put(
        e.bare(
            rect(25.4, 17.78, 2.5),
            z,
            "black",
            drills=[*((x * 10.16, y * 6.35, 2.5, 3.9) for x in (1, -1) for y in (1, -1)), *e.pins([(-5.08 + 2.54 * i, -6.35) for i in range(5)])],
        )
    )
    p.put(e.sh(4), [[-12.7, 0, z, 0, 0, 90], [12.7, 0, z, 0, 0, -90]]).put(e.qfn(3.0), (0, 0.2, z, 0, 0, 0)).put(
        e.soic(2.8, 2.9, 6, 1.0, 0.95), [[-4.6, 2.6, z], [4.6, -1.4, z]]
    )
    for i, s in enumerate(("VIN", "3Vo", "GND", "SCL", "SDA")):
        p.text(s, 1.0, "label", (-5.08 + 2.54 * i, -4.5, z + 0.01))
    p.text("QMC5883P", 1.6, "label", (0, 6.9, z + 0.01)).text("Magnetic sensor", 1.0, "label", (0, 5.0, z + 0.01)).put(e.led("green"), (-4.6, -1.6, z))
    return _scatter(p, z, (-2.6, -2.2, 0), (2.4, 2.8, 0, "0603"), (-2.0, 3.2, 90, "0603"), (3.0, -2.6, 0, "r"), (0.4, -2.6, 0, "r"), (6.6, 1.8, 90, "r"))


def _names(p: Pen, names: list[str], x: float, y0: float, z: float, step: float = -2.54, turn: float = 0) -> None:
    for i, s in enumerate(names):
        p.text(s, 0.9, "label", (x, y0 + step * i, z + 0.01, 0, 0, turn))


def lis3mdl(part: Part) -> Pen:
    p, z = Pen(), PCB
    y = [10.16 - 2.54 * i for i in range(9)]
    p.put(e.bare(rect(10.2, 22.9, 0.3), z, "green", drills=e.pins([(-3.81, v) for v in y]))).put(e.qfn(2.0), (1.0, 0, z)).put(
        e.soic(2.8, 2.9, 6, 1.0, 0.95), (1.8, 6.0, z)
    )
    _names(p, ["VDD", "VIN", "GND", "SDA", "SCL", "SDO", "CS", "DRDY", "INT"], -1.4, 10.16, z)
    return _scatter(p, z, (3.4, 2.4, 90, "0603"), (3.4, -2.4, 90), (1.4, -4, 0, "r"), (3.4, -5, 0, "r"), (3.2, 9, 90, "0603"), (2, -8, 0, "r"))


def tb6612(part: Part) -> Pen:
    p, z = Pen(), PCB
    y = [8.89 - 2.54 * i for i in range(8)]
    p.put(e.bare(rect(15.2, 20.3, 0.3), z, "green", drills=e.pins([(s * 6.35, v) for s in (1, -1) for v in y]))).put(
        e.soic(7.6, 7.8, 24, 1.3, 0.65), (0, 0.6, z)
    ).text("TB6612FNG", 0.9, "grey", (0, 0.6, z + 1.32, 0, 0, 90))
    return _scatter(
        p, z, (0, -6.4, 0, "0805"), (0, 6.6, 0, "0603"), (2.9, 7.0, 90), (-2.9, 7.2, 90, "r"), (3.0, -6.4, 90), (-3.0, -6.6, 90, "r"), (0, -8.6, 0, "0603")
    )


def drv8833(part: Part) -> Pen:
    p, z = Pen(), PCB
    y = [8.89 - 2.54 * i for i in range(8)]
    p.put(e.bare(rect(12.7, 20.3, 0.3), z, "green", drills=e.pins([(s * 5.08, v) for s in (1, -1) for v in y]))).put(e.qfn(4.0), (0, 1.0, z)).text(
        "DRV8833", 0.7, "grey", (0, 1.0, z + 0.82)
    )
    return _scatter(p, z, (0, 5.4, 0, "0805"), (0, -3.6, 0, "0603"), (-2, -6, 90, "r"), (0, -6, 90, "r"), (2, -6, 90, "r"), (2.6, 7.4, 0), (-2.6, 7.4, 0))


def d24v25(part: Part) -> Pen:
    p, z = Pen(), 1.6
    xs = (-3.18, -0.64, 1.9, 4.44, 6.98)
    p.put(e.bare(rect(17.8, 17.8, 0.3), z, "green", drills=[*e.pins([(x, -7.62) for x in xs]), (-6.7, -6.7, 2.2, 3.6), (6.7, 6.7, 2.2, 3.6)]))
    p.put(e.can(6.3, 7.2), [[-1.2, -1.6, z], [2.2, 5.0, z]]).put(e.coil(6.0, 3.6, "4R7"), (-5.6, 4.4, z)).put(e.soic(4.6, 3.4, 8, 1.1, 0.8), (5.8, -0.6, z))
    for x, s in zip(xs, ("EN", "VIN", "GND", "GND", "OUT"), strict=True):
        p.text(s, 0.9, "label", (x, -5.7, z + 0.01))
    return _scatter(p, z, (-6.6, -1.6, 90, "0805"), (3.4, -3.2, 0, "0805"), (7.6, 2.6, 90), (-6.8, -3.8, 0, "r"), (8.0, -3.2, 90, "r"))


def s7v8(part: Part) -> Pen:
    p, z = Pen(), PCB
    p.put(e.bare(rect(11, 17, 0.3), z, "green", drills=e.pins([(-4.2, 3.81 - 2.54 * i) for i in range(4)]))).put(e.coil(3.9, 1.8, "1R5"), (2.0, 3.6, z)).put(
        e.qfn(3.0, 4.0), (1.6, -1.6, z)
    )
    _names(p, ["SHDN", "VIN", "GND", "OUT"], -1.8, 3.81, z)
    return _scatter(p, z, (0, 7.0, 0, "0805"), (3.2, 7.0, 90, "0805"), (0, -6.4, 0, "0805"), (3.2, -6.2, 90, "0805"), (-2, -6, 90, "r"), (4.4, -3.6, 90))


def vl53l5cx(part: Part) -> Pen:
    p, z = Pen(), PCB
    p.put(
        e.bare(rect(12.7, 17.8, 0.3), z, "green", drills=[*e.pins([(-5.08, 7.62 - 2.54 * i) for i in range(7)]), (4.6, 7.0, 2.2, 3.2), (4.6, -7.0, 2.2, 3.2)])
    )
    p.box(3.0, 6.4, 1.5, "black", (2.6, 0, z), b=0.1).cyl(1.1, 0.03, "glass", [[2.6, 1.9, z + 1.5], [2.6, -1.6, z + 1.5]]).put(
        e.soic(2.8, 2.9, 6, 1.0, 0.95), (-0.9, 4.6, z)
    )
    return _scatter(p, z, (-0.8, 0.6, 90), (-0.8, -1.4, 90, "r"), (-0.8, -3.2, 90, "0603"), (1.6, 5.8, 0), (1.6, -5.4, 0, "r"))


def _lens(p: Pen, x: float, y: float, z: float, d: float = 3.4) -> None:
    p.rev([[d * 0.28, 0], [d / 2, 0], [d / 2, 1.3], [d * 0.42, 1.55], [d * 0.3, 1.55], [d * 0.3, 0.7]], "black", (x, y, z)).rev(
        [[0, 0.75], [d * 0.3, 0.6], [d * 0.3, 0.4], [0, 0.4]], "glass", (x, y, z)
    )


def mtf02p(part: Part) -> Pen:
    """Looks down when it is mounted: drawn face up, turned over at the end. The plug is on the same side as the lenses."""
    p, z = Pen(), 1.2
    p.box(21.6, 16, z, "mask_black", r=1.6)
    p.box(5.6, 5.8, 1.7, "black", (-6.0, 4.4, z), b=0.1)
    for y in (5.8, 3.0):
        p.rev([[0, 1.7], [1.35, 1.7], [1.35, 4.2], [1.05, 4.9], [0, 4.9]], "black", (-6.0, y, z)).cyl(1.5, 0.04, "glass", (-6.0, y, z + 4.9))
    p.box(6.0, 6.0, 1.9, "black", (-1.6, -2.4, z), b=0.15).box(0.35, 7.0, 0.25, "tin", [[-1.6 + (i - 3) * 0.8, -2.4, z] for i in range(7)])
    _lens(p, -1.6, -2.4, z + 1.9)
    p.put(e.qfn(3.2), (3.8, 1.2, z)).put(e.led(), (4.0, -5.2, z)).put(e.sh(4), (10.8, 2.4, z, 0, 0, -90)).put(
        e.soic(2.8, 2.9, 6, 1.0, 0.95), [[8.0, -4.6, z], [0.2, 5.4, z]]
    )
    p.text("MTF-02P", 1.5, "label", (-4.6, -6.9, z + 0.01))
    _scatter(
        p,
        z,
        (-9.4, -1.0, 90),
        (-9.4, -3.0, 90, "0603"),
        (-7.6, -1.4, 90),
        (-7.6, -3.4, 90),
        (-6.2, -5.2, 0),
        (2.6, 5.4, 90),
        (3.4, 5.4, 90, "r"),
        (6.2, -2.2, 0),
        (6.2, 3.6, 90),
        (9.6, -2.0, 90),
        (6.0, -6.6, 0),
        (2.0, -1.4, 90),
    )
    return Pen().put(p, (0, 0, 6.1 + 0.2, 180, 0, 0))


def mtf01(part: Part) -> Pen:
    p, z = Pen(), 1.6
    p.put(e.bare(rect(29.3, 17, 1.8), z, "black", drills=[(x * 12.2, y * 6.0, 2.2, 3.8) for x in (1, -1) for y in (1, -1)]))
    for x in (-5.0, 5.0):
        p.rev([[4.4, 0], [4.4, 0.8], [3.5, 0.8], [3.5, 9.6], [2.7, 9.6], [2.7, 0]], "brass", (x, 3.4, z)).rev(
            [[2.7, 9.6], [2.3, 9.6], [2.3, 5], [0, 5], [0, 0.5], [2.7, 0.5]], "black", (x, 3.4, z)
        ).rev([[0, 6.4], [1.2, 6.0], [2.2, 5.0], [0, 5.0]], "glass", (x, 3.4, z))
    p.box(6.0, 6.0, 1.9, "black", (0.6, -5.0, z), b=0.15)
    _lens(p, 0.6, -5.0, z + 1.9)
    p.put(e.led(), (-5.6, -6.2, z)).put(e.soic(2.8, 2.9, 6, 1.0, 0.95), (7.2, -4.4, z))
    _scatter(p, z, (4.6, -3.6, 90, "0603"), (4.6, -5.8, 90, "0603"), (-7.6, -3.2, 0), (-7.6, -4.2, 0), (-3.4, -4.6, 90), (-3.4, -6.4, 90, "r"), (7.4, -7.2, 0))
    p.put(Pen().put(e.sh(4)), (0, 8.5, 0, 0, 180, 0))
    return Pen().put(p, (0, 0, 11.4, 180, 0, 0))


def mg_a01(part: Part) -> Pen:
    p = Pen().box(25, 25, 1.2, "mask_black", (0, 0, 2.6), r=1.5)
    p.box(18.4, 18.4, 4.0, "ceramic", (0, 0, 3.8), r=0.8, b=0.2).box(14.5, 14.5, 0.05, "tin", (0, 0, 7.8), r=0.5).cyl(1.6, 0.25, "tin", (1.8, 1.8, 7.85))
    under = Pen().put(e.sh(6), (0, 12.5, 0)).put(e.qfn(4.5), (-5, -4, 0)).put(e.qfn(3.0), (5, -5, 0))
    return p.put(_scatter(under, 0, (0, -3, 0), (0, -5, 90), (6, 2, 0, "0603"), (-6, 3, 90)), (0, 0, 2.6, 180, 0, 0))


def nano_rx(part: Part, way: list | None = None) -> Pen:
    """`way` is where the antenna goes from its socket: points of the thin wire, and one more for the end of the thick piece."""
    p, z = Pen(), 0.8
    p.box(10, 10, z, "mask_black", r=0.6).put(e.qfn(4.0), (-0.6, -1.6, z)).put(e.qfn(3.0), (0.4, 2.8, z)).box(2.0, 1.2, 0.7, "tin", (3.4, -1, z, 0, 0, 90))
    p.put(Pen().box(2.4, 2.4, 0.5, "white").cyl(1.9, 1.1, "gold", hole=1.3), (-3.4, 3.4, z)).box(
        1.0, 1.4, 0.06, "gold", [[-3.6 + 2.4 * i, -4.2, z] for i in range(4)], r=0.3
    )
    way = way or [[-3.4, 5.4, z + 1.9], [-2.0, 8.5, z + 1.6], [3.0, 13.5, z + 2.2], [13, 21, z + 3.4]]
    p.tube(curve([[-3.4, 3.4, z + 1.2], *way[:-1]]), 0.8, "black").tube(way[-2:], 1.6, "black")
    return _scatter(p, z, (3.2, 2.6, 90), (3.4, 4.2, 0), (-3.6, 0.4, 90), (-3.6, -1.6, 90, "r"))


def servo_adapter(part: Part) -> Pen:
    p, z = Pen(), 1.6 + 5.0
    p.put(e.bare(rect(42, 33, 2.0), 1.6, "black", drills=[(x * 18.4, y * 13.9, 2.6, 4.4) for x in (1, -1) for y in (1, -1)]), (0, 0, 5.0))
    p.put(e.standoffs([[x * 18.4, y * 13.9, 0] for x in (1, -1) for y in (1, -1)], 5.0)).put(
        e.screw(2.5, 3), [[x * 18.4, y * 13.9, z] for x in (1, -1) for y in (1, -1)]
    )
    jack = (
        Pen()
        .box(9.0, 14.0, 6.0, "black", (0, -7, 0), b=0.3)
        .cyl(9.0, 11.0, "black", (0, -3.0, 6.0, 90, 0, 0))
        .ext(rect(9.0, 11, 0.8), 3.4, "black", (0, 0, 5.5, 90, 0, 0), [circle(6.2)])
        .cyl(2.0, 9, "steel", (0, 0, 5.5, 90, 0, 0))
    )
    p.put(jack, (-8.6, -16.8, z, 0, 0, 180)).put(e.screw_terminal(2, 5.0), (3.6, -11.6, z)).put(e.usb_c(), (13.0, -16.5, z, 0, 0, 180))
    p.put(e.xh(3), [[-9, 12.6, z, 0, 0, 180], [3.4, 12.6, z, 0, 0, 180]]).put(e.header(3, up=5.5, down=1), (13.6, 13.6, z)).put(
        e.header(2, 2, up=0, down=0, m="yellow"), (13.4, 1.8, z)
    ).box(4.9, 4.9, 6.2, "yellow", (13.4, 1.8, z + 2.0), b=0.3)
    p.put(e.soic(6.0, 8.6, 16, 1.4), (-8.6, 2.2, z)).put(e.qfn(4.0), (2.6, 2.6, z)).put(e.coil(5.0, 3.0, "4R7"), (5.4, -3.4, z)).put(
        e.soic(6.6, 6.2, 4, 2.2, 3.0), (-1.2, -3.6, z)
    ).put(e.led("red"), (19, -4, z, 0, 0, 90))
    p.text("SERVO", 1.3, "label", (9.4, 9.2, z + 0.01)).text("USB", 1.2, "label", (13, -8.0, z + 0.01)).text(
        "9–12.6 V", 1.3, "label", (3.4, -6.4 - 0.6, z + 0.01)
    )
    return _scatter(
        p,
        z,
        (-3, 6, 0, "0603"),
        (-1, 6, 0),
        (1, 6.4, 0),
        (-4.4, 0, 90),
        (-4.4, 2, 90, "r"),
        (6.4, 2, 90),
        (6.4, 4, 90, "r"),
        (9, -1.6, 90, "0603"),
        (-14.6, 0, 90, "0805"),
        (-14.6, 4, 90, "0603"),
        (17, -8, 0),
    )


def romi_encoder(part: Part) -> Pen:
    p, z = Pen(), PCB
    o = [
        [10, -9.35],
        [10, -5.4],
        [8.4, -1.5],
        [9.6, 2.5],
        [8.6, 6.0],
        [4.6, 9.35],
        [-4.6, 9.35],
        [-8.6, 6.0],
        [-9.6, 2.5],
        [-8.4, -1.5],
        [-10, -5.4],
        [-10, -9.35],
    ]
    pins = [(-6.35 + 2.54 * i, -8.1) for i in range(6)]
    p.put(e.bare(rounded(o, 1.6), z, "black", holes=[circle(5.4, 0, 1.6), *(rect(1.3, 3.6, 0.6, s * 7.2, 3.0) for s in (1, -1))], drills=e.pins(pins)))
    p.ext(rect(2.4, 4.7, 1.1), z + 0.08, "tin", [[s * 7.2, 3.0, -0.04] for s in (1, -1)], [rect(1.3, 3.6, 0.6)])
    p.put(e.soic(2.8, 2.9, 3, 1.0, 1.9), [[-3.4, 5.6, z, 0, 0, 45], [3.4, 5.6, z, 0, 0, -45]]).put(e.header(6, up=0, down=2), (0, -8.1, z))
    for i, s in enumerate(("M1", "M2", "VCC", "A", "B", "GND")):
        p.text(s, 0.9, "label", (-6.35 + 2.54 * i, -5.6, z + 0.01, 0, 0, 90))
    return _scatter(p, z, (3.6, -1.6, 90, "0603"), (-3.6, -1.6, 90, "0603"))


def rplidar_c1(part: Part) -> Pen:
    p = Pen()
    six = rect(55.6, 55.6, 9.0, steps=8)
    p.ext(six, 19.6, "black", (0, 0, 0), b=0.8).ext(rect(54.0, 54.0, 8.4, steps=8), 2.2, "satin", (0, 0, 19.6), b=0.6)
    p.rev([[0, 21.6], [24.6, 21.6], [24.6, 34.6], [24.2, 35.4], [20.6, 40.6], [19.8, 41.0], [0, 41.0]], "satin").rev(
        [[10.2, 41.0], [10.2, 41.15], [9.8, 41.15], [9.8, 41.0]], "grey"
    ).rev([[0, 41.0], [9.6, 41.0], [9.6, 41.12], [0, 41.12]], "black")
    p.rev([[24.65, 24.4], [24.65, 32.4], [24.4, 32.4], [24.4, 24.4]], "glass").put(
        e.screw(2.5, 2, 4.4), [[x * 21.5, y * 21.5, 21.8] for x in (1, -1) for y in (1, -1)]
    )
    p.ext([[2.0, 14.6], [-2.0, 14.6], [0, 18.0]], 0.05, "label", (0, 0, 41.0, 0, 0, -90))
    p.ext(rect(26, 7.4, 3.6), 0.35, "satin", (0, -27.5, 10.0, 90, 0, 0)).box(14.4, 1.0, 5.6, "nylon", (0, 27.6, 3.4))
    return p.box(1.6, 0.6, 1.6, "gold", [[(i - 2) * 2.5, 28.0, 5.2] for i in range(5)])


def flow_deck(part: Part) -> Pen:
    """Bitcraze's Flow deck v2, looking down. Its long pins go through the drone's headers."""
    p, z = Pen(), 1.6
    d = part.dimensions_mm
    w, h = (max(d.l, d.w), min(d.l, d.w)) if d else (28, 21)
    rows = [((i - 4.5) * 2.0, s * (h / 2 - 1.6)) for s in (1, -1) for i in range(10)]
    p.put(e.bare(rect(w, h, 1.5), z, "black", drills=e.pins(rows, 0.8, 1.4))).box(6.0, 6.0, 1.9, "black", (3.0, 0, z), b=0.15)
    _lens(p, 3.0, 0, z + 1.9)
    p.box(4.4, 2.4, 1.0, "black", (-6.0, 0, z), b=0.1).cyl(0.8, 0.03, "glass", [[-7.1, 0, z + 1], [-4.9, 0, z + 1]]).put(
        e.soic(2.8, 2.9, 6, 1.0, 0.95), (9.5, 3.0, z)
    ).text("Flow deck v2", 1.3, "label", (-5.4, 4.6, z + 0.01))
    _scatter(p, z, (-3.0, 3.0, 0), (-1.6, -3.4, 90), (8.6, -3.4, 0, "0603"), (-9.6, -3.4, 0), (-3.4, -4.4, 0, "r"))
    return Pen().put(p, (0, 0, 4.8, 180, 0, 0))


LOOKS: dict[str, tuple[Callable[[Part], Pen], str, tuple[float, float]]] = {
    "micoair743v2_aio_35a": (micoair743, "photos", (36, 36)),
    "micoair743v2_aio_45a": (micoair743, "photos", (36, 36)),
    "betafpv_f4_1s_12a_v3": (whoop_board, "size", (31, 31)),
    "betafpv_matrix_1s_3in1": (whoop_board, "size", (31, 31)),
    "speedybee_f405_wing_mini": (f405_wing, "size", (37, 26)),
    "seeed_xiao_esp32c3": (_xiao("ESP32-C3", "XIAO"), "photos", (17.8, 21)),
    "seeed_xiao_esp32s3": (_xiao("ESP32-S3", "XIAO"), "photos", (17.8, 21)),
    "raspberry_pi_pico_2w": (pico2w, "drawing", (21, 51)),
    "adafruit_qmc5883p": (qmc5883p, "photos", (25.4, 17.78)),
    "pololu_lis3mdl": (lis3mdl, "drawing", (10.2, 22.9)),
    "pololu_tb6612": (tb6612, "drawing", (15.2, 20.3)),
    "pololu_drv8833": (drv8833, "drawing", (12.7, 20.3)),
    "pololu_d24v25f5": (d24v25, "drawing", (17.8, 17.8)),
    "pololu_s7v8f5": (s7v8, "drawing", (11, 17)),
    "pololu_vl53l5cx": (vl53l5cx, "drawing", (12.7, 17.8)),
    "micoair_mtf_02p": (mtf02p, "photos", (21.6, 16)),
    "micoair_mtf_01": (mtf01, "photos", (29.3, 17)),
    "micoair_mg_a01": (mg_a01, "size", (25, 25)),
    "radiomaster_ep1": (nano_rx, "size", (10, 10)),
    "waveshare_bus_servo_adapter_a": (servo_adapter, "photos", (42, 33)),
    "bitcraze_flow_deck_v2": (flow_deck, "photos", (28, 21)),
    "pololu_romi_encoders": (romi_encoder, "drawing", (20, 18.7)),
    "slamtec_rplidar_c1": (rplidar_c1, "photos", (55.6, 55.6)),
}


def generic_board(l: float, w: float, h: float) -> Pen:  # noqa: E741
    """For parts we have no picture of: a plain board with a chip on it."""
    t = min(1.6, h * 0.5)
    p = Pen().box(l, w, t, "mask_blue", r=min(l, w) * 0.08)
    s = min(l, w) * 0.4
    p.put(e.qfn(s, s, min(1.0, h - t)), (0, 0, t))
    return p.put(e.small("0603"), [[x * l * 0.36, y * w * 0.36, t] for x, y, *_ in ring(4, 1, 45)])
