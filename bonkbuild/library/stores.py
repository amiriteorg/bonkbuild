"""Shops for what a machine is held, moved and fed with: extrusions, rails, lead screws, springs, magnets, carbon tubes, cells, solar panels, modules.

Like in more.py only facts are taken, as the page writes them, each with the link to its page. Prices in euros are turned into dollars.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from math import pi
from typing import Any

from .item import KINDS, Item
from .more import Say, _each, _first, _map, _rows, _slug, _whole
from .shops import plain
from .stock import STEEL
from .web import Web

ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"


def dollars(web: Web) -> float:
    """What a euro is worth today, from the European Central Bank."""
    m = re.search(r"currency='USD' rate='([\d.]+)'", web.text(ECB))
    if not m:
        raise ValueError("the bank's page has no dollar rate")
    return float(m[1])


def _facts(page: str, kind: str) -> dict[str, Any]:
    """What a page tells search engines about its product."""

    def walk(x: Any) -> Iterator[dict[str, Any]]:
        if isinstance(x, dict):
            if x.get("@type") == kind:
                yield x
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)

    for text in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", page, re.S):
        try:
            if found := max(walk(json.loads(text, strict=False)), key=len, default=None):
                return found
        except ValueError:
            continue
    return {}


def _words(page: str) -> list[str]:
    """Every piece of text between two tags, in order. Many shops put a name and its value next to each other."""
    return [w for w in (plain(x) for x in re.split(r"<[^>]+>", re.sub(r"<(script|style|svg).*?</\1>", " ", page, flags=re.S))) if w]


def _money(v: str) -> float | None:
    """`7,66`, `1.234,50`, `28.40`."""
    v = re.sub(r"[^\d.,]", "", v)
    v = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", v).replace(",", ".")
    try:
        return float(v) or None
    except ValueError:
        return None


def _comma(v: str) -> str:
    """`6,90mm` and `0,482 kg/m` as `6.90mm` and `0.482 kg/m`. For German shops, which never put a comma between thousands."""
    return re.sub(r"(?<=\d),(?=\d)", ".", v)


# ------------------------------------------------------------------------------------------- Motedis

MOTEDIS = "https://www.motedis.com"
MO = [  # words in the English name: our kind, the first that fits
    (r"filament|pet-?g\b|printing foil|\bpla\b|\bkit\b|sticker|voucher|sample|button ?box|buttkicker|seat|sim ?rac|steering|pedal|monitor"
     r"|configurator|test bench|^machining|M\d+, ?M\d+", ""),
    (r"\bcast[oe]r|\broller \d", "wheel"),
    (r"\btools?\b|key set|wrench|drill(?!ing)|\btaps?\b|reamer|clamp\b(?! ?ing profile)|calliper|caliper|gauge|display|saw", "tool"),
    (r"stepper|nema ?\d+ motor", "stepper"),
    (r"planetary gear ?box|gear ?box", "gear"),
    (r"limit switch|proximity|sensor", "switch"),
    (r"pneumatic|cylinder(?! ?(?:head|screw|pin))|solenoid|throttle|regulator|push-?in|valve|gripper|\bfitting|screw connection|\bslb\b"
     r"|pu (?:hose|straight)|hose", "pneumatic"),
    (r"linear (?:guide|ball|bearing|slide|plain)|profile(?:d)? rail|guide (?:rail|carriage)|carriage|precision shaft|supported rail|shaft (?:holder|support)"
     r"|trapezoidal|ball ?screw|lead ?screw|spindle|threaded nut housing|telescop|\blm\d+uu|sc[ej]?\d+uu|drylin", "linear"),
    (r"coupling", "hub"),
    (r"bearing(?! (?:steel|plate))", "bearing"),
    (r"timing belt|belt|pulley|spur gear|gear ?wheel|gear rack|pinion|sprocket|chain wheel", "gear"),
    (r"energy chain", "cable"),
    (r"\bt-?nut|slot(?:ted)? (?:block|nut)|slot stone|hammer|cleat|(?:square|flange|lock|cap|wing|hex\w*|threaded) (?:nut|plate)|^nut\b", "nut"),
    (r"\bsprings?\b(?! (?:washer|lock|ring|nut|ball))", "spring"),
    (r"castor|caster|\bwheel|roller\b|\broll\b", "wheel"),
    (r"hinge|articulated joint|\bjoint\b|pivot", "hinge"),
    (r"washer|spring ring|lock ring", "washer"),
    (r"retaining ring|circlip|adjusting ring|shaft collar", "ring"),
    (r"insert|sleeve with (?:internal|female) thread|rampa", "insert"),
    (r"spacer|distance (?:sleeve|bolt)|stand-?off", "standoff"),
    (r"dowel|cylinder pin|\bpin\b", "pin"),
    (r"screw|bolt|threaded (?:rod|pin)|set ?screw", "screw"),
    (r"bracket|connector|corner|angle(?! bar)|connection plate|mounting plate|holder|foundation|motor ?mount|gusset|base plate", "bracket"),
    (r"\bnuts?\b(?! (?:slot )?\d)", "nut"),
    (r"profile|tube|\bbar\b|\brod\b|pipe|angle bar|square bar|flat bar", "profile"),
    (r"foot|feet|handle|cap\b|cover|plug|knob|plate|sheet", "other"),
]


def motedis(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Aluminium extrusions and tubes, rails, lead screws, bearings, belts, castors, hinges and air fittings."""
    urls = [u.replace("/de/", "/en/") for u in _map(web, f"{MOTEDIS}/sitemap.xml") if re.fullmatch(rf"{MOTEDIS}/de/[^/]+", u)]
    rate = dollars(web)
    return "Product pages of Motedis", _each(urls, web, lambda u, p: [i] if (i := _motedis(u, p, rate)) else [], say)


def _motedis(url: str, page: str, rate: float) -> Item | None:
    facts = _facts(page, "Product")
    name = plain(str(facts.get("name", "")))
    name = re.sub(r"\bI-Typ\b", "I-type", re.sub(r"\bB-Typ\b", "B-type", name))
    kind = next((k for rx, k in MO if re.search(rx, name, re.I)), "")
    if not name or not kind or not facts.get("sku"):
        return None
    has: dict[str, str] = {}
    for p in facts.get("additionalProperty", []):
        k, v = plain(str(p.get("name", ""))).lstrip("- "), _comma(plain(str(p.get("value", ""))))
        if 1 < len(k) <= 48 and 0 < len(v) <= 100 and not re.search(r"^services?$|maker|deliver|note", k, re.I):
            has.setdefault(*_whole(k, v))
    weight = next((has.pop(k) for k in list(has) if re.match(r"(?:net |own )?weight\b", k, re.I)), "")
    cost = re.search(r"([\d.,]+)\s*€/(m|pcs)\b", plain(page[page.find("<h1") :][:9000]))  # without tax, for one of them or for one meter
    meter = bool(cost and cost[2] == "m")
    a_meter = bool(re.search(r"g ?/ ?m\b", weight))
    grams = _first(re.sub(r"/ ?(?:m|pc)", " ", weight), "g") if meter or not a_meter else None
    if not grams and isinstance(w := facts.get("weight"), dict) and w.get("unitCode") == "KGM" and not meter:
        grams = round(float(w.get("value") or 0) * 1000, 1) or None
    usd = _money(cost[1]) if cost else None
    if (rod := re.match(r"M(\d+) thread rod\b.*?(\d+) ?mm", name, re.I)) and grams and grams > pi / 4 * float(rod[1]) ** 2 * float(rod[2]) * STEEL * 1.05:
        grams = None  # no rod weighs more than a full bar of its size. One is listed with four times that
    if grams and grams < 50 and re.search(r"rod cylinder|bore", name, re.I):
        grams = None  # 19 g for a steel cylinder with two rods can't be right
    size = _motedis_size(name, has, kind, meter)
    made_up = ["usd"] if usd else []
    if not grams and size and meter and re.search(r"precision shaft.*steel", name, re.I):
        grams, made_up = round(pi / 4 * size[1] ** 2 * size[0] * STEEL, 1), [*made_up, "grams"]
    if meter and size:
        name += ", 1 m"
    return Item(id=f"motedis-{_slug(str(facts['sku']))}", name=name[:120], kind=kind, maker="Motedis", specs=has, size_mm=size,
                round=bool(size and re.search(r"round|shaft|spindle", name, re.I)), grams=grams, usd=round(usd * rate, 2) if usd else None,
                url=str(facts.get("url") or url), worked_out=made_up)  # fmt: skip


def _motedis_size(name: str, has: dict[str, str], kind: str, meter: bool) -> list[float] | None:
    n = r"(\d+(?:[.,]\d+)?)"
    if kind == "profile" and meter:
        if m := re.search(rf"\b{n} ?x ?{n}(?: ?x ?{n})?(?:mm|[LES])?\b", name):
            a, b = float(m[1].replace(",", ".")), float(m[2].replace(",", "."))
            return [1000, a, a] if re.search(r"round", name, re.I) else [1000, a, b]
        return None
    told = next((v for k, v in has.items() if re.match(r"diameter", k, re.I)), "") or (re.findall(r"shaft (\d+ ?mm)", name) or [""])[0]
    if kind == "linear" and meter and (d := _first(told, "mm")):
        return [1000, d, d]
    if kind == "bearing" and (m := re.search(rf"(?<![\d-]){n} ?x ?{n} ?x ?{n}", name)):
        a, b, c = (float(x.replace(",", ".")) for x in m.groups())
        return [max(a, b), max(a, b), c] if c < max(a, b) else None
    return next((s for k, v in has.items() if re.match(r"size|dimension", k, re.I) and (s := sides(v)[0])), None)


# ------------------------------------------------------------------------------------------- DFRobot

DFROBOT = "https://www.dfrobot.com"
DF = [  # words in its name or its shelf: our kind, the first that fits
    (r"\bkits?\b(?! (?:with|for) (?:motor|servo))|book|sticker|bundle|\bfilament|3d printer|discontinued|\bpack of|gift|course|toy|soldering|shirt"
     r"|keyboard|air mouse|flash drive|\bpack \(|components pack", ""),
    (r"accelerometer|magnetometer|oximeter|manometer|thermometer|hygrometer|gyro", "sensor"), (r"potentiometer|photoelectric switch", "switch"),
    (r"\d-digit", "display"), (r"\bplc\b", "board"), (r"(?:rj45|vga|\bdc\b|usb|type-c).*adapter(?! board)", "connector"),
    (r"connector|jumper|header|breadboard|terminal block", "connector"), (r"\bremote\b|transceiver|receiver|transmitter", "radio"),
    (r"meter\b|tester", "tool"), (r"\b(?:case|enclosure|holder|bracket|mount)\b", "bracket"), (r"\bcamera\b|sensor\b", "sensor"), (r"\brelays?\b", "relay"),
    (r"led strip|\bled (?:module|matrix|ring|string)", "led"), (r"\b(?:cable|wires?|cord)\b(?! to\b)", "cable"),
    (r"power (?:adapter|supply)|ups\b", "regulator"),
    (r"single board computer|\bshield\b|beetle|firebeetle|\blattepanda (?!.*(?:cable|case))|jetson|\bcontroller for", "board"), (r"pumps?\b|valve", "pump"),
]  # fmt: skip
SHELF = [  # their shelves
    (r"motor drivers?|stepper drivers?|servo drivers?|drivers? (?:&|and) controllers?", "motor_driver"),
    (r"servos?\b", "servo"), (r"stepper", "stepper"), (r"brushless", "bldc"), (r"dc motors?|gear ?motors?|metal gearmotor", "gearmotor"),
    (r"solenoid|actuator|linear", "actuator"), (r"pumps?|valves?", "pump"), (r"sensors?\b", "sensor"),
    (r"screens?|displays?|lcd|e-?ink|oled", "display"), (r"\bleds?\b", "led"), (r"batter", "battery"), (r"solar", "solar"),
    (r"power|dc-dc|regulator", "regulator"), (r"wireless|bluetooth|lora|zigbee|gps|gsm|rfid|xbee|wi-?fi", "radio"),
    (r"speakers?|audio|buzzer|mp3|voice", "sound"), (r"relays?", "relay"), (r"cables?|wires?", "cable"), (r"wheels?|tires?|tracks?", "wheel"),
    (r"headers?|connectors?|terminals?", "connector"), (r"switch|button|joystick|keypad", "switch"), (r"arduino|boards?|controllers?|microcontroller", "board"),
]  # fmt: skip


def dfrobot(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Sensors, displays, controller boards, small motors, pumps, solar chargers and other modules for makers."""
    urls = [u for u in _map(web, f"{DFROBOT}/sitemap.xml") if "/product-" in u]
    return "Specifications on the pages of DFRobot", _each(urls, web, lambda u, p: [i] if (i := _dfrobot(u, p)) else [], say)


def _said(text: str) -> dict[str, str]:
    """`Operating Voltage: 5V` and the like, one to a line."""
    has: dict[str, str] = {}
    for line in re.split(r"<(?:/?(?:tr|li|p|h\d|div|ul|table)|br)\b[^>]*>|\n", text):
        k, _, v = plain(line).replace("：", ":").partition(":")
        k, v = k.strip(" •-*·"), v.strip(" ;,").replace("～", "~")
        if 1 < len(k) <= 40 and 0 < len(v) <= 100 and re.search(r"[a-z]", k, re.I) and "http" not in v:
            has.setdefault(*_whole(k, v))
    return has


def _dfrobot(url: str, page: str) -> Item | None:
    from .find import kinds

    facts = _facts(page, "Product")
    shelf = [plain(str(c.get("name", ""))) for c in _facts(page, "BreadcrumbList").get("itemListElement", [])][1:-1]
    name = re.sub(r"^Gravity: ?", "", plain(str(facts.get("name", ""))).replace("\\t", " ")).strip()
    offers = facts.get("offers") or {}
    usd = float((offers[0] if isinstance(offers, list) else offers).get("price") or 0) or None
    where = " / ".join(shelf)
    if not name or not usd or re.search(DF[0][0], f"{name} {where}", re.I):
        return None
    what = re.split(r"\b(?:for|with|based on|compatible)\b|\(", name)[0]
    clean = re.sub(r"<(script|style|svg).*?</\1>", " ", page, flags=re.S)
    at = [m.end() for m in re.finditer(r">\s*Specifications?\s*:?\s*<", clean)]
    has = _said(re.split(r">\s*(?:Shipping List|Resources?|Documents|Projects|Packing List)\s*<", clean[at[-1] :])[0][1:].partition(">")[2]) if at else {}
    kind = next((k for rx, k in DF[1:] if re.search(rx, what, re.I)), "") or (kinds(what) or [""])[0]
    if kind in ("", "motor", "other", "hub", "chip"):
        kind = next((k for s in reversed(shelf) for rx, k in SHELF if re.search(rx, s, re.I)), kind)
    if not kind or len(has) < 2:
        return None
    heavy = [re.sub(r" ?± ?[\d.]+", "", has.pop(k)) for k in list(has) if re.search(r"^(?:net |product |total )?w[ei]+ght", k, re.I)]
    grams = next((g for v in heavy if (g := _first(v, "g"))), None)
    size, is_round = next((s for k, v in has.items() if re.search(r"size|dimension", k, re.I) and not re.search(r"hole|screen|display|pitch|area", k, re.I)
                           and (s := sides(v))[0]), (None, False))  # fmt: skip
    if size and grams and grams > 9 * size[0] * size[1] * size[2] / 1000:
        size = None  # heavier than steel, so it is the size of something in it
    return Item(id=f"dfrobot-{_slug(str(facts.get('sku') or url.rsplit('-', 1)[1][:-5]))}", name=f"DFRobot {name}"[:120], kind=kind, maker="DFRobot",
                specs=has, size_mm=size, round=is_round, grams=grams, usd=usd, url=url)  # fmt: skip


_BY = r" ?(mm|cm|m|in|inch|\"|”)?(?: ?\([LWHDT]\))? ?[*x×✕X] ?"


def sides(v: str) -> tuple[list[float] | None, bool]:
    """`27mm×37mm/1.06×1.46"`, `Φ25 x 70 mm`, `19.3*16.3*6cm(L*W*H)`. Two sides alone are a board, and we don't guess how high it is."""
    n = r"(\d+(?:\.\d+)?)"
    if m := re.search(rf"[Φφ⌀ø] ?{n}{_BY}{n} ?(mm|cm)", v, re.I):
        k = 10.0 if m[4].lower() == "cm" else 1.0
        return [round(float(m[1]) * k, 2)] * 2 + [round(float(m[3]) * k, 2)], True
    m = re.search(rf"{n}{_BY}{n}{_BY}{n} ?(mm|cm|m\b|in|\"|”)?", v)
    unit = m and (m[6] or m[4] or m[2])
    if not m or not unit:
        return None, False
    k = {"mm": 1.0, "cm": 10.0, "m": 1000.0}.get(unit, 25.4)
    return [round(float(m[i]) * k, 2) for i in (1, 3, 5)], False


# ------------------------------------------------------------------------------------------- supermagnete

MAGNETS = "https://www.supermagnete.de"
SM = re.compile(r"/eng/[^/]*(?:magnets-(?:neodymium|ferrite)|cobalt|pot-magnets|magnet-systems|screw-on|eyelet-magnets|magnetic-sheet|magnetictape|cone-neo"
                r"|channel-magnets|adhesive-magnets|waterproof|magnetic-tape|metal-strips|counterparts)", re.I)  # fmt: skip


def magnets(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Magnets of neodymium and ferrite with the weight they hold, pot magnets, and what they stick to."""
    urls = [u for at in _map(web, f"{MAGNETS}/sitemap.xml") if "_items_" in at for u in _map(web, at) if SM.search(u)]
    rate = dollars(web)
    return "Technical data of supermagnete", _each(urls, web, lambda u, p: [i] if (i := _magnet(u, p, rate)) else [], say)


def _magnet(url: str, page: str, rate: float) -> Item | None:
    name = plain((re.findall(r"<title[^>]*>(.*?)</title>", page, re.S) or [""])[0]).split(" - ")[0]
    clean = re.sub(r"<(script|style|svg).*?</\1>", " ", page, flags=re.S)
    table = clean[clean.rfind("Technical data") :]
    has = {}
    for cells in _rows(table[: table.find("</table>") + 8]):
        if len(cells) == 2 and 1 < len(cells[0]) <= 48 and 0 < len(cells[1]) <= 100:
            has.setdefault(cells[0], _comma(cells[1]))
    no = has.pop("Article ID", "").split()[:1]
    for k in ("Attribute name", "Colour", "EAN"):
        has.pop(k, None)
    if not name or not no or len(has) < 3:
        return None
    grams = _first(has.pop("Weight", ""), "g")
    mm = {k.lower(): v for k in has if (v := _first(has[k], "mm"))}
    a = next((v for k, v in mm.items() if re.fullmatch(r"(?:pot |outer |outside )?diameter(?: d1?)?", k)), None)
    h = max((v for k, v in mm.items() if re.match(r"(?:total |pot )?height", k)), default=0) or mm.get("length")
    block = sides(has.get("Size", ""))[0] or []
    size = [a, a, h] if a and h else block if block else [v for k in ("length", "width", "height") if (v := mm.get(k))]
    cost = re.search(r"([\d.,]+)\s*(?:&nbsp;)?\s*EUR", plain(clean[clean.find("Price and rebate") :][:4000]))
    usd = _money(cost[1]) if cost else None
    name = re.sub(r"^Buy (?:the )?|, \d+ pcs\.?.*|\s*[|–].*", "", _comma(name))
    if has.get("Material") == "NdFeB" and "neodym" not in name.lower():
        name = f"Neodymium {name[:1].lower()}{name[1:]}"  # what people call it, and the page only says NdFeB
    return Item(id=f"magnet-{_slug(no[0])}", name=name[:1].upper() + name[1:120], kind="magnet", maker="supermagnete", specs=has,
                size_mm=[float(v) for v in size] if len(size) == 3 else None, round=bool(a and h), grams=grams, usd=round(usd * rate, 2) if usd else None,
                url=url, worked_out=["usd"] if usd else [])  # fmt: skip


# ------------------------------------------------------------------------------------------- Lee Spring

LEE = "https://www.leespring.com"
LS = {"compression": 800, "extension": 300, "torsion": 150}  # of thousands that differ by a tenth of a millimeter, evenly through the list
SPRING = {  # as on the page: as we call it, unit
    "Outside Diameter (mm)": ("Outside diameter", "mm"),
    "Free Length (mm)": ("Length without load", "mm"),
    "Wire Diameter (mm)": ("Wire", "mm"),
    "Rate (N/mm)": ("Stiffness", "N/mm"),
    "Hole Diameter (mm)": ("Fits in a hole of", "mm"),
    "Rod Diameter (mm)": ("Fits over a rod of", "mm"),
    "To Work Over Rod/Mandrel (mm)": ("Fits over a rod of", "mm"),
    "Solid Height (mm)": ("Length pressed flat", "mm"),
    "Load at Solid Height (N)": ("Force pressed flat", "N"),
    "Initial Tension (N)": ("Force to open it", "N"),
    "Max Load (N)": ("Most force", "N"),
    "Max Extended Length (mm)": ("Longest", "mm"),
    "Max Torque (N-mm)": ("Most torque", "N·mm"),
    "Length of Leg (mm)": ("Length of its legs", "mm"),
    "Body Length (mm)": ("Length of the coil", "mm"),
    "Material": ("Material", ""),
    "Total Coils": ("Coils", ""),
    "Ends": ("Ends", ""),
}


def springs(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Springs to press, pull and turn, with their stiffness and the most they take."""
    urls = []
    for sort, most in LS.items():
        have = [u for u in _map(web, f"{LEE}/sitemap_{sort}.xml") if u.endswith(("-music-wire", "-stainless-steel"))]
        urls += have[:: max(1, len(have) // most)]
    return "Specifications on the pages of Lee Spring", _each(urls, web, lambda u, p: [i] if (i := _spring(u, p)) else [], say)


def _spring(url: str, page: str) -> Item | None:
    words = _words(page)
    raw = {k: v for k, v in zip(words, words[1:], strict=False) if k in SPRING or k in ("Published Stock Code", "Product Type")}
    sort, no = raw.get("Product Type", ""), raw.get("Published Stock Code", "")
    if "Spring" not in sort or not no or "Outside Diameter (mm)" not in raw or "Rate (N/mm)" not in raw and "Torsion" not in sort:
        return None
    has = {}
    for k, (name, unit) in SPRING.items():
        v = raw.get(k, "")
        if v and (not unit or re.fullmatch(r"\d+(?:\.\d+)?", v) and float(v)):
            has[name] = f"{float(v):g} {unit}" if unit else v
    if "Torsion" in sort:  # the page calls both N/mm, but its own numbers only fit this way
        has |= {"Stiffness": f"{float(raw['Rate (N/mm)']):g} N·mm per degree"} if raw.get("Rate (N/mm)") else {}
        has |= {"Most torque": f"{float(raw['Max Torque (N-mm)']) / 1000:.3g} N·m"} if raw.get("Max Torque (N-mm)") else {}
    across = float(raw["Outside Diameter (mm)"])
    long = float(raw.get("Free Length (mm)") or raw.get("Body Length (mm)") or 0)
    wire, turns = float(raw.get("Wire Diameter (mm)") or 0), float(re.sub(r"[^\d.]", "", raw.get("Total Coils", "")) or 0)
    grams = round(pi / 4 * wire**2 * pi * (across - wire) * turns * STEEL, 3) if wire and turns else None  # without its hooks or arms
    word = f"{sort.lower()} {across:g} × {long:g} mm" if long else f"{sort.lower()} {across:g} mm wide"
    return Item(id=f"spring-{_slug(no)}", name=f"Lee Spring {no} {word}", kind="spring", maker="Lee Spring", specs=has,
                size_mm=[across, across, long] if long else None, round=True, grams=grams, url=url, worked_out=["grams"] if grams else [])  # fmt: skip


# ------------------------------------------------------------------------------------------- NKON

NKON = "https://www.nkon.nl"
NOT_A_CELL = re.compile(r"growatt|victron|pylon|thuisbatt|omvormer|deye|krimpkous|-hu\.|busbar|kabel|lader|charger|bms|solax|felicity|marstek|dyness|zendure"
                        r"|soldeerstrip|isolatie|epoxy|rayovac|reclaimed|b-grade|grade-b|empty|spacer|houder|doosje|mixed|roestig|bracket|beugel|foam"
                        r"|2x-keeppower", re.I)  # fmt: skip


def cells(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Single cells: round lithium ones, LiFePO4, NiMH and those that can't be charged again."""
    urls = [u for u in _map(web, f"{NKON}/media/sitemap/sitemap_eu.xml") if re.fullmatch(rf"{NKON}/en/[^/]+\.html", u) and not NOT_A_CELL.search(u)]
    rate = dollars(web)
    return "Specifications on the pages of NKON", _each(urls, web, lambda u, p: [i] if (i := _cell(u, p, rate)) else [], say)


CELL = {"Battery chemistry": ("Chemistry", ""), "Size": ("Size", ""), "Voltage": ("Voltage", "V"), "Typ. capacity - mAh": ("Capacity", "mAh"),
        "Min. capacity - mAh": ("Capacity at least", "mAh"), "Discharge current - A": ("Most current", "A"), "Battery version": ("Top", ""),
        "Circuit protection": ("Protection", ""), "Diameter in mm": ("Diameter", "mm"), "Height - mm": ("Height", "mm"), "Model": ("Model", "")}  # fmt: skip


def _cell(url: str, page: str, rate: float) -> Item | None:
    name = plain(str(_facts(page, "Product").get("name", ""))).lstrip("* ")
    words = _words(page)
    raw = {k: v for k, v in zip(words, words[1:], strict=False) if k in CELL or k in ("Weight", "Brand")}
    grams = _first(raw.get("Weight", ""), "g")
    has = {}
    for k, (word, unit) in CELL.items():
        v = raw.get(k, "")
        if v and len(v) <= 60 and v not in ("N/A", "-"):
            has[word] = v if not unit or re.search(r"[A-Za-z]", v) else f"{v} {unit}"
    if not name or "Chemistry" not in has or "Voltage" not in has or grams and grams > 7000:
        return None
    d, h = _first(has.get("Diameter", ""), "mm"), _first(has.get("Height", ""), "mm")
    if not d and (coin := re.fullmatch(r"(?:CR|LIR)?([12]\d)(\d\d)", has.get("Size", ""))):
        d, h = float(coin[1]), int(coin[2]) / 10  # CR2032 is 20 mm wide and 3.2 mm high
    if (code := re.fullmatch(r"([1-4]\d)\d{3}", has.get("Size", ""))) and d and abs(d - int(code[1])) > 2.5:  # an 18650 is 18 mm wide, whatever the page says
        d = h = None
        has = {k: v for k, v in has.items() if k not in ("Diameter", "Height")}
    price = re.search(r"Excl\. Tax:\s*€\s?([\d.,]+)", plain(page))
    usd = _money(price[1]) if price else None
    made_up = ["usd"] if usd else []
    if pack := re.match(r"(\d+) ?x? (?=\S)", name):  # weight and price of one of them
        n, name, has["Sold as"] = int(pack[1]), name[pack.end() :], f"pack of {int(pack[1])}"
        usd, grams, made_up = usd and usd / n, grams and round(grams / n, 2), [*made_up, *["grams"] * bool(grams)]
    if usd and usd > 60 and (grams or 0) < 200:
        usd, made_up = None, [x for x in made_up if x != "usd"]  # 750 € for one small cell is a whole box, or a slip
    return Item(id=f"nkon-{_slug(url.rsplit('/', 1)[1][:-5])}", name=name[:120], kind="battery", maker=raw.get("Brand", "")[:40], specs=has,
                size_mm=[d, d, h] if d and h else None, round=bool(d and h), grams=grams, usd=round(usd * rate, 2) if usd else None, url=url,
                worked_out=made_up)  # fmt: skip


# ------------------------------------------------------------------------------------------- carbon

EASY = "https://www.easycomposites.eu"
CARBON = re.compile(r"/[\w-]*\d[\w-]*carbon-fibre-(?:tube|rod|box|strip|hexagon|flat|half)|carbon-fibre-sheet$")


def carbon(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Tubes, rods, strips and box sections of carbon fibre."""
    rate = dollars(web)
    urls = [u for u in _map(web, f"{EASY}/sitemap.xml") if CARBON.search(u)]
    return "Specifications on the pages of Easy Composites", _each(urls, web, lambda u, p: [i] if (i := _carbon(u, p, rate)) else [], say)


def _carbon(url: str, page: str, rate: float) -> Item | None:
    words = _words(page)
    at = words.index("Specification") if "Specification" in words else -1
    name = re.sub(r" - Easy Composites.*|; .*", "", plain((re.findall(r"<title[^>]*>(.*?)</title>", page, re.S) or [""])[0]))
    if at < 0 or not name:
        return None
    end = next((i for i, w in enumerate(words) if i > at and w in ("Shipping Information", "Gross Weight")), at)
    has, i = {}, at + 1
    while i < end - 1:
        k, v, unit = words[i], words[i + 1], words[i + 2] if i + 2 < len(words) else ""
        if k in ("Weight and Dimensions", "Product Data", "Fabric Specification", "General Properties", "Mechanical Properties"):
            i += 1
            continue
        if len(unit) <= 5 and re.fullmatch(r"mm|g|kg|GPa|MPa|%|°C|g/cm³|m|g/m", unit):
            has[k], i = f"{v} {unit}", i + 3
        else:
            has[k], i = v, i + 2
    long = _first(has.get("Length", ""), "mm")
    grams = _first(has.pop("Weight per metre", ""), "g")
    wide = re.compile(r"(?!.*tolerance)(?:outside diameter|diameter|(?:outside |outer )?(?:width|height|thickness))", re.I)
    across = [a for k, v in has.items() if wide.match(k) and (a := _first(v, "mm"))]
    price = re.search(r"PRICE\s*€\s?([\d.,]+)", " ".join(words))
    usd = _money(price[1]) if price else None
    if not long or not across or len(has) < 3:
        return None
    is_round = bool(re.search(r"tube|rod", name, re.I)) and not re.search(r"hexagon|half", name, re.I)
    return Item(id=f"carbon-{_slug(url.rsplit('/', 1)[1])}", name=f"{name[:100]}, {long / 1000:g} m", kind="profile", maker="Easy Composites", specs=has,
                size_mm=[long, across[0], across[1] if len(across) > 1 and not is_round else across[0]], round=is_round,
                grams=round(grams * long / 1000, 1) if grams else None, usd=round(usd * rate, 2) if usd else None, url=url,
                worked_out=["usd"] if usd else [])  # fmt: skip


# ------------------------------------------------------------------------------------------- Voltaic

VOLTAIC = "https://voltaicsystems.com"


def solar(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Small solar panels that live outdoors."""
    urls = [u for u in _map(web, f"{VOLTAIC}/xmlsitemap.php?type=products&page=1")]
    return "Specifications on the pages of Voltaic Systems", _each(urls, web, lambda u, p: [i] if (i := _solar(u, p)) else [], say)


def _solar(url: str, page: str) -> Item | None:
    name = plain((re.findall(r"<h1[^>]*>(.*?)</h1>", page, re.S) or [""])[0])
    clean = re.sub(r"<(script|style|svg).*?</\1>", " ", page, flags=re.S)
    has = {k: v for k, v in _said(clean).items() if re.match(r"open circuit|peak|short|cable length|plug|power tol|cell", k, re.I)}
    if "panel" not in name.lower() or re.search(r"bracket|mount|kit|cable|screw|set\b", name, re.I) or not any("Peak Power" in k for k in has):
        return None
    lines = [plain(x) for x in re.split(r"<[^>]+>", clean)]
    size = next((s for x in lines if (s := sides(x)[0])), None)
    grams = next((g for x in lines if re.fullmatch(r"[\d.]+ ?(?:grams?|g|kg)", x) and (g := _first(x, "g"))), None)
    price = re.search(r'product:price:amount" content="([\d.]+)"', page)
    no = re.search(r'"sku":\s*"([\w-]+)"', page)
    return Item(id=f"voltaic-{_slug(no[1] if no else url.rstrip('/').rsplit('/', 1)[1])}", name=f"Voltaic {name}"[:120], kind="solar", maker="Voltaic Systems",
                specs=has, size_mm=size, grams=grams, usd=float(price[1]) if price and float(price[1]) else None, url=url)  # fmt: skip


assert {k for _, k in (*MO, *SHELF) if k} <= set(KINDS)
