"""The parts of parts_db/ as entries of this list, so one search covers both."""

from __future__ import annotations

from ..db import default_db
from ..schemas import Part
from .item import Item

KIND = {
    "motor": "bldc",
    "gearmotor": "gearmotor",
    "servo": "servo",
    "arm": "other",
    "battery": "battery",
    "pack": "battery",
    "prop": "propeller",
    "driver": "motor_driver",
    "encoder": "encoder",
    "fc": "flight",
    "gnss": "gnss",
    "compass": "sensor",
    "lidar": "sensor",
    "range_sensor": "sensor",
    "flow_sensor": "sensor",
    "mcu": "board",
    "radio": "radio",
    "receiver": "radio",
    "regulator": "regulator",
    "converter": "regulator",
    "psu": "regulator",
    "chassis": "chassis",
    "servo_bus": "motor_driver",
    "controller": "motor_driver",
    "airframe": "chassis",
    "frame": "chassis",
    "panel": "battery",
}
WORDS = (
    ("display", "display"),
    ("servo", "servo"),
    ("light", "led"),
    ("lights", "led"),
    ("relay", "relay"),
    ("buzzer", "sound"),
    ("speaker", "sound"),
    ("button", "switch"),
    ("keypad", "switch"),
    ("pump", "other"),
    ("spin", "motor"),
    ("push", "actuator"),
    ("step", "stepper"),
)


UNITS = {
    "mah": "mAh",
    "wh": "Wh",
    "ma": "mA",
    "a": "A",
    "v": "V",
    "mm": "mm",
    "in": "in",
    "g": "g",
    "rpm": "rpm",
    "kv": "KV",
    "nm": "N·m",
    "kgcm": "kg·cm",
    "hz": "Hz",
    "cpr": "CPR",
    "w": "W",
}


def _kind(p: Part) -> str:
    if p.category in KIND:
        return KIND[p.category]
    if p.category == "module":
        return next((k for w, k in WORDS if w in p.provides), "sensor" if p.links and all(x.bus in ("i2c", "analog") for x in p.links) else "other")
    return "other"


def known() -> list[Item]:
    out = []
    for p in default_db().parts.values():
        if not p.price_usd and not p.mass_g:  # comes with another part
            continue
        specs = {}
        if p.supply:
            specs["Supply voltage"] = f"{p.supply.v_min:g} V – {p.supply.v_max:g} V"
            specs["Current"] = f"{p.supply.typ_ma:g} mA, at most {p.supply.peak_ma:g} mA"
        for k, v in p.specs.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and (unit := next((u for u in UNITS if k.endswith(f"_{u}") or k == u), None)):
                label = k.removesuffix(unit).strip("_").replace("_", " ") or unit
                specs[label[0].upper() + label[1:]] = f"{v:g} {UNITS[unit]}"
            elif k in ("connector", "chemistry", "mount", "protocol", "interface", "shaft") and isinstance(v, str):
                specs[k[0].upper() + k[1:]] = v
        d = p.dimensions_mm
        out.append(
            Item(
                id=p.id,
                name=p.name,
                kind=_kind(p),
                maker=p.manufacturer,
                specs=specs,
                size_mm=[d.l, d.w, d.h] if d else None,
                grams=p.mass_g,
                usd=None if p.price_usd is None else round(p.price_usd / p.pack_qty, 2),
                url=str(p.vendor_url),
                worked_out=[k for k in p.assumed if k in ("dimensions_mm", "mass_g")],
                source="bonkbuild",
                checked=p.price_checked,
            )
        )
    return out
