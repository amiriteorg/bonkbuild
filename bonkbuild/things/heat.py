"""How warm it gets in a closed housing.

Heat leaves in three steps: from the air inside to the wall, through the wall, and from the wall to the room, by moving air and by glowing. For small
bodies in still air we take the formula of Van den Bossche and Valchev, fitted to a warm box of 42 x 42 x 15 mm and good for 10 to 400 mm
(https://biblio.ugent.be/publication/1999372). For a cabinet as tall as a person our sum gives 3.7 W per m² and degree in plastic, and makers of
cabinets count with 3.5 (https://cdn.automationdirect.com/static/specs/enclheatingselection.pdf).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

GLOW = 5.67e-8 * 0.9  # W/m²K⁴, for paint, plastic and wood
LEADS = {"pla": 0.15, "petg": 0.2, "plywood": 0.13, "pine": 0.12, "steel": 50.0, "aluminium": 200.0, "carbon": 1.0}  # W/mK
SOFT = {"pla": 50.0, "petg": 65.0, "plywood": 80.0, "pine": 80.0, "steel": 250.0, "aluminium": 150.0, "carbon": 80.0}  # °C we let a wall get
# PLA goes soft at 55 to 60 °C, PETG at 70 to 80, and the resin in cheap carbon tubes at 80
SUN = 800.0  # W/m² on a clear summer day
TAKES = {"white": 0.35, "black": 0.95, "gray": 0.7}  # of the sun, by color
MOST = 250.0


@dataclass(frozen=True)
class Box:
    area: float  # m² that touch the air
    around: float  # m, half the way around it, up one side and over the top
    wall: float  # m
    leads: float | None  # W/mK, None for metal
    top: float = 0.0  # m² the sun shines on, times what its color takes

    def film(self, wall: float, air: float) -> float:
        """W/m²K between a wall and air, both in °C."""
        a, b = wall + 273.15, air + 273.15
        return 1.55 * max(abs(wall - air), 0.1) ** 0.225 / self.around**0.285 + GLOW * (a * a + b * b) * (a + b)

    def inside(self, watts: float, air: float, sun: bool = False) -> tuple[float, float]:
        """°C of the air inside and of the wall on its inner side."""
        all_ = watts + (SUN * self.top if sun else 0.0)
        skin = _root(lambda t: self.film(t, air) * self.area * (t - air) - all_, air)
        inner = skin + (watts * self.wall / (self.leads * self.area) if self.leads else 0.0)
        return _root(lambda t: self.film(inner, t) * self.area * (t - inner) - watts, inner), inner


def _root(f: Callable[[float], float], low: float) -> float:
    high = low + MOST
    for _ in range(40):
        mid = (low + high) / 2
        low, high = (mid, high) if f(mid) < 0 else (low, mid)
    return high
