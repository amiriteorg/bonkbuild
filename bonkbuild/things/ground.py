"""Things that drive: what holds them back on the ground, what their motors give, how fast, how steep and with how many watts.

Rolling: on hard floors a solid rubber wheel of 125 mm took 0.9 to 1.4 % of its load (https://doi.org/10.1142/S1758825121501167). Wheels of 60 cm took 1.5 %
on tiles, 2 % on carpet and 2.3 % on packed dirt (Dickey et al., RESNA 2018). What a wheel sinks into holds a small one back more, so there it goes
with one over the root of its size. On a pasture seven tires of 467 to 655 mm took 4.9 to 9 % in short grass at 10 km/h, 7.3 % in the middle
(https://doi.org/10.1017/dsd.2020.75). That is 16 % for a wheel of 125 mm. Gravel and sand are our own figures.
Motors: a straight line from running free to standing still. On 202 gearmotors that Pololu measured, that gives their speed under load within 5 %,
and their current up to 20 % too high.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, pi, radians, sin, tan

G = 9.81
SMALL = 125.0  # mm, the size of wheel that the numbers below are for
FLOORS = {  # share of the weight that rolling takes, grip of rubber, mm of room that the belly needs
    "hard": (0.015, 0.6, 3.0),
    "carpet": (0.045, 0.6, 8.0),
    "packed": (0.05, 0.5, 15.0),
    "grass": (0.16, 0.4, 35.0),
    "gravel": (0.10, 0.4, 30.0),
    "sand": (0.25, 0.3, 30.0),
}
STEADY, SHORT = 0.25, 0.5  # of the torque that stops a motor: what it takes for hours, and for a slope or a turn without getting too hot
DRIVER = 0.95  # what a motor driver lets through
Spot = tuple[float, float]


@dataclass(frozen=True)
class Motor:
    """At the wheel, behind all gears."""

    rpm: float  # with nothing to do
    nm: float  # that stops it
    amps: float  # when stopped
    idle: float
    volts: float


@dataclass(frozen=True)
class Wheel:
    at: Spot  # mm
    d: float  # mm
    motor: Motor | None = None

    @property
    def push(self) -> float:
        """N at the ground when it is stopped."""
        return self.motor.nm / (self.d / 2000) if self.motor else 0.0

    @property
    def fast(self) -> float:
        """m/s with nothing to do."""
        return self.motor.rpm / 60 * pi * self.d / 1000 if self.motor else 0.0


@dataclass(frozen=True)
class Cart:
    wheels: list[Wheel]
    newton: float
    mid: tuple[float, float, float]  # mm, where its weight pulls, measured from the ground
    floor: str = "hard"
    pull: float = 0.0  # N it drags behind it
    roll: float | None = None  # where a source has better numbers than FLOORS, for these wheels
    grip: float | None = None

    def loads(self, slope: float = 0.0) -> list[float]:
        """N on each wheel, on springs that are all alike. x points uphill. Below 0 a wheel lifts off."""
        x, y = self.mid[0] - self.mid[2] * tan(radians(slope)), self.mid[1]
        n, w = len(self.wheels), self.newton * cos(radians(slope))
        mx, my = (sum(q.at[i] for q in self.wheels) / n for i in (0, 1))
        p = [(q.at[0] - mx, q.at[1] - my) for q in self.wheels]
        xx, yy, xy = sum(a * a for a, _ in p), sum(b * b for _, b in p), sum(a * b for a, b in p)
        det = xx * yy - xy * xy
        if det > 1:
            bx, by = ((x - mx) * yy - (y - my) * xy) / det, ((y - my) * xx - (x - mx) * xy) / det
        else:  # all on one line
            long = xx + yy or 1.0
            ux, uy = (xx / long) ** 0.5, (yy / long) ** 0.5 * (-1 if xy < 0 else 1)
            s = ((x - mx) * ux + (y - my) * uy) / long
            bx, by = s * ux, s * uy
        return [w * (1 / n + bx * a + by * b) for a, b in p]

    def drag(self, slope: float = 0.0) -> float:
        """N that hold it back."""
        def takes(d: float) -> float:
            return self.roll if self.roll is not None else FLOORS[self.floor][0] * (1 if self.floor == "hard" else (SMALL / d) ** 0.5)

        each = (max(0.0, q) * takes(w.d) for q, w in zip(self.loads(slope), self.wheels, strict=True))
        return sum(each) + self.newton * sin(radians(slope)) + self.pull

    @property
    def push(self) -> float:
        return sum(w.push for w in self.wheels)

    @property
    def fastest(self) -> float:
        """m/s on the flat, with the motors fully on."""
        return max(0.0, (self.push - self.drag()) / (sum(w.push / w.fast for w in self.wheels if w.motor) or 1))

    def share(self, slope: float = 0.0) -> float:
        """Of the torque that stops the motors, what they need."""
        return self.drag(slope) / (self.push or 1e-9)

    @property
    def rubber(self) -> float:
        return FLOORS[self.floor][1] if self.grip is None else self.grip

    def grips(self, slope: float) -> float:
        """N the driven wheels can push before they slip."""
        return self.rubber * sum(max(0.0, q) for q, w in zip(self.loads(slope), self.wheels, strict=True) if w.motor)

    @property
    def steepest(self) -> tuple[float, str]:
        """The slope in degrees it can climb, and what stops it there."""
        back = min(w.at[0] for w in self.wheels)
        falls = degrees(atan2(self.mid[0] - back, max(self.mid[2], 1e-6)))
        for half in range(1, 91):
            a = half / 2
            why = "motors" if self.share(a) > SHORT else "grip" if self.grips(a) < self.drag(a) else "tips" if a > falls else ""
            if why:
                return a - 0.5, why
        return 45.0, ""

    def watts(self, v: float, slope: float = 0.0) -> float:
        """From the battery, to keep up `v`."""
        drives = [w for w in self.wheels if w.motor]
        duty = (self.drag(slope) + sum(w.push * v / w.fast for w in drives)) / (self.push or 1e-9)  # all of them get the same voltage
        out = 0.0
        for w in drives:
            m = w.motor
            assert m
            load = max(0.0, duty - v / w.fast)
            out += m.volts * duty * (m.idle + (m.amps - m.idle) * load)
        return out / DRIVER

    def turning(self) -> float:
        """Of the torque that stops the motors, what they need to turn it on the spot, when its wheels don't steer. All wheels slide sideways then."""
        drives = [w for w in self.wheels if w.motor]
        n = len(self.wheels)
        x, y = (sum(w.at[i] for w in self.wheels) / n for i in (0, 1))
        slide = sum(self.rubber * max(0.0, q) * abs(w.at[0] - x) for q, w in zip(self.loads(), self.wheels, strict=True) if w.motor)
        gives = sum(w.push * abs(w.at[1] - y) for w in drives)
        return (slide / (gives or 1e-9)) + self.share()
