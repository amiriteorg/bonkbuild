"""Exhaustive search. Looks at every combination that pairs up, so "no" means no, given the parts we know.

Because every combination is judged in full, the smallest change that would make an impossible request possible
falls out of the same pass: it is the combination that misses the fewest requirements by the least.
"""

from __future__ import annotations

from math import ceil, floor
from typing import Any

from . import frame, functions
from .db import PartsDB, default_db
from .draft import Draft, Made
from .schemas import Check, Part, Relaxation, RequirementsSpec, VerifiedBuild
from .things import build as make
from .vehicles import fixed_wing, manipulator, multirotor, rover, system

VEHICLES = {"multirotor": multirotor, "rover": rover, "fixed_wing": fixed_wing, "manipulator": manipulator, "system": system}

WEIGHTS = {  # cost, running time, size, performance
    "balanced": (0.40, 0.30, 0.15, 0.15),
    "cost": (0.85, 0.05, 0.05, 0.05),
    "endurance": (0.10, 0.80, 0.05, 0.05),
    "light": (0.15, 0.10, 0.65, 0.10),
}
CORE = ("frame", "platform", "chassis", "airframe", "arm", "battery", "motor", "fc", "mcu", "gearmotor", "controller", "adapter", "pack", "module", "load")
CAUTION = {"balanced": 0.03, "cost": 0.005, "endurance": 0.01, "light": 0.01}  # taken off per warning or unknown


def score(d: Draft) -> float:
    p, w = d.physics, WEIGHTS[d.spec.optimize]
    cost = 1 / (1 + (p.get("cost_usd") or 0) / 200)
    time = min((p.get("time_min") or 0) / 20, 1) if d.spec.optimize != "endurance" else (p.get("time_min") or 0) / (
        (p.get("time_min") or 0) + 20
    )
    if d.spec.vehicle_type == "system" and p.get("time_min") is None:
        time = 1.0  # it is plugged in
    size = 1 / (1 + (p.get("auw_g") or 0) / 100) if d.spec.optimize == "light" else 1 / (1 + (p.get("footprint_mm") or 0) / 150)
    perf = min((p.get("twr") or 2) / 5, 1)
    cautions = sum(c.status in ("WARN", "UNKNOWN") for c in d.checks)
    return round(w[0] * cost + w[1] * time + w[2] * size + w[3] * perf - CAUTION[d.spec.optimize] * cautions, 4)


def search(spec: RequirementsSpec, db: PartsDB) -> list[Draft]:
    """All machines from bought parts, and those on a printed frame if the request allows that."""
    v = VEHICLES[spec.vehicle_type]
    out = [v.evaluate(spec, items, db) for items in v.candidates(spec, db)]
    return out + (_printed(spec, db) if spec.constraints.can_print else [])


def _printed(spec: RequirementsSpec, db: PartsDB) -> list[Draft]:
    if spec.vehicle_type != "multirotor":
        return []
    v = VEHICLES[spec.vehicle_type]
    return [v.evaluate(spec, items, db) for items in v.candidates(spec, db, invent=True)]


def finish(d: Draft, *, searched: int = 1) -> VerifiedBuild:
    ok = d.feasible
    cautions = [f"{c.label}: {c.detail}" for c in d.checks if c.status in ("WARN", "UNKNOWN")]
    return VerifiedBuild(
        status="FEASIBLE" if ok else "INFEASIBLE", name=d.name, key=d.key, vehicle_type=d.spec.vehicle_type,
        summary=_summary(d), spec=d.spec, bom=d.bom(), physics=d.physics, electrical_audit=d.audit, checks=d.checks,
        nets=d.wiring(), solids=d.solids, made=d.made.parts, warnings=cautions, firmware=d.firmware, score=score(d), searched=searched,
    )  # fmt: skip


def how_long(minutes: float) -> str:
    if minutes >= 2880:
        return f"{minutes / 1440:.0f} days"
    return f"{minutes / 60:.0f} hours" if minutes >= 180 else f"{minutes:.0f} min"


def _summary(d: Draft) -> str:
    p = d.physics
    bits = [f"${p['cost_usd']:.0f}"]
    if p.get("time_min"):
        bits.append(how_long(p["time_min"]))
    if p.get("auw_g"):
        bits.append(f"{p['auw_g']:.0f} g")
    if p.get("footprint_mm"):
        bits.append(f"{p['footprint_mm']:.0f} mm")
    return ", ".join(bits)


# --------------------------------------------------------------------- relaxations

_NUMERIC = {  # requirement -> (round towards the generous side, sentence)
    "max_budget_usd": (lambda v: ceil(v / 5) * 5.0, "Raise the budget to ${:.0f} per machine"),
    "max_footprint_mm": (lambda v: ceil(v / 5) * 5.0, "Allow {:.0f} mm across"),
    "max_mass_g": (lambda v: ceil(v / 5) * 5.0, "Allow {:.0f} g"),
    "min_flight_time_min": (lambda v: floor(v * 2) / 2, "Accept {:g} minutes of running time"),
    "min_thrust_to_weight": (lambda v: floor(v * 10) / 10, "Accept {:g}x thrust to weight"),
    "min_speed_mps": (lambda v: floor(v * 20) / 20, "Accept {:g} m/s"),
    "max_slope_deg": (lambda v: float(floor(v)), "Accept slopes up to {:g}°"),
    "min_reach_mm": (lambda v: floor(v / 5) * 5.0, "Accept {:g} mm of reach"),
    "payload_mass_g": (lambda v: float(floor(v / 5) * 5), "Carry {:g} g"),
}
_DROP = {
    "prop_guards_required": ("Fly without guaranteed prop guards", False),
    "position_hold": ("Give up documented position hold", False),
    "can_print": ("Print the frame yourself", True),
    "drive": ("Take either wheels or tracks", None),
}
_WORDS = {"optical_flow": "optical flow", "tof": "range sensing", "gps": "GPS", "lidar": "lidar", "mocap": "motion capture",
          "uwb": "UWB", "vio": "visual odometry", "esp_now": "ESP-NOW", "wifi": "Wi-Fi", "elrs": "ELRS",
          "mavlink": "MAVLink", "ros2_dds": "ROS 2", "swarm": "the shared swarm radio"}  # fmt: skip
FLOOR = {"min_thrust_to_weight": 1.6, "min_flight_time_min": 2.0, "min_speed_mps": 0.1, "min_reach_mm": 100}


def change_for(d: Draft) -> tuple[dict[str, Any], list[str]] | None:
    """The exact edits to the request that this build would satisfy."""
    c = d.spec.constraints
    changes: dict[str, Any] = {}
    texts: list[str] = []
    for chk in d.unmet:
        req = chk.requirement or ""
        if req in _NUMERIC:
            if chk.value is None:
                return None
            v = _NUMERIC[req][0](_carries(c.payload_mass_g, chk) if req == "payload_mass_g" else chk.value)
            if v < FLOOR.get(req, 0):
                return None
            changes[req] = v
            texts.append(_NUMERIC[req][1].format(v))
        elif req in _DROP:
            changes[req] = _DROP[req][1]
            texts.append(_DROP[req][0])
        elif req.startswith("functions:"):
            gone = req.split(":", 1)[1]
            changes["functions"] = [f for f in changes.get("functions", _dump(d.spec.functions)) if f["does"] != gone]
            changes["rules"] = [r for r in changes.get("rules", _dump(d.spec.rules)) if gone not in (r["when"], r["then"], *(a["when"] for a in r["also"]))]
            text = f"Do without {_lower(functions.label(d.spec, gone))}"
            if text not in texts:
                texts.append(text)
        elif req.startswith("needs:"):
            does, key = req.split(":", 1)[1].rsplit(".", 1)
            if chk.value is None:
                return None
            now = changes.get("functions", _dump(d.spec.functions))
            changes["functions"] = [f | {"needs": f["needs"] | {key: chk.value}} if f["does"] == does else f for f in now]
            texts.append(f"Accept {chk.value:g}{' ' + chk.unit if chk.unit else ''} ({_lower(chk.label)})")
        elif ":" in req:
            name, item = req.split(":")
            now = changes.get(name, d.spec.mission_tags if name == "mission_tags" else getattr(c, name))
            changes[name] = [x for x in now if x != item]
            texts.append(f"Do without {_WORDS.get(item, item)}")
        else:
            return None
    return changes, texts


def _dump(xs: list) -> list[dict]:
    return [x.model_dump(mode="json") for x in xs]


def _lower(s: str) -> str:
    return s if s[:2].isupper() else s[0].lower() + s[1:]


def apply(spec: RequirementsSpec, changes: dict[str, Any]) -> RequirementsSpec:
    data = spec.model_dump()
    for k, v in changes.items():
        (data if k in ("mission_tags", "functions", "rules", "object") else data["constraints"])[k] = v
    return RequirementsSpec.model_validate(data)


def relaxations(drafts: list[Draft], limit: int = 4) -> list[Relaxation]:
    pool = [d for d in drafts if not d.blocked and d.unmet]
    if not pool:
        return []
    best: dict[tuple[str, ...], tuple[float, Draft, dict, list[str]]] = {}
    for d in pool:
        kinds = tuple(sorted({c.requirement or "" for c in d.unmet}))
        got = change_for(d)
        if got is None:
            continue
        miss = sum(_miss(c.value, c.limit) for c in d.unmet)
        if kinds not in best or miss < best[kinds][0]:
            best[kinds] = (miss, d, *got)
    # Smallest step first: a little less time and a few dollars more beat giving up a whole ability.
    ranked = sorted(best.items(), key=lambda kv: (kv[1][0], len(kv[0])))
    # Anything that contains an already offered change adds nothing.
    out: list[Relaxation] = []
    offered: list[set[str]] = []
    for kinds, (_, d, changes, texts) in ranked:
        if any(o <= set(kinds) for o in offered) or (offered and len(kinds) > max(2, len(offered[0]))):
            continue
        offered.append(set(kinds))
        text = " and ".join([texts[0], *(t[0].lower() + t[1:] for t in texts[1:])])
        out.append(Relaxation(changes=changes, text=text, build_name=d.name))
        if len(out) == limit:
            break
    return out


def _carries(asked: float, chk: Check) -> float:
    """What it could carry. Some checks say that, others say how heavy it is in all."""
    assert chk.value is not None
    return asked - (chk.value - chk.limit) if chk.limit is not None and chk.value > chk.limit else chk.value


def _lighter(spec: RequirementsSpec, drafts: list[Draft], db: PartsDB) -> list[Relaxation]:
    """A load so heavy that everything else fails with it: what is left when it carries only what it can."""
    asked = spec.constraints.payload_mass_g
    can = [_carries(asked, c) for d in drafts for c in d.checks if c.status == "FAIL" and c.requirement == "payload_mass_g" and c.value is not None]
    if not can or (v := _NUMERIC["payload_mass_g"][0](max(can))) <= 0:
        return []
    less, text = {"payload_mass_g": v}, _NUMERIC["payload_mass_g"][1].format(v)
    after = search(apply(spec, less), db)
    if good := [d for d in after if d.feasible]:
        return [Relaxation(changes=less, text=text, build_name=max(good, key=score).name)]
    more = [r for r in relaxations(after, 3) if "payload_mass_g" not in r.changes]
    return [Relaxation(changes=less | r.changes, text=f"{text} and {_lower(r.text)}", build_name=r.build_name) for r in more]


def _far(d: Draft) -> tuple[int, float]:
    """How many things are wrong, and by how much."""
    if not d.blocked:
        return len(d.unmet), 0
    bad = [c for c in d.checks if c.status == "FAIL"]
    return len(bad), round(sum(_miss(c.value, c.limit) for c in bad), 1)


def _miss(value: float | None, limit: float | None) -> float:
    return abs(value - limit) / limit if value is not None and limit else 0.5


# --------------------------------------------------------------------------- solve


def solve(spec: RequirementsSpec, db: PartsDB | None = None, *, exclude: list[str] = (), limit: int = 5) -> list[VerifiedBuild]:
    """Best build first, then different alternatives. If nothing fits, the nearest miss with what to change."""
    if spec.vehicle_type == "object":
        return [make.solve(spec)]
    db = _without(functions.known(db or default_db(), spec), exclude)
    drafts = search(spec, db)
    if not spec.constraints.can_print and not any(d.feasible for d in drafts):  # nothing to buy: would a printed frame do it?
        drafts += _printed(spec, db)
    drafts = [d for d in drafts if not set(d.key) & set(exclude)]  # printed frames aren't in the database
    if spec.vehicle_type == "system" and not spec.functions:
        return [VerifiedBuild(status="INFEASIBLE", name="Nothing to build yet", vehicle_type="system", spec=spec,
                              summary="Nobody has drawn that yet")]  # fmt: skip
    if not drafts:
        return [VerifiedBuild(status="INFEASIBLE", name="No machine", vehicle_type=spec.vehicle_type, spec=spec,
                              summary="The parts list has nothing that pairs up for this kind of machine.")]  # fmt: skip
    good = sorted((d for d in drafts if d.feasible), key=lambda d: -score(d))
    if good:
        return [finish(d, searched=len(drafts)) for d in _diverse(good, limit)]
    options = relaxations(drafts) or _lighter(spec, drafts, db)
    near = [d for d in drafts if not d.blocked] or drafts
    if options:  # show the machine the first suggestion leads to
        first = apply(spec, options[0].changes)
        names = [d for d in near if (got := change_for(d)) and set(got[0]) <= set(options[0].changes)]
        near = [d for d in names if VEHICLES[spec.vehicle_type].evaluate(first, d.items, db).feasible] or names or near
    best = min(near, key=lambda d: (*_far(d), -score(d)))
    build = finish(best, searched=len(drafts))
    build.relaxations = options
    return [build]


def _without(db: PartsDB, exclude: list[str]) -> PartsDB:
    if not exclude:
        return db
    slim = object.__new__(PartsDB)
    slim.parts = {k: v for k, v in db.parts.items() if k not in set(exclude)}
    return slim


def _diverse(good: list[Draft], limit: int) -> list[Draft]:
    """The best, then the best of each different core. Swapping one sensor isn't an alternative."""
    out, seen = [], set()
    for d in good:
        sig = tuple(
            round(p.s.wheelbase_mm / 5) if p.category == "frame" else p.id for p, _ in d.items if p.category in CORE
        )
        if sig not in seen:
            seen.add(sig)
            out.append(d)
        if len(out) == limit:
            break
    return out


def rebuild(spec: RequirementsSpec, key: list[str], db: PartsDB | None = None, made: Made | None = None) -> VerifiedBuild:
    """Judge one exact set of parts, for example one the user picked, with the parts made for it if there are any."""
    if spec.vehicle_type == "object":
        return make.judge(spec)
    db = functions.known(db or default_db(), spec)
    how = {"invent": True} if key and frame.by_id(key[0]) else {}
    for items in VEHICLES[spec.vehicle_type].candidates(spec, db, **how):
        if [p.id for p, _ in items] == key:
            v = VEHICLES[spec.vehicle_type]
            return finish(v.evaluate(spec, items, db, made) if made else v.evaluate(spec, items, db))
    raise KeyError(f"these parts don't pair up: {', '.join(key)}")


__all__ = ["Part", "apply", "rebuild", "relaxations", "score", "search", "solve"]
