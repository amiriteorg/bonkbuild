"""Steel sections and tubes, extrusions, pins, set screws, wood screws and special nuts: sizes from standards, out of two open tables."""

from __future__ import annotations

import csv
import re
from math import pi

from .item import Item
from .web import Web

BOLTS = "https://github.com/boltsparts/boltsparts"
FASTENERS = "https://github.com/shaise/FreeCAD_FastenersWB"
_B = "https://raw.githubusercontent.com/boltsparts/boltsparts/HEAD/data/"
_F = "https://raw.githubusercontent.com/shaise/FreeCAD_FastenersWB/master/FsData/"
STEEL = 7.85e-3  # g/mm³
WIDEST = 200  # mm. What people build at home with
CORNER = 1 - pi / 4  # what a rounded corner leaves of its square

# ------------------------------------------------------------------------------------------- steel sections

SECTIONS = {  # file: name, standard, columns
    "profile_hollow/hollow_circle": ("Round steel tube (pipe)", "EN 10210-2", ("D", "t")),
    "profile_hollow/hollow_square": ("Square steel tube (box section)", "EN 10210-2", ("b", "t", "ri", "ro")),
    "profile_hollow/hollow_rectangular": ("Rectangular steel tube (box section)", "EN 10210-2", ("h", "b", "t", "ri", "ro")),
    "profile_i/ibeam_ipe": ("IPE steel beam", "DIN 1025-5", ("h", "b", "tw", "tf", "r")),
    "profile_i/ibeam_hea": ("HEA steel beam", "DIN 1025-3", ("h", "b", "tw", "tf", "r")),
    "profile_i/ibeam_heb": ("HEB steel beam", "DIN 1025-2", ("h", "b", "tw", "tf", "r")),
    "profile_c/cbeam_upe": ("UPE steel channel", "DIN 1026-2", ("h", "b", "tw", "tf", "r")),
    "profile_l/lbeam_lnp_equal": ("Steel angle", "EN 10056-1", ("a", "t", "r1", "r2")),
}
SLOTS = {"tslot20x20": ("T-slot", 20, 20), "vslot20x20": ("V-slot", 20, 20), "vslot20x40": ("V-slot", 20, 40), "vslot20x60": ("V-slot", 20, 60)}
SLOTS |= {"vslot20x80": ("V-slot", 20, 80)}


def section(v: dict[str, float]) -> tuple[float, float, float]:
    """Width, height and the area of the steel in mm²."""
    if "D" in v:
        return v["D"], v["D"], pi * (v["D"] - v["t"]) * v["t"]
    if "ro" in v:
        h = v.get("h", v["b"])
        return v["b"], h, 2 * v["t"] * (v["b"] + h - 2 * v["t"]) - 4 * CORNER * (v["ro"] ** 2 - v["ri"] ** 2)
    if "a" in v:
        return v["a"], v["a"], v["t"] * (2 * v["a"] - v["t"]) + CORNER * (v["r1"] ** 2 - 2 * v["r2"] ** 2)
    inner = 4 if v.get("inner", 4) == 4 else 2
    return v["b"], v["h"], 2 * v["b"] * v["tf"] + (v["h"] - 2 * v["tf"]) * v["tw"] + inner * CORNER * v["r"] ** 2


def profiles(web: Web) -> tuple[str, list[Item]]:
    out = []
    for file, (name, std, columns) in SECTIONS.items():
        for key, row in re.findall(r"^[\"']?([\w.\- ]+?)[\"']?\s*:\s*\[([^\]]+)\]", web.text(f"{_B}{file}.yaml"), re.M):
            v = dict(zip(columns, (float(x) for x in row.split(",")), strict=True))
            wide, high, area = section(v | ({"inner": 2} if "channel" in name else {}))
            if max(wide, high) > WIDEST:
                continue
            if "beam" in name or "channel" in name:
                called = f"{name.split()[0]} {high if 'HEA' not in name else round(float(re.sub(r'[^0-9.]', '', key))):g} {name.split(' ', 1)[1]}"
                walls = {"Web": f"{v['tw']:g} mm thick", "Flanges": f"{v['tf']:g} mm thick"}
            else:
                sides = f"{wide:g}" if "D" in v else f"{high:g} × {wide:g}"
                called, walls = f"{name} {sides} × {v['t']:g} mm", {"Wall": f"{v['t']:g} mm"}
            grams = round(area * 1000 * STEEL)
            out.append(
                Item(
                    id=re.sub(
                        r"[^a-z0-9.]+", "-", f"{file.rsplit('_', 1)[1] if 'hollow' in file else file.split('_', 2)[-1].replace('_', '-')}-{key}".lower()
                    ).strip("-"),
                    name=f"{called}, 1 m",
                    kind="profile",
                    size_mm=[1000, round(wide, 2), round(high, 2)],
                    specs={"Standard": std, **walls, "Steel in the section": f"{area:.0f} mm²", "Weight per metre": f"{grams / 1000:.2f} kg"},
                    grams=grams,
                    url=BOLTS,
                    worked_out=["grams"],
                )
            )
    known = web.text(f"{_B}extrusions.blt")
    for id, (slot, wide, high) in SLOTS.items():
        if f"id: {id}\n" in known:
            specs = {"Also called": f"{wide}{high} profile", "Material": "aluminium (aluminum)", "Slots": "on all sides"}
            out.append(
                Item(id=id, name=f"{slot} aluminium extrusion {wide} × {high} mm, 1 m", kind="profile", size_mm=[1000, wide, high], specs=specs, url=BOLTS)
            )
    return "Steel sections and extrusions from BOLTS, LGPL-2.1", out


# ------------------------------------------------------------------------------------------- pins and other fasteners


def tables(text: str) -> dict[str, list[dict[str, str]]]:
    """A file has several tables: one or more names, a row that says what is in the columns, then the rows."""
    out: dict[str, list[dict[str, str]]] = {}
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        rows = [r for r in csv.reader(block.strip().splitlines(), skipinitialspace=True) if r]
        names = []
        while rows and len(rows[0]) == 1 and re.match(r"(?:ISO|DIN)\d", rows[0][0]):
            names.append(rows.pop(0)[0])
        if rows:
            for n in names:
                out[n] = [dict(zip(rows[0], r, strict=False)) for r in rows[1:]]
    return out


def _lengths(t: dict[str, list[dict[str, str]]], std: str, size: str, most: float) -> list[float]:
    got = next((r for r in t[f"{std}range"] if r["Dia"] == size), None)
    if not got:
        return []
    _, a, b = list(got.values())[:3]
    if (a, b) == ("11", "13"):  # the table's way to say that it doesn't know
        return []
    first = next(iter(t[f"{std}length"][0]))
    return [x for r in t[f"{std}length"] if float(a) <= (x := float(r[first])) <= min(float(b), most)]


def fasteners(web: Web) -> tuple[str, list[Item]]:
    out: list[Item] = []

    def add(id: str, name: str, kind: str, size: list[float], specs: dict[str, str], volume: float | None, turned: bool = True) -> None:
        grams = round(volume * STEEL, 3 if volume * STEEL < 1 else 2) if volume else None
        size = [round(x, 2) for x in size]
        more = {"worked_out": ["grams"]} if grams else {}
        out.append(Item(id=id, name=name, kind=kind, size_mm=size, round=turned, specs=specs, grams=grams, url=FASTENERS, **more))

    def read(file: str) -> dict[str, list[dict[str, str]]]:
        return tables(web.text(f"{_F}{file}.csv"))

    def bare(size: str) -> float:
        return float(re.sub(r"[^\d.]", "", size))

    for std, name, note in (("ISO2338", "dowel pin", "not hardened"), ("ISO8734", "dowel pin, hardened", "hardened")):
        t = read(f"{std.lower()}def")
        for r in t[f"{std}def"]:
            d = float(r["d"])
            for long in _lengths(t, std, r["Dia"], 80) if d <= 12 else []:
                specs = {"Diameter": f"{d:g} mm", "Length": f"{long:g} mm", "Steel": note, "Tolerance": "m6 or h8" if std == "ISO2338" else "m6"}
                add(f"{std.lower()}-{d:g}x{long:g}", f"{d:g} × {long:g} mm ISO {std[3:]} {name}", "pin", [d, d, long], specs, pi / 4 * d * d * long)
    t = read("iso8752def")
    for r in t["ISO8752def"]:
        d, wide, wall = bare(r["Dia"]), float(r["d_1"]), float(r["s"])
        for long in _lengths(t, "ISO8752", r["Dia"], 60) if d <= 10 else []:
            specs = {"Hole": f"{d:g} mm", "Diameter before it goes in": f"{wide:g} mm", "Length": f"{long:g} mm", "Wall": f"{wall:g} mm"}
            add(
                f"iso8752-{d:g}x{long:g}", f"{d:g} × {long:g} mm ISO 8752 spring pin", "pin", [wide, wide, long], specs, pi * (wide - wall) * wall * long * 0.92
            )
    t = read("iso2341def")
    for r in t["ISO2341Bdef"]:
        d, head, high = float(r["d"]), float(r["d_k"]), float(r["k"])
        for long in _lengths(t, "ISO2341B", r["Dia"], 60) if d <= 12 else []:
            specs = {
                "Diameter": f"{d:g} mm",
                "Length under the head": f"{long:g} mm",
                "Head": f"{head:g} mm wide, {high:g} mm high",
                "Hole for a split pin": f"{r['d_l']} mm",
            }
            volume = pi / 4 * (d * d * long + head * head * high)
            add(f"iso2341-{d:g}x{long:g}", f"{d:g} × {long:g} mm ISO 2341 clevis pin with a head", "pin", [head, head, long + high], specs, volume)
    t = read("iso1234def")
    for r in t["ISO1234def"]:
        d = bare(r["Dia"])
        for long in _lengths(t, "ISO1234", r["Dia"], 63) if d <= 5 else []:
            specs = {"Hole": f"{d:g} mm", "Length": f"{long:g} mm", "Eye": f"{r['c']} mm wide, {r['b']} mm long"}
            add(
                f"iso1234-{d:g}x{long:g}",
                f"{d:g} × {long:g} mm ISO 1234 split pin (cotter pin)",
                "pin",
                [long + float(r["b"]), float(r["c"]), d],
                specs,
                None,
                False,
            )
    t = read("iso4026def")
    for r in t["ISO4026def"]:
        if "(" in r["Dia"] or (d := bare(r["Dia"])) > 12:
            continue
        for long in _lengths(t, "ISO4026", r["Dia"], 40):
            specs = {"Thread": f"{r['Dia']} × {r['P']} mm", "Length": f"{long:g} mm", "Drive": f"hex key {r['s']} mm", "End": "flat"}
            volume = pi / 4 * (0.9 * d) ** 2 * long - 0.866 * float(r["s"]) ** 2 * min(float(r["t"]), long / 2)
            add(f"iso4026-{r['Dia'].lower()}x{long:g}", f"{r['Dia']} × {long:g} ISO 4026 set screw (grub screw)", "screw", [d, d, long], specs, volume)
    t = read("iso7379def")
    for r in t["ISO7379def"]:
        for long in _lengths(t, "ISO7379", r["Dia"], 60) if bare(r["Dia"]) <= 10 else []:
            m, d, head, high, thread = bare(r["Dia"]), float(r["d1"]), float(r["d3"]), float(r["l3"]), float(r["l2"])
            specs = {
                "Thread": f"{r['Dia']} × {r['P']} mm, {thread:g} mm long",
                "Shoulder": f"{d:g} mm wide, {long:g} mm long",
                "Head": f"{head:g} mm wide, {high:g} mm high",
            }
            volume = pi / 4 * (d * d * long + head * head * high * 0.85 + (0.85 * m) ** 2 * thread)
            name = f"{r['Dia']} ISO 7379 shoulder screw, shoulder {d:g} × {long:g} mm"
            add(f"iso7379-{r['Dia'].lower()}x{long:g}", name, "screw", [head, head, long + high + thread], specs | {"Drive": f"hex key {r['SW']} mm"}, volume)
    t = read("din571def")
    for r in t["DIN571def"]:
        for long in _lengths(t, "DIN571", r["Dia"], 120):
            d, s, k, core = float(r["ds"]), float(r["s"]), float(r["k"]), float(r["d3"])
            specs = {"Diameter": f"{d:g} mm", "Length": f"{long:g} mm", "Drive": f"wrench {s:g} mm", "For": "wood"}
            volume = pi / 4 * ((d + core) / 2) ** 2 * long + 0.866 * s * s * k
            add(
                f"din571-{d:g}x{long:g}",
                f"{d:g} × {long:g} mm DIN 571 wood screw with a hex head (coach screw)",
                "screw",
                [s * 1.155, s, long + k],
                specs,
                volume,
            )
    t = read("din7996def")
    for r in t["DIN7996def"]:
        for long in _lengths(t, "DIN7996", r["Dia"], 80):
            d, wide, k, core = bare(r["Dia"]), float(r["dk"]), float(r["k"]), float(r["d3"])
            specs = {
                "Diameter": f"{d:g} mm",
                "Length": f"{long:g} mm",
                "Head": f"round, {wide:g} mm wide, {k:g} mm high",
                "Drive": f"Phillips PH{r['PH']}",
                "For": "wood",
            }
            volume = pi / 4 * (((d + core) / 2) ** 2 * long + wide * wide * k * 0.65)
            add(f"din7996-{d:g}x{long:g}", f"{d:g} × {long:g} mm DIN 7996 wood screw with a round head", "screw", [wide, wide, long + k], specs, volume)
    for r in read("iso7040def")["ISO7040def"]:
        m, s, h = bare(r["Dia"]), float(r["s_max"]), float(r["h_max"])
        if m <= 20 and "(" not in r["Dia"]:
            specs = {"Thread": f"{r['Dia']} × {r['P']} mm", "Across flats": f"{s:g} mm", "Height": f"{h:g} mm", "Holds by": "a nylon ring"}
            volume = (0.866 * s * s - pi / 4 * (0.9 * m) ** 2) * float(r["m_min"])
            add(f"iso7040-{r['Dia'].lower()}", f"{r['Dia']} ISO 7040 lock nut (nyloc)", "nut", [s * 1.155, s, h], specs, volume, False)
    for r in read("din315def")["DIN315def"]:
        if "(" not in r["Dia"] and bare(r["Dia"]) <= 12:
            wide, high, base = float(r["e"]), float(r["h"]), float(r["d2"])
            add(
                f"din315-{r['Dia'].lower()}",
                f"{r['Dia']} DIN 315 wing nut",
                "nut",
                [wide, base, high],
                {"Thread": f"{r['Dia']} × {r['P']} mm", "Across the wings": f"{wide:g} mm"},
                None,
                False,
            )
    t = read("din508def")
    for r in t["DIN508slotwidths"]:
        for slot, has in list(r.items())[1:]:
            if float(has) and bare(r["Dia"]) <= 12:
                e, high = (next(x for x in t[f"DIN508{k}"] if x["Dia"] == r["Dia"])[slot] for k in ("e", "h"))
                specs = {"Thread": r["Dia"], "Slot": slot, "Height": f"{high} mm"}
                add(
                    f"din508-{r['Dia'].lower()}x{bare(slot):g}",
                    f"{r['Dia']} DIN 508 T-slot nut for a {slot} slot",
                    "nut",
                    [float(e), float(e), float(high)],
                    specs,
                    None,
                    False,
                )
    return "Pins, set screws, wood screws and nuts from FreeCAD's Fasteners workbench, LGPL-2.1", out
