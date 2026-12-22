"""Cables you can follow: every line of the wiring list as a wire of its own, between the plugs or pads it names."""

from __future__ import annotations

from collections.abc import Sequence
from math import cos, pi, sin, sqrt

from .kit import Pen

COLOURS = {"power": "red", "ground": "black", "motor": "black"}
SIGNALS = ("yellow", "green", "blue", "white", "orange")
Vec = Sequence[float]


def curve(points: Sequence[Vec], step: float = 1.2) -> list[list[float]]:
    """A smooth line through the points (Catmull-Rom), sampled about every `step` mm."""
    q = [points[0], *points, points[-1]]
    out = [list(points[0])]
    for a, b, c, d in zip(q, q[1:], q[2:], q[3:], strict=False):
        n = max(2, int(sqrt(sum((c[i] - b[i]) ** 2 for i in range(3))) / step))
        for k in range(1, n + 1):
            t = k / n
            out.append(
                [
                    0.5 * (2 * b[i] + (c[i] - a[i]) * t + (2 * a[i] - 5 * b[i] + 4 * c[i] - d[i]) * t * t + (3 * b[i] - a[i] - 3 * c[i] + d[i]) * t**3)
                    for i in range(3)
                ]
            )
    return out


def _frames(line: list[list[float]]) -> list[tuple[list[float], list[float]]]:
    """Two directions square to the line at each point, turning as little as possible along it."""

    def unit(v: Vec) -> list[float]:
        k = sqrt(sum(x * x for x in v)) or 1.0
        return [x / k for x in v]

    def cross(a: Vec, b: Vec) -> list[float]:
        return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]

    out, side = [], None
    for i, _ in enumerate(line):
        a, b = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
        t = unit([b[k] - a[k] for k in range(3)])
        if side is None:
            side = unit(cross(t, (0, 0, 1) if abs(t[2]) < 0.9 else (1, 0, 0)))
        dot = sum(side[k] * t[k] for k in range(3))
        side = unit([side[k] - dot * t[k] for k in range(3)])
        out.append((side, cross(t, side)))
    return out


def twisted(p: Pen, points: Sequence[Vec], d: float, colours: Sequence[str], turn: float = 14.0) -> None:
    """Wires round each other, one turn every `turn` mm."""
    line = curve(points)
    n, r = len(colours), d * (0.52 if len(colours) == 2 else 0.6)
    walked, lines = 0.0, [[] for _ in colours]
    for i, (at, (u, v)) in enumerate(zip(line, _frames(line), strict=True)):
        if i:
            walked += sqrt(sum((at[k] - line[i - 1][k]) ** 2 for k in range(3)))
        for j in range(n):
            a = 2 * pi * (walked / turn + j / n)
            lines[j].append([at[k] + r * (cos(a) * u[k] + sin(a) * v[k]) for k in range(3)])
    for one, m in zip(lines, colours, strict=True):
        p.tube(one, d, m)


def ribbon(p: Pen, points: Sequence[Vec], d: float, colours: Sequence[str], a: Sequence[Vec], b: Sequence[Vec]) -> None:
    """Wires that start side by side at `a`, run as a bundle through `points`, and end side by side at `b`."""
    n = len(colours)
    for i, m in enumerate(colours):
        t = 2 * pi * i / max(3, n)
        r = d * (0.0 if n == 1 else 0.62)
        mid = [[q[0] + r * cos(t), q[1] + r * sin(t), q[2] + r * 0.6 * sin(t + 1)] for q in points]
        p.tube(curve([a[i], *mid, b[i]], 2.0), d, m)


def signal(names: Sequence[str]) -> list[str]:
    """Red for supply, black for ground, then one colour after the other."""
    out, k = [], 0
    for s in names:
        u = s.upper()
        if u in ("GND", "G", "−", "-"):
            out.append("black")
        elif u in ("5V", "VCC", "VIN", "3V3", "VDD", "VBAT"):
            out.append("red")
        else:
            out.append(SIGNALS[k % len(SIGNALS)])
            k += 1
    return out
