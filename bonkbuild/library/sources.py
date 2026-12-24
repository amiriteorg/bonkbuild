"""Where the parts come from. Each function reads one source and gives back what it found, as facts with a link, never their texts."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import urllib.error
from collections.abc import Callable
from math import pi
from pathlib import Path

from .item import KINDS, Item, amounts
from .more import CUBE, GENS, IFLIGHT, SAMESKY, SERVOCITY, boards, cubemars, gensace, iflight, samesky, servocity
from .sea import BLUE, bluerobotics
from .shops import GO, GOBILDA, THOBBY, TMOTOR, dynamixel, gobilda, plain, thobby, tmotor
from .stock import BOLTS, FASTENERS, fasteners, profiles
from .stores import DFROBOT, EASY, LEE, MAGNETS, MOTEDIS, NKON, VOLTAIC, carbon, cells, dfrobot, magnets, motedis, solar, springs
from .web import Web
from .xlsx import rows

# ------------------------------------------------------------------------------------------- standards

BD = "https://raw.githubusercontent.com/gumyr/bd_warehouse/main/src/bd_warehouse/data/"
STEEL = 7.85e-3  # g/mm³
SCREWS = {  # file, standard: name, head, drive, "in" when the head sinks in
    ("socket_head_cap", "iso4762"): ("ISO 4762 socket head screw", "cylinder", "hex key"),
    ("button_head", "iso7380_1"): ("ISO 7380-1 button head screw", "button", "hex key"),
    ("countersunk_head", "iso10642"): ("ISO 10642 countersunk screw", "flat", "hex key"),
    ("countersunk_head", "iso14581"): ("ISO 14581 countersunk screw", "flat", "Torx"),
    ("countersunk_head", "iso7046"): ("ISO 7046 countersunk screw", "flat", "Phillips"),
    ("pan_head", "iso14583"): ("ISO 14583 pan head screw", "pan", "Torx"),
    ("hex_head", "iso4017"): ("ISO 4017 hex head bolt, thread to the head", "hex", "wrench"),
    ("hex_head", "iso4014"): ("ISO 4014 hex head bolt", "hex", "wrench"),
}
NUTS = {
    ("hex_nut", "iso4032"): "ISO 4032 hex nut",
    ("hex_nut", "iso4035"): "ISO 4035 thin hex nut",
    ("domed_cap_nut", "din1587"): "DIN 1587 cap nut",
    ("hex_nut_with_flange", "din1665"): "DIN 1665 flange nut",
    ("square_nut", "din557"): "DIN 557 square nut",
}
WASHERS = {"iso7089": "ISO 7089 washer", "iso7093": "ISO 7093 large washer", "iso7094": "ISO 7094 extra large washer"}
SIZES = r"M(?:1\.6|2|2\.5|3|4|5|6|8|10|12|16|20)-"
LONGEST = {"M1.6": 16, "M2": 20, "M2.5": 25, "M3": 40, "M4": 60, "M5": 80, "M6": 100}


def standards(web: Web) -> tuple[str, list[Item]]:
    """Screws, nuts, washers, inserts, bearings, rings and seals, from the tables of bd_warehouse (Apache-2.0)."""

    def table(name: str) -> list[dict[str, str]]:
        data = csv.DictReader(io.StringIO(web.text(f"{BD}{name}.csv")), restkey="-", restval="")
        return [{(k or "Size").strip(): v.strip() for k, v in r.items() if isinstance(v, str)} for r in data]

    page = "https://github.com/gumyr/bd_warehouse"
    out: list[Item] = []
    lengths = {r["Screw_Type"]: [float(x) for x in r["Nominal_Sizes"].split(",")] for r in table("nominal_screw_lengths")}
    holes = {r["Size"]: r["Normal"] for r in table("clearance_hole_sizes")}
    taps = {r["Size"]: r["Soft"] for r in table("tap_hole_sizes")}

    def thread(size: str) -> tuple[str, float, float]:
        m, _, pitch = size.partition("-")
        return m, float(m[1:]), float(pitch.split("-")[0])

    for (file, std), (name, head, drive) in SCREWS.items():
        for r in table(f"{file}_parameters"):
            if not re.match(SIZES, r["Size"]) or not r.get(f"{std}:k"):
                continue
            m, d, pitch = thread(r["Size"])
            wide, high = float(r.get(f"{std}:dk") or r.get(f"{std}:s") or 0), float(r[f"{std}:k"])
            if not wide:
                continue
            for long in lengths[std]:
                if not float(r[f"{std}:short"]) <= long <= min(float(r[f"{std}:long"]), LONGEST.get(m, 120)):
                    continue
                shaft = pi / 4 * (0.85 * d) ** 2 * (long - (high if head == "flat" else 0))
                cap = {"flat": pi / 12 * high * (wide**2 + wide * d + d**2), "hex": 0.866 * wide**2 * high, "button": pi / 4 * wide**2 * high * 0.65}.get(
                    head, pi / 4 * wide**2 * high * 0.85
                )
                specs = {"Thread": f"{m} × {pitch:g} mm", "Length": f"{long:g} mm", "Head": f"{head}, {wide:g} mm wide, {high:g} mm high", "Drive": drive}
                if r.get(f"{std}:s") and drive == "hex key" or drive == "wrench":
                    specs["Drive"] = f"{drive} {float(r[f'{std}:s']):g} mm"
                elif r.get(f"{std}:recess"):
                    specs["Drive"] = f"{drive} {r[f'{std}:recess']}"
                if m in holes:
                    specs["Hole to pass through"] = f"{holes[m]} mm"
                if r["Size"] in taps:
                    specs["Hole to cut a thread in"] = f"{taps[r['Size']]} mm"
                out.append(
                    Item(
                        id=f"{std.replace('_', '-')}-{m.lower()}x{long:g}",
                        name=f"{m} × {long:g} {name}",
                        kind="screw",
                        specs=specs,
                        round=True,
                        size_mm=[wide, wide, long if head == "flat" else long + high],
                        grams=round((shaft + cap) * STEEL, 2),
                        url=page,
                        worked_out=["grams"],
                    )
                )
    for (file, std), name in NUTS.items():
        for r in table(f"{file}_parameters"):
            if re.match(SIZES, r["Size"]) and r.get(f"{std}:m"):
                m, d, pitch = thread(r["Size"])
                s, h = float(r[f"{std}:s"]), float(r[f"{std}:m"])
                area = s * s if "square" in name else 0.866 * s * s
                out.append(
                    Item(
                        id=f"{std}-{m.lower()}",
                        name=f"{m} {name}",
                        kind="nut",
                        size_mm=[round(s if "square" in name else s * 1.155, 2), s, h],
                        specs={"Thread": f"{m} × {pitch:g} mm", "Across flats": f"{s:g} mm", "Height": f"{h:g} mm"},
                        url=page,
                        grams=round((area - pi / 4 * (0.9 * d) ** 2) * h * STEEL, 2),
                        worked_out=["grams"],
                    )
                )
    for r in table("plain_washer_parameters"):
        for std, name in WASHERS.items():
            if re.fullmatch(SIZES[:-1], r["Size"]) and r.get(f"{std}:d1"):
                a, b, h = (float(r[f"{std}:{k}"]) for k in ("d1", "d2", "h"))
                out.append(
                    Item(
                        id=f"{std}-{r['Size'].lower()}",
                        name=f"{r['Size']} {name}",
                        kind="washer",
                        round=True,
                        size_mm=[b, b, h],
                        url=page,
                        specs={"Hole": f"{a:g} mm", "Outside": f"{b:g} mm", "Thickness": f"{h:g} mm"},
                        grams=round(pi / 4 * (b * b - a * a) * h * STEEL, 3),
                        worked_out=["grams"],
                    )
                )
    for r in table("heatset_nut_parameters"):
        for maker in {k.split(":")[0] for k in r if ":" in k}:
            if re.match(SIZES, r["Size"]) and r.get(f"{maker}:m") and r.get(f"{maker}:s"):
                m, _, rest = r["Size"].partition("-")
                s, h = float(r[f"{maker}:s"]), float(r[f"{maker}:m"])
                specs = {"Thread": f"{m} × {rest.split('-')[0]} mm", "Outside": f"{s:g} mm", "Length": f"{h:g} mm"}
                if re.fullmatch(r"[\d.]+", r.get(f"{maker}:drill", "")):
                    specs["Hole in the plastic"] = f"{r[f'{maker}:drill']} mm"
                part, _, link = r.get(f"{maker}:part", "").partition("http")
                if part.strip(" ("):
                    specs["Part number"] = part.strip(" (")
                link = f"http{link.strip(' )')}" if link and "aliexpress" not in link else page
                out.append(
                    Item(
                        id=f"insert-{maker.lower().replace(' ', '-')}-{r['Size'].lower()}",
                        name=f"{m} × {h:g} threaded insert to melt into plastic",
                        kind="insert",
                        maker=maker,
                        round=True,
                        size_mm=[s, s, h],
                        specs=specs,
                        url=link,
                    )
                )
    for file, name in (
        ("single_row_deep_groove_ball_bearing", "Ball bearing"),
        ("single_row_capped_deep_groove_ball_bearing", "Sealed ball bearing"),
        ("single_row_angular_contact_ball_bearing", "Angular contact bearing"),
        ("single_row_tapered_roller_bearing", "Tapered roller bearing"),
    ):
        for r in table(f"{file}_parameters"):
            no = r.get("SKT:Designation", "").strip("*– ")
            if not no or not r.get("SKT:d"):
                continue
            d, big, b = float(r["SKT:d"]), float(r["SKT:D"]), float(r.get("SKT:B") or r["SKT:T"])
            b = float(r["SKT:T"]) if r.get("SKT:T") else b
            specs = {"Bore": f"{d:g} mm", "Outside diameter": f"{big:g} mm", "Width": f"{b:g} mm"}
            for k, label, unit in (("C", "Load while turning (C)", "kN"), ("C0", "Load at rest (C0)", "kN"), ("Speed-limit", "Speed limit", "rpm")):
                if v := r.get(f"SKT:{k}"):
                    specs[label] = f"{float(v):g} {unit}"
            kg = r.get("SKT:mass") or r.get("SKT:kg")
            out.append(
                Item(
                    id="bearing-" + re.sub(r"[^a-z0-9]+", "-", no.lower()).strip("-"),
                    name=f"{no} {name.lower()} {d:g} × {big:g} × {b:g} mm",
                    kind="bearing",
                    maker="SKF",
                    round=True,
                    size_mm=[big, big, b],
                    grams=round(float(kg) * 1000, 2) if kg else None,
                    specs=specs,
                    url=page,
                )
            )
    for file, name, where in (("din471", "DIN 471 retaining ring for a shaft", "Shaft"), ("din472", "DIN 472 retaining ring for a hole", "Hole")):
        for r in table(file):
            d = float(r["d1"])
            if d <= 60:
                wide = float(r["d3"]) + 2 * float(r["b"]) if where == "Shaft" else d
                out.append(
                    Item(
                        id=f"{file}-{d:g}",
                        name=f"{d:g} mm {name}",
                        kind="ring",
                        round=True,
                        size_mm=[round(wide, 1), round(wide, 1), float(r["s"])],
                        url=page,
                        grams=float(r["W"]),
                        specs={where: f"{d:g} mm", "Thickness": f"{r['s']} mm", "Groove diameter": f"{r['d2']} mm", "Groove width": f"{r['m']} mm"},
                    )
                )
    for r in table("o-ring_parameters"):
        a, w = float(r["iso3601:id"]), float(r["iso3601:w"])
        if a <= 120:
            out.append(
                Item(
                    id=f"oring-{r['Size']}",
                    name=f"O-ring {a:g} × {w:g} mm",
                    kind="oring",
                    round=True,
                    size_mm=[round(a + 2 * w, 2), round(a + 2 * w, 2), w],
                    url=page,
                    specs={"Inside": f"{a:g} mm", "Thickness": f"{w:g} mm", "Size code": f"ISO 3601 / AS568 {r['Size']}"},
                )
            )
    return "Standard sizes from bd_warehouse, Apache-2.0", out


# ------------------------------------------------------------------------------------------- electronics

JLC = "https://cdfer.github.io/jlcpcb-parts-database/jlcpcb-components.sqlite3"
SUBS: list[tuple[str, str, int]] = [  # words in "category/subcategory", our kind, how many to keep: the ones most in stock
    (r"brushed dc motor drivers|stepper motor driver|brushless dc|motor driver ics/", "motor_driver", 60),
    (r"wifi modules|bluetooth modules|lora modules|rf modules|rfid ics|gnss|gps", "radio", 40),
    (r"microcontrollers? \(mcu|microcontroller units", "mcu", 150),
    (r"battery management", "charger", 80),
    (r"voltage regulators|dc-dc converters", "regulator", 120),
    (r"power modules", "regulator", 50),
    (
        r"hall switches|linear hall|current sensors|position sensors|accelerometers|temperature|pressure sensors|ambient light|touch sensors|"
        r"humidity|gas sensors|attitude|gyro|microphones|thermistors|photo(?:resistors|transistors|diodes|interrupters)|"
        r"optical interrupters|color sensors|distance|time of flight",
        "sensor",
        45,
    ),
    (r"rotary encoders", "encoder", 60),
    (r"tactile|slide switches|toggle|rocker|limit switches|pushbutton|rotary switches|dip switches|multi-directional|potentiometers", "switch", 45),
    (
        r"usb connectors|wire to board|pin headers|female headers|ffc, fpc|screw terminal|pluggable|coaxial|dc power connectors|sim card|sd card|"
        r"board-to-board|audio connectors|battery connector|pogo|ethernet connectors|circular",
        "connector",
        60,
    ),
    (r"power relays|signal relays|solid state relays", "relay", 50),
    (r"led indication|rgb leds|infrared led|ultraviolet", "led", 40),
    (r"oled|lcd|segment displays|display", "display", 40),
    (r"buzzers|speakers|vibration motors$", "sound", 40),
    (r"mosfets|bipolar|darlington|igbt|digital transistors", "transistor", 70),
    (r"schottky|zener|switching diodes|bridge rect|general purpose|fast recovery|esd and surge", "diode", 50),
    (r"^crystals.*/crystal", "crystal", 40),
    (r"fuses|fuseholders", "fuse", 40),
    (r"power inductors|inductors \(smd\)", "inductor", 60),
    (r"electrolytic|tantalum", "capacitor", 60),
    (r"current sense resistors", "resistor", 40),
    (r"antennas", "radio", 30),
    (r"led drivers", "chip", 50),
    (
        r"operational amp|comparators$|current sense amp|audio amplifiers|instrumentation amp|analog to digital|digital to analog|can transceivers|"
        r"rs-485|rs232|usb converters|ethernet transceivers|i/o expanders|real time clocks|eeprom|nor flash|nand flash|sram|shift registers|logic gates|"
        r"level shifters|multiplexers|optoisolators/|gate drivers|voltage reference|supervisor|timers|audio interface|digital isolators|"
        r"programmable logic|digital potentiometers",
        "chip",
        35,
    ),
]


def jlc(web: Web, folder: Path | None = None) -> tuple[str, list[Item]]:
    """Chips, modules and connectors in stock at JLCPCB and LCSC, from the open database of CDFER and yaqwsx (MIT)."""
    file = web.save(JLC, (folder or Path(".")) / "jlc.sqlite3")
    db = sqlite3.connect(f"file:{file}?mode=ro", uri=True)
    groups = db.execute("SELECT DISTINCT category, subcategory FROM jlc_components WHERE category != '' OR subcategory != ''").fetchall()
    out: dict[str, Item] = {}
    cols = "lcsc, mfr, package, manufacturer, datasheet, price, attributes, description, basic"
    for cat, sub in groups:
        hit = next(((k, n) for rx, k, n in SUBS if re.search(rx, f"{cat}/{sub}".lower())), None)
        if not hit:
            continue
        for row in db.execute(
            f"SELECT {cols} FROM jlc_components WHERE category=? AND subcategory=? AND stock >= 50 ORDER BY basic DESC, stock DESC LIMIT ?", (cat, sub, hit[1])
        ):
            if i := _chip(row, hit[0], sub):
                out[i.id] = i
    for kind, sub in (("resistor", "Chip Resistor - Surface Mount"), ("capacitor", "Multilayer Ceramic Capacitors MLCC - SMD/SMT")):
        for row in db.execute(f"SELECT {cols} FROM jlc_components WHERE subcategory=? AND (basic=1 OR preferred=1) AND stock >= 50", (sub,)):
            if i := _chip(row, kind, sub):
                out[i.id] = i
    return "Parts in stock at JLCPCB and LCSC, from the database of CDFER and yaqwsx, MIT", list(out.values())


CODES = {"0201": (0.6, 0.3), "0402": (1.0, 0.5), "0603": (1.6, 0.8), "0805": (2.0, 1.25), "1206": (3.2, 1.6), "1210": (3.2, 2.5), "2512": (6.4, 3.2)}


def _chip(row: tuple, kind: str, sub: str) -> Item | None:
    no, mfr, package, maker, sheet, price, attrs, about, basic = row
    try:
        specs = {str(k)[:48]: str(v)[:80] for k, v in json.loads(attrs or "{}").items() if v not in ("", "-", None) and "Operating Temp" not in str(k)}
        usd = float(price.split(",")[0].split(":")[1])
    except (ValueError, IndexError, AttributeError):
        return None
    package, size = re.sub(r"[^\x00-\x7f]+", "", package.replace("插件", "Through hole").replace("贴片", "SMD")).strip(" ,"), None
    if m := re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)(?:\s*[x×*]\s*(\d+(?:\.\d+)?))?\s*(?:mm|\)|$)", package):
        size = [float(v) for v in m.groups() if v]
    if package in CODES:
        specs["Size"] = f"{CODES[package][0]:g} × {CODES[package][1]:g} mm"
    elif size and max(size) < 120:
        specs["Size"] = " × ".join(f"{v:g}" for v in size) + " mm"
    specs = {"Package": package} | specs if package.strip("-") else specs
    if basic:
        specs["At JLCPCB"] = "basic part, no extra fee"
    what = re.sub(r" ?\(.*?\)| ICs?$| - .*$", "", sub).strip()
    what = what[:-1] if what.endswith("s") and not what.endswith(("ss", "us")) else what
    three = size if size and len(size) == 3 and max(size) < 120 else None
    return Item(
        id=f"lcsc-c{no}",
        name=f"{mfr} {' '.join(w.lower() if re.fullmatch('[A-Z][a-z]+', w) else w for w in what.split())}",
        kind=kind,
        maker=maker,
        specs=specs,
        size_mm=three,
        usd=round(usd, 4),
        url=f"https://www.lcsc.com/product-detail/C{no}.html",
        datasheet=sheet if sheet.startswith("https://") else sheet.replace("http://", "https://", 1),
    )


# ------------------------------------------------------------------------------------------- Pololu

POLOLU = "https://www.pololu.com"
ROOTS = (22, 9, 7, 64, 321, 25, 21, 19, 20, 89, 13, 14, 8, 118, 135, 136, 334)
CATS = [  # words in the path of its categories: our kind, the first that fits
    (r"battery (?:holder|box|contact|strap)|servo horn", "other"),
    (r"linear actuator", "actuator"),
    (r"stepper motor driver|motor driver|motor controller|servo controller|motion control|tic stepper", "motor_driver"),
    (r"encoder", "encoder"),
    (r"motor bracket|bracket", "bracket"),
    (r"mounting hub|shaft adapter|wheel adapter|coupler", "hub"),
    (r"caster|wheels|tracks", "wheel"),
    (r"stepper motor", "stepper"),
    (r"rc servos|servos", "servo"),
    (r"gearmotor|gearbox|gear motor|geared (?:\w+ )?motor", "gearmotor"),
    (r"brushless", "bldc"),
    (r"\bmotors", "motor"),
    (r"charger", "charger"),
    (r"regulator|power suppl|wall power", "regulator"),
    (r"batter", "battery"),
    (r"relay|power switch", "relay"),
    (r"display|lcd", "display"),
    (r"\bleds?\b", "led"),
    (r"sensor|gyro|accelerometer|lidar|range finder", "sensor"),
    (r"wireless|radio|bluetooth|wixel", "radio"),
    (r"gps", "gnss"),
    (r"programmer|tools", "tool"),
    (r"nuts", "nut"),
    (r"standoff|spacer", "standoff"),
    (r"screws|bolts", "screw"),
    (r"washer", "washer"),
    (r"ball bearing|bearing", "bearing"),
    (r"gears|pulley|belt", "gear"),
    (r"connector|header|terminal|crimp", "connector"),
    (r"cable|wire", "cable"),
    (r"switch|button|potentiometer", "switch"),
    (r"speaker|buzzer", "sound"),
    (r"chassis", "chassis"),
    (r"controller|arduino|raspberry|development board|programmable", "board"),
    (r"resistor", "resistor"),
    (r"capacitor", "capacitor"),
    (r"fuse", "fuse"),
]
SKIP = r"t-shirt|laser cut|services|sticker|poster|book|pencil|bundle|clearance|new products|dvd"


def pololu(web: Web, say: Callable[[str], None] = lambda _: None) -> tuple[str, list[Item]]:
    """Motors, encoders, drivers, sensors and hardware from the specification tables of Pololu."""
    todo, seen, ids = [f"/category/{n}/" for n in ROOTS], set(), set()
    while todo:
        at = todo.pop()
        no = at.split("/")[2]
        if no in seen:
            continue
        seen.add(no)
        try:
            page = web.text(f"{POLOLU}{at.rstrip('/') if at.count('/') > 3 else f'/category/{no}'}")
        except urllib.error.HTTPError:
            continue
        path = plain((re.findall(r'id="breadcrumbs".*?</h2>', page, re.S) or [""])[0]) + plain((re.findall(r"<h1.*?</h1>", page, re.S) or [""])[0])
        if re.search(SKIP, path.lower()):
            continue
        body = page.split('id="breadcrumbs"')[-1].split("Related Products")[0].split("Related categories")[0]
        ids |= set(re.findall(r'href="/product/(\d+)"', body))
        todo += [c for c in re.findall(r'href="(/category/\d+/[a-z0-9-]+)"', body) if c.split("/")[2] not in seen]
    say(f"{len(seen)} categories, {len(ids)} products")
    out = []
    for n, no in enumerate(sorted(ids, key=int)):
        try:
            if i := _pololu(no, web.text(f"{POLOLU}/product/{no}/specs")):
                out.append(i)
        except urllib.error.HTTPError:
            continue
        if n % 100 == 99:
            say(f"{n + 1} of {len(ids)}")
    return "Specification tables of Pololu", out


def _pololu(no: str, page: str) -> Item | None:
    name = plain((re.findall(r'<h1[^>]*id="page_title".*?</h1>', page, re.S) or [""])[0])
    path = plain((re.findall(r'id="breadcrumbs".*?</h2>', page, re.S) or [""])[0].partition(">")[2]).lower()
    if not name or re.search(SKIP, f"{path} {name.lower()}") or re.search(r"discontinued", page.split('id="breadcrumbs"')[-1][:6000], re.I):
        return None
    specs: dict[str, str] = {}
    for k, v in re.findall(r"<tr class='(?:even|odd)'>\s*<th>(.*?)</th>\s*<td>(.*?)</td>", page, re.S):
        k, v = plain(k).rstrip(":").rstrip("?"), plain(v)
        if k and v and len(v) <= 100 and k not in specs:
            specs[k] = {"Y": "yes", "N": "no"}.get(v, v)
    if not specs:
        return None
    last = [p.strip() for p in path.split("»") if p.strip()]
    kind = next((k for text in (*(last[-1:]), name.lower(), path) for rx, k in CATS if re.search(rx, text)), "other")
    if re.search(r"\bcables?\b|\bwires?\b", name.lower()) and kind in ("motor_driver", "servo", "encoder", "gearmotor", "stepper"):
        kind = "cable"
    said = name.lower()  # what the name says plainly beats the shelf it stands on
    kind = next((k for rx, k in (
        (r"robot(?: kit)?\b.*(?:motors\)|kit|assembled)|\brobot kit", "chassis"), (r"machine screw", "screw"),
        (r"gps receiver", "gnss"), (r"\bgearmotor (?:with|\d)|gearmotor,|gearmotor$", "gearmotor"),
    ) if re.search(rx, said)), kind)  # fmt: skip
    price = re.search(r'"price":"([\d.]+)","priceCurrency":"USD"', page) or re.search(r"class=[\"']?(?:unit_)?price[^>]*>\s*\$?([\d.]+)", page)
    grams = next((lo for x, lo, _ in amounts(specs.pop("Weight", "")) if x == "g"), None)
    size, is_round = _size(specs.pop("Size", ""))
    if kind == "stepper" and not size and (m := re.search(r"\b(\d{2})×(\d+(?:\.\d+)?)mm", name)):
        size = [float(m[1]), float(m[1]), float(m[2])]  # they name a stepper after its square face and its length
    return Item(
        id=f"pololu-{no}",
        name=name,
        kind=kind,
        maker="Pololu" if "pololu" in name.lower() or "gearmotor" in kind else "",
        specs=specs,
        size_mm=size,
        round=is_round,
        grams=round(grams, 2) if grams else None,
        usd=float(price[1]) if price else None,
        url=f"{POLOLU}/product/{no}",
    )


def _size(text: str) -> tuple[list[float] | None, bool]:
    """`37D × 70L mm`, `10 × 12 × 26 mm` or `0.9″ × 0.6″ × 0.2″`."""
    k = 1.0 if "mm" in text else 25.4 if re.search(r"″|\"|in\b", text) else 0
    first = re.split(r"mm|\(", text)[0] if "mm" in text else text
    v = [float(x) * k for x in re.findall(r"\d+(?:\.\d+)?", first)]
    if not k or not 2 <= len(v) <= 3 or max(v) > 3000:
        return None, False
    if re.search(r"\d ?D\b|⌀|diam", text):
        return [round(v[0], 2), round(v[0], 2), round(v[-1], 2)], True
    return ([round(x, 2) for x in v] if len(v) == 3 else None), False


# ------------------------------------------------------------------------------------------- propellers


def apc(web: Web) -> tuple[str, list[Item]]:
    """Every propeller APC makes, from the data file on its download page."""
    page = "https://www.apcprop.com/technical-information/file-downloads/"
    links = re.findall(r'href="(https://www\.apcprop\.com/[^"]*PROP-DATA-FILE_\d+\.xlsx)"', web.text(page))
    if not links:
        raise ValueError("the data file isn't on the page any more")
    table = rows(web.get(max(links)))["PRODUCT LIST"]
    names = {v.strip(): k for k, v in table[0].items()}
    col = lambda r, k: r.get(names.get(k, ""), "").strip()  # noqa: E731
    out = []
    for r in table[1:]:
        try:
            across, pitch = float(col(r, "Diameter (INCHES)")), float(col(r, "Pitch (INCHES)"))
        except ValueError:
            continue
        name, inch = col(r, "Product Name"), lambda s: next((lo for x, lo, _ in amounts(s.replace(" in.", " in")) if x == "mm"), None)
        shaft, hub, thick = (r.get(names.get(k, ""), "") for k in ("Shaft Diameter", "Hub Diameter", "Hub Thickness"))
        specs = {
            "Diameter": f"{across:g} in",
            "Pitch": f"{pitch:g} in",
            "Shaft hole": shaft,
            "Hub": f"{hub.rstrip('.')} × {thick.rstrip('.')}",
            "Use": col(r, "Categories")[:80],
        }
        ounces = re.search(r"([\d.]+) ?oz", col(r, "Weight"))
        high = inch(thick)
        out.append(
            Item(
                id="apc-" + re.sub(r"[^a-z0-9]+", "-", col(r, "Product Code (SKU)").lower()).strip("-"),
                name=f"APC {name} propeller",
                kind="propeller",
                maker="APC",
                specs={k: v for k, v in specs.items() if v and "NA" not in v},
                size_mm=[round(across * 25.4, 1)] * 2 + [round(high, 1)] if high else None,
                round=True,
                grams=round(float(ounces[1]) * 28.35, 1) if ounces else None,
                usd=round(float(col(r, "Price ($)") or 0), 2) or None,
                url="https://www.apcprop.com/",
            )
        )
    return "APC propeller data file", out


ALL: dict[str, Callable[..., tuple[str, list[Item]]]] = {
    "standards": standards,
    "jlc": jlc,
    "pololu": pololu,
    "gobilda": gobilda,
    "tmotor": tmotor,
    "thobby": thobby,
    "dynamixel": dynamixel,
    "apc": apc,
    "boards": boards,
    "gensace": gensace,
    "iflight": iflight,
    "cubemars": cubemars,
    "samesky": samesky,
    "servocity": servocity,
    "profiles": profiles,
    "fasteners": fasteners,
    "motedis": motedis,
    "dfrobot": dfrobot,
    "springs": springs,
    "magnets": magnets,
    "cells": cells,
    "carbon": carbon,
    "solar": solar,
    "bluerobotics": bluerobotics,
}
LINKS = {
    "standards": "https://github.com/gumyr/bd_warehouse",
    "jlc": "https://github.com/CDFER/jlcpcb-parts-database",
    "pololu": POLOLU,
    "gobilda": GOBILDA,
    "tmotor": TMOTOR,
    "thobby": THOBBY,
    "dynamixel": "https://emanual.robotis.com/docs/en/dxl/",
    "apc": "https://www.apcprop.com/technical-information/file-downloads/",
    "boards": "https://github.com/platformio",
    "gensace": GENS,
    "iflight": IFLIGHT,
    "cubemars": CUBE,
    "samesky": SAMESKY,
    "servocity": SERVOCITY,
    "profiles": BOLTS,
    "fasteners": FASTENERS,
    "motedis": MOTEDIS,
    "dfrobot": DFROBOT,
    "springs": LEE,
    "magnets": MAGNETS,
    "cells": NKON,
    "carbon": EASY,
    "solar": VOLTAIC,
    "bluerobotics": BLUE,
}
assert {k for _, k, _ in SUBS} | {k for _, k in CATS} | {k for _, k in GO if k} <= set(KINDS)
