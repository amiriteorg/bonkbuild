"""A candidate machine while it is being judged, plus the checks every vehicle shares."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from math import ceil

from .schemas import BomLine, Check, MadePart, Net, Part, RequirementsSpec, Solid, Status

NO_PART_YET = {
    "uwb": "UWB positioning",
    "vio": "visual-inertial odometry",
}


@dataclass
class Made:
    """Parts we drew ourselves. They weigh something and they decide where the bought parts really sit."""

    parts: list[MadePart] = field(default_factory=list)
    solids: list[Solid] = field(default_factory=list)
    moved: dict[str, Solid] = field(default_factory=dict)  # part id -> its place on our board or bracket

    @property
    def mass_g(self) -> float:
        return sum(p.mass_g for p in self.parts if not p.listed)

    def place(self, solids: list[Solid]) -> list[Solid]:
        return [self.moved.get(s.part_id, s) for s in solids] + self.solids


@dataclass
class Draft:
    spec: RequirementsSpec
    items: list[tuple[Part, int]]
    shared: list[tuple[Part, int]] = field(default_factory=list)  # one set per fleet
    checks: list[Check] = field(default_factory=list)
    physics: dict[str, float | None] = field(default_factory=dict)
    solids: list[Solid] = field(default_factory=list)
    wiring: Callable[[], list[Net]] = list  # only drawn for the builds we show
    audit: dict = field(default_factory=dict)
    firmware: str | None = None
    name: str = ""
    made: Made = field(default_factory=Made)

    @property
    def key(self) -> list[str]:
        return [p.id for p, _ in self.items]

    def part(self, category: str) -> Part | None:
        return next((p for p, _ in self.items if p.category == category), None)

    def part_by_id(self, part_id: str) -> Part:
        return next(p for p, _ in self.items if p.id == part_id)

    def provides(self) -> set[str]:
        return {f for p, _ in self.items for f in p.provides}

    def check(self, id: str, group: str, label: str, status: Status, detail: str, *, value: float | None = None,
              limit: float | None = None, unit: str = "", requirement: str | None = None) -> None:  # fmt: skip
        self.checks.append(
            Check(id=id, group=group, label=label, status=status, detail=detail, value=value, limit=limit, unit=unit,
                  requirement=requirement)
        )  # fmt: skip

    # -- judging

    @property
    def blocked(self) -> bool:
        """Can't be built at all, whatever the user is willing to give up."""
        return any(c.status == "FAIL" and c.requirement is None for c in self.checks)

    @property
    def unmet(self) -> list[Check]:
        """Requirements it misses. "Unknown" counts: we don't promise what nobody has published."""
        return [c for c in self.checks if c.requirement and c.status in ("FAIL", "UNKNOWN")]

    @property
    def feasible(self) -> bool:
        return not self.blocked and not self.unmet

    # -- money

    def bom(self) -> list[BomLine]:
        n, out = self.spec.fleet_size, []
        for (p, qty), shared in [(x, False) for x in self.items] + [(x, True) for x in self.shared]:
            packs = ceil(qty * (1 if shared else n) / p.pack_qty)
            total = None if p.price_usd is None else packs * p.price_usd
            src = next((s for s in p.sources if "price_usd" in s.fields), p.sources[0])
            out.append(
                BomLine(part_id=p.id, category=p.category, name=p.name, qty=qty, unit_price_usd=p.unit_price,
                        line_usd=None if total is None else total / n, pack_qty=p.pack_qty, packs_for_fleet=packs,
                        fleet_usd=total, mass_g=0 if shared else (p.mass_g or 0) * qty, url=str(p.vendor_url),
                        source_quote=src.quote, source_method=src.method, assumed=p.assumed, shared=shared)
            )  # fmt: skip
        return out

    def cost_each(self) -> float:
        n = self.spec.fleet_size
        one = sum(ceil(q * n / p.pack_qty) * (p.price_usd or 0) for p, q in self.items)
        return (one + sum(ceil(q / p.pack_qty) * (p.price_usd or 0) for p, q in self.shared)) / n

    # -- checks that apply to every vehicle

    def check_budget(self) -> None:
        cost, limit = self.cost_each(), self.spec.constraints.max_budget_usd
        self.physics["cost_usd"] = round(cost, 2)
        self.physics["fleet_usd"] = round(cost * self.spec.fleet_size, 2)
        n = self.spec.fleet_size
        how = "whole packs" if n == 1 else f"whole packs for {n}, shared gear split between them"
        ok = limit is None or cost <= limit + 0.005
        text = f"${cost:.0f} per machine, counting {how}. Shipping, tax, charger and tools are extra."
        self.check("budget", "mission", "Cost", "PASS" if ok else "FAIL", text, value=round(cost, 2), limit=limit,
                   unit="USD", requirement="max_budget_usd" if limit else None)  # fmt: skip

    def check_footprint(self, mm: float) -> None:
        limit = self.spec.constraints.max_footprint_mm
        self.physics["footprint_mm"] = round(mm, 1)
        ok = limit is None or mm <= limit + 0.05
        self.check("footprint", "mechanical", "Size", "PASS" if ok else "FAIL", f"{mm:.0f} mm across its widest side.",
                   value=round(mm, 1), limit=limit, unit="mm",
                   requirement="max_footprint_mm" if limit else None)  # fmt: skip

    def check_mass(self) -> None:
        limit, g = self.spec.constraints.max_mass_g, self.physics.get("auw_g")
        if limit is not None:
            ok = g is not None and g <= limit + 0.05
            self.check("mass", "mechanical", "Weight", "PASS" if ok else "FAIL" if g is not None else "UNKNOWN", f"{g or 0:.0f} g with battery and payload.",
                       value=g, limit=limit, unit="g", requirement="max_mass_g")  # fmt: skip

    def check_time(self, minutes: float, how: str, *, published: bool = False) -> None:
        limit = self.spec.constraints.min_flight_time_min
        self.physics["time_min"] = round(minutes, 1)
        status: Status = "PASS"
        if limit is not None:
            margin = 1.0 if published else 1.15
            status = "FAIL" if minutes < limit else "WARN" if minutes < limit * margin else "PASS"
            if status == "WARN":
                how += " That is inside the estimate's error, so treat it as a coin toss."
        self.check("time", "physics", "Running time", status, how, value=round(minutes, 1), limit=limit, unit="min",
                   requirement="min_flight_time_min" if limit else None)  # fmt: skip

    def check_localization(self, extra: set[str] = frozenset()) -> None:
        have = self.provides() | extra
        for want in self.spec.constraints.localization:
            req = f"localization:{want}"
            label = {"optical_flow": "Optical flow", "tof": "Range sensing", "gps": "GPS", "lidar": "Lidar",
                     "mocap": "Motion capture", "uwb": "UWB", "vio": "Visual odometry"}[want]  # fmt: skip
            if want == "mocap":
                self.check("loc_mocap", "mission", label, "WARN",
                           "Stick on 3 or 4 reflective markers. The room's cameras do the rest and aren't priced here.",
                           requirement=req)  # fmt: skip
            elif want in have:
                self.check(f"loc_{want}", "mission", label, "PASS", "On board.", requirement=req)
            else:
                what = NO_PART_YET.get(want, label.lower())
                self.check(f"loc_{want}", "mission", label, "FAIL", f"This build has no {what}.", requirement=req)

    def check_comms(self, mavlink: bool) -> None:
        have = self.provides()
        for want in self.spec.constraints.comms_protocol:
            req, id = f"comms_protocol:{want}", f"comms_{want}"
            if want == "ros2_dds":
                if "ros2" in have:
                    self.check(id, "mission", "ROS 2", "PASS", "Documented for this platform.", requirement=req)
                elif mavlink and have & {"wifi", "esp_now"}:
                    self.check(id, "mission", "ROS 2", "WARN",
                               "Through MAVROS on the ground computer. ROS 2 doesn't run on the machine itself.",
                               requirement=req)  # fmt: skip
                else:
                    self.check(id, "mission", "ROS 2", "FAIL", "No documented route to ROS 2.", requirement=req)
            elif want in have or (want == "mavlink" and mavlink and have & {"wifi", "esp_now", "elrs"}):
                self.check(id, "mission", _COMMS[want], "PASS", "On board.", requirement=req)
            else:
                self.check(id, "mission", _COMMS[want], "FAIL", "Not on this build.", requirement=req)

    def check_swarm(self) -> None:
        if "swarm" not in self.spec.mission_tags:
            return
        ok = "swarm_link" in self.provides()
        text = "One radio network carries all machines." if ok else "Nothing here lets several machines share one radio."
        self.check("swarm", "mission", "Swarm link", "PASS" if ok else "FAIL", text, requirement="mission_tags:swarm")


_COMMS = {"esp_now": "ESP-NOW", "wifi": "Wi-Fi", "elrs": "ELRS remote control", "mavlink": "MAVLink"}
