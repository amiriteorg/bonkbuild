"""The report a person reads. Every number comes straight from the build; nothing is written by a language model."""

from __future__ import annotations

from .db import PartsDB, default_db
from .functions import known, label, too
from .schemas import VerifiedBuild
from .steps import steps
from .things import paper
from .vehicles.multirotor import FW_NAMES

MARK = {"PASS": "OK", "WARN": "Check", "FAIL": "Fails", "UNKNOWN": "Not known"}
GROUPS = [("mission", "What you asked for"), ("mechanical", "Fit"), ("electrical", "Electronics"), ("physics", "Physics")]
FIRMWARE = {**FW_NAMES, "arduino": "Arduino, with your own sketch", "micro_ros": "micro-ROS", "lerobot": "LeRobot",
    "esphome": "ESPHome. firmware.yaml is ready to load"}


def part_name(b: VerifiedBuild, part_id: str, db: PartsDB | None = None) -> str:
    """A kit's own motors are wired but not bought, so they aren't in the shopping list."""
    part = (db or default_db()).parts.get(part_id)
    return next((x.name for x in b.bom if x.part_id == part_id), part.name if part else part_id)


def _listed(names: list[str]) -> str:
    low = [n[0].lower() + n[1:] for n in names]
    return " and ".join([", ".join(low[:-1]), low[-1]] if len(low) > 1 else low)


DRAW = "A language model can draw it: add --llm, see bonkbuild models."


def verdict(b: VerifiedBuild) -> str:
    if b.thing:
        return paper.verdict(b)
    fails = [c for c in b.checks if c.status in ("FAIL", "UNKNOWN") and c.requirement]
    if b.status == "FEASIBLE":
        n = sum(c.status == "WARN" for c in b.checks)
        tail = f" {n} things to check while building." if n > 1 else " One thing to check while building." if n else ""
        less = f", but without {_listed(b.spec.missing)}: no part we know does that" if b.spec.missing else ""
        return (f"Nobody has drawn {b.spec.beyond} yet, so this is only one part of it{less}. {DRAW}" if b.spec.beyond else f"This can be built{less}.") + tail
    if not b.bom:
        return f"Nobody has drawn {b.spec.beyond} yet. {DRAW}" if b.spec.beyond else b.summary if b.spec.vehicle_type != "system" else f"{b.summary}. {DRAW}"
    why = "; ".join(f"{c.label.lower()}: {c.detail.rstrip('.')}" for c in fails[:3]) or "the parts don't work together"
    first = f"Nobody has drawn {b.spec.beyond} yet. {DRAW} " if b.spec.beyond else ""
    return f"{first}No set of parts we know meets all of this. The closest one misses on {why}."


def markdown(b: VerifiedBuild, db: PartsDB | None = None) -> str:
    if b.thing:
        return paper.report(b)
    p, db = b.physics, known(db or default_db(), b.spec)
    out = [f"# {b.name}", "", verdict(b), ""]
    if b.spec.unread:
        out += [f"Not used from what you wrote: {', '.join(b.spec.unread)}.", ""]
    if b.relaxations:
        out += ["To make it possible, change one of these:", ""]
        out += [f"- {r.text} ({r.build_name})" for r in b.relaxations] + [""]
    rows = [("Cost per machine", "cost_usd", "${:.2f}"), ("Running time", "time_min", ""), ("Weight", "auw_g", "{:.0f} g"),
            ("Widest side", "footprint_mm", "{:.0f} mm"), ("Thrust to weight", "twr", "{:.2f}x"), ("Hover power", "hover_w", "{:.0f} W"),
            ("Speed", "speed_mps", "{:.2f} m/s"), ("Reach", "reach_mm", "{:.0f} mm")]  # fmt: skip
    out += ["| | |", "|---|---|"] + [f"| {n} | {f.format(p[k]) if f else _span(p[k])} |" for n, k, f in rows if p.get(k)]
    if b.firmware:
        out.append(f"| Firmware | {FIRMWARE.get(b.firmware, b.firmware)} |")
    if b.spec.rules:
        out += ["", "## What it does by itself", ""] + [f"- {rule_text(b.spec, r)}" for r in b.spec.rules]
    if b.spec.assumptions_made:
        out += ["", "## What we assumed", ""] + [f"- {a}" for a in b.spec.assumptions_made]
    out += ["", "## Parts", "", "| Part | Per machine | Buy | Cost |", "|---|---|---|---|"]
    for x in b.bom:
        packs = f"{x.packs_for_fleet} × pack of {x.pack_qty}" if x.pack_qty > 1 else str(x.packs_for_fleet)
        per = "one per fleet" if x.shared else str(x.qty)
        out.append(f"| [{_cell(x.name)}]({x.url}) | {per} | {packs} | {'?' if x.fleet_usd is None else f'${x.fleet_usd:.2f}'} |")
    out += ["", f"Total for {b.spec.fleet_size}: ${p.get('fleet_usd') or 0:.2f}, without shipping, tax, a charger or tools. "
            "Prices were read on the date in each part's file and will drift."]  # fmt: skip
    if b.made:
        out += ["", "## Made for this machine", ""] + [f"- {m.label}: {m.process}, {m.material}, {m.mass_g:.1f} g. {' '.join(m.how)}" for m in b.made]
    out += ["", "## Checks"]
    for g, title in GROUPS:
        cs = [c for c in b.checks if c.group == g]
        if cs:
            out += ["", f"### {title}", ""] + [f"- {MARK[c.status]}: {c.label}. {c.detail}" for c in cs]
    guesses = [(x.name, k, v) for x in b.bom if not x.shared for k, v in x.assumed.items()]
    if guesses:
        out += ["", "## Numbers we had to fill in", ""] + [f"- {n}, {k.removeprefix('specs.').replace('_', ' ')}: {v}" for n, k, v in guesses]
    if order := steps(b, db):
        out += ["", "## Build order", ""]
        for i, s in enumerate(order):
            wires = f" Wires: {', '.join(dict.fromkeys(n.net for n in s.wires))}." if s.wires else ""
            out.append(f"{i + 1}. **{s.title}.** {s.text}{wires}")
    if b.nets:
        out += ["", "## Wiring", "", "| Net | From | To | Note |", "|---|---|---|---|"]
        out += [f"| {n.net} | {_cell(part_name(b, n.from_part))}, {n.from_pin} | {_cell(part_name(b, n.to_part))}, {n.to_pin} | {n.note} |"
                for n in b.nets]  # fmt: skip
    return "\n".join(out) + "\n"


def rule_text(spec, r) -> str:
    when, then = label(spec, r.when), label(spec, r.then)
    lead = {"clock": f"At {int(r.value or 0) % 24}:{round((r.value or 0) % 1 * 60) % 60:02d}", "every": f"Every {r.value or 60:g} minutes"}.get(r.when)
    if r.is_ == "sets":
        return f"{when} turns {then} up and down."
    lead = lead or (f"When {when} is {r.is_} {r.value:g}" if r.value is not None and r.is_ != "on" else f"When {when} says yes")
    lead += "".join(f", and only if {too(spec, a)}" if a.when != "clock" else f", and only {too(spec, a)}" for a in r.also)
    return f"{lead}: {then}" + (f" for {_long(r.seconds)}" if r.seconds else "") + "."


def _long(seconds: float) -> str:
    return f"{seconds / 3600:.3g} hours" if seconds >= 5400 else f"{seconds:g} seconds"


def _span(minutes: float) -> str:
    return f"{minutes / 1440:.0f} days" if minutes >= 2880 else f"{minutes:.1f} min"


def _cell(s: str) -> str:
    return s.replace("|", "/")
