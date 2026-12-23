"""More places with parts: controller boards, batteries, small drone motors and ESCs, robot actuators, thrusters, encoders and fans.

Like in shops.py only facts are taken, as the page writes them, each with the link to its page.
"""

from __future__ import annotations

import html
import io
import json
import re
import tarfile
import urllib.error
from collections.abc import Callable
from math import ceil

from .item import Item, amounts
from .shops import GO, _gobilda, _name, _value, plain
from .web import Refused, Web

GONE = (urllib.error.HTTPError, Refused)
Say = Callable[[str], None]


def _first(v: str, unit: str) -> float | None:
    return next((round(lo, 2) for x, lo, _ in amounts(v) if x == unit and lo > 0), None)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", s.lower()).strip("-")[:72]


def _grams(v: str) -> float | None:
    return _first(v, "g")


UNIT = {x.lower(): x for x in "V A W Nm g rpm mm mA °C Ω mΩ kHz Hz dB dBA CFM kPa ms oz-in Nm/A Nm/kg uH mH gcm²".split()} | {
    "vdc": "V", "adc": "A", "vac": "V AC", "℃": "°C", "rpm/v": "KV", "n·m": "Nm", "n·m/a": "Nm/A", "n·m/kg": "Nm/kg", "μh": "uH", "g·cm²": "gcm²"}  # fmt: skip
_ANY = "|".join(re.escape(u) for u in sorted(UNIT, key=len, reverse=True))
_TAIL = re.compile(rf"(.*?)[,:]? ?(?:\(({_ANY})\)| ({_ANY}))", re.I)


def _whole(k: str, v: str) -> tuple[str, str]:
    """`Rated Torque (Nm)`, `18` becomes `Rated Torque`, `18 Nm`, so that a search finds it. `Weight g`, `190` too."""
    m = _TAIL.fullmatch(k)
    if m and m[1] and re.fullmatch(r"[-+±≤≥<>~φ⌀]?[\d., /~+×-]*\d", v):
        name, unit = m[1].strip(), UNIT[(m[2] or m[3]).lower()]
        return "Rated Voltage" if name == "Rated Power" and unit == "V" else name, f"{v} {unit}"  # CubeMars mixes these two up
    return k, v


def _rows(table: str) -> list[list[str]]:
    return [[plain(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)] for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)]


def _each(urls: list[str], web: Web, read: Callable[[str, str], list[Item]], say: Say) -> list[Item]:
    say(f"{len(urls)} pages")
    out: list[Item] = []
    for n, u in enumerate(urls, 1):
        try:
            out += read(u, web.text(u))
        except GONE:
            continue
        if n % 100 == 0:
            say(f"{n} of {len(urls)}")
    return out


def _map(web: Web, url: str) -> list[str]:
    return list(dict.fromkeys(html.unescape(u.strip()) for u in re.findall(r"<loc>(.*?)</loc>", web.text(url), re.S)))


def _price(page: str) -> float | None:
    m = re.search(r'product:price:amount" content="([\d.]+)"|"price"\s*:\s*"?([\d.]+)', page)
    v = float(m[1] or m[2]) if m else 0
    return v or None


def _box(v: str) -> tuple[list[float] | None, bool]:
    """`217x120x65mm`, or `φ36*46mm` for something round: diameter, then length."""
    first = re.match(r"\s*[ΦφØø⌀∅Фф] ?(\d+(?:\.\d+)?) ?(?:mm)? ?[×x*] ?(\d+(?:\.\d+)?)(?! ?[×x*] ?\d)", v)
    n = [float(x) for x in (first.groups() if first else re.findall(r"\d+(?:\.\d+)?", v))]
    if any(x <= 0 or x > 2000 for x in n):
        return None, False
    if first:
        return [n[0], n[0], n[1]], True
    return (n, False) if len(n) == 3 else (None, False)


# ------------------------------------------------------------------------------------------- controller boards

PIO = "https://codeload.github.com/platformio/platform-{}/tar.gz/refs/heads/develop"
CHIPS = ("espressif32", "espressif8266", "atmelavr", "atmelmegaavr", "atmelsam", "ststm32", "nordicnrf52", "teensy")
JOINS = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth", "ble": "Bluetooth", "openthread": "Thread", "thread": "Thread", "zigbee": "Zigbee", "lora": "LoRa"}


def boards(web: Web) -> tuple[str, list[Item]]:
    """Controller boards, from the files PlatformIO (Apache-2.0) compiles for them with. No sizes and no prices, but chip, memory and radio."""
    out = []
    for chips in CHIPS:
        with tarfile.open(fileobj=io.BytesIO(web.get(PIO.format(chips)))) as tar:
            for f in tar:
                if re.search(r"/boards/[\w.-]+\.json$", f.name) and f.isfile() and (got := tar.extractfile(f)):
                    if i := _board(f.name.rsplit("/", 1)[1][:-5], json.load(got)):
                        out.append(i)
    return "Board files of PlatformIO", out


def _board(id: str, d: dict) -> Item | None:
    build, up, url = d.get("build", {}), d.get("upload", {}), str(d.get("url", ""))
    if not build.get("mcu") or not d.get("name") or not url.startswith("https://"):
        return None
    if re.match(r"(?:microchip )?(?:at(?:tiny|mega|xmega|90)|avr)\w*(?:/\w+)*(?: .*)?$|generic\b", str(d["name"]), re.I) or d.get("vendor") == "Generic":
        return None  # a bare chip, which they compile for like for a board
    kb = lambda n: f"{n / 1024 / 1024:g} MB" if n >= 1 << 20 else f"{n / 1024:.4g} kB"  # noqa: E731
    joins = list(dict.fromkeys(JOINS[c] for c in d.get("connectivity", []) if c in JOINS))
    speed = re.match(r"\d+", str(build.get("f_cpu", "")))
    specs = {
        "Chip": str(build["mcu"]).upper(),
        "Speed": f"{int(speed[0]) / 1e6:g} MHz" if speed else "",
        "Memory": kb(up["maximum_ram_size"]) if up.get("maximum_ram_size") else "",
        "Flash": str(up.get("flash_size") or "").replace("MB", " MB") or (kb(up["maximum_size"]) if up.get("maximum_size") else ""),
        "Radio": ", ".join(joins),
        "Program with": ", ".join(d.get("frameworks", []))[:100],
        "PlatformIO board": id,
    }
    name, maker = str(d["name"]).strip(), str(d.get("vendor", "")).strip()
    full = name if maker.lower() in name.lower() else f"{maker} {name}"
    return Item(id=f"pio-{_slug(id)}", name=full[:110] + ("" if "board" in full.lower() else " board"), kind="board", maker=maker[:80],
                specs={k: v for k, v in specs.items() if v}, url=url)  # fmt: skip


# ------------------------------------------------------------------------------------------- Gens ace and Tattu

GENS = "https://genstattu.com"
HAS = {  # what their table calls it: what we call it, in the order that is good to read
    "Voltage(V)": "Voltage",
    "Capacity(mAh)": "Capacity",
    "Energy": "Energy",
    "Configuration": "Cells",
    "Discharge Rate (C)": "Discharge",
    "Max Burst discharge Rate (C)": "Discharge for a short time",
    "Max Continuous Discharge Current": "Continuous current",
    "Max Pulse Discharge Current": "Most current",
    "Maximum Charge Current": "Most charging current",
    "Connector Type": "Plug",
    "Balancer Connector Type": "Balancing plug",
    "Wire Gauge": "Wire",
    "Internal Resistance": "Internal resistance",
    "Cycle Life": "Lasts",
    "Discharge Temperature": "Works at",
    "Charge Temperature": "Charges at",
    "Input Voltage": "Input voltage",
    "Output Power": "Power",
    "Charge Current": "Charging current",
}


def gensace(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """LiPo batteries from 180 mAh to 30 Ah, and chargers."""
    urls = [u for u in _map(web, f"{GENS}/xmlsitemap.php?type=products&page=1")
            if not re.search(r"sticker|t-shirt|banner|\bcap-|strap|bag|bundle|adapter|wire|cable|connector|gift|pit-mat", u)]  # fmt: skip
    return "Specification tables of Gens ace and Tattu", _each(urls, web, lambda u, p: [i] if (i := _gens(u, p)) else [], say)


def _gens(url: str, page: str) -> Item | None:
    has = {html.unescape(k).strip(): plain(html.unescape(v)) for k, v in re.findall(r'data-field-name="([^"]*)" data-field-value="([^"]*)"', page)}
    name = plain((re.findall(r"<h1[^>]*>.*?</h1>", page, re.S) or [""])[0]).split(" | ")[0]
    kind = "charger" if re.search(r"charger", name, re.I) else "battery" if has.get("Capacity(mAh)") else ""
    if not name or not kind:
        return None
    specs = {ours: _value(has[k])[:100] for k, ours in HAS.items() if has.get(k)}
    if re.fullmatch(r"[\d.]+C?", specs.get("Discharge for a short time", "")):
        specs["Discharge for a short time"] = specs["Discharge for a short time"].rstrip("C") + "C"
    if m := re.search(r"([\d.]+) ?V\b", name):  # the table is sometimes copied from another battery, and the name is what is sold
        specs["Voltage"] = f"{m[1]} V"
    if m := re.search(r"(\d+) ?mAh", name):
        specs["Capacity"] = f"{m[1]} mAh"
    sides = [re.fullmatch(r"(\d+(?:\.\d+)?) ?(?:mm)?", next((v for k, v in has.items() if k.startswith(s)), "")) for s in ("Length", "Width", "Height")]
    size = _box(has["Dimension(LxWxT)"])[0] if has.get("Dimension(LxWxT)") else None
    size = size or ([float(m[1]) for m in sides if m] if all(sides) else None)
    weights = [v for k, v in has.items() if k.startswith("Net Weight")]
    said = weights[-1] if weights else ""
    grams = _grams(said) or (float(said) if re.fullmatch(r"\d+(?:\.\d+)?", said) else None)
    if kind == "battery" and not (size or grams):
        return None
    maker, slug = has.get("Brand", "Gens ace"), url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
    return Item(id=f"gens-{_slug(has.get('Part Number') or slug)}", name=name[:120], kind=kind,
                maker=maker, specs=specs, size_mm=size if size and min(size) > 0 else None, grams=grams, usd=_price(page), url=url)  # fmt: skip


# ------------------------------------------------------------------------------------------- iFlight

IFLIGHT = "https://shop.iflight.com"
IF = [
    (r"\bmount|screws?\b|bell|\bshaft\b|\bbearing|wire|cable|pad\b|cover|plate|adapter|tool|guard|case|bag|frame|\bkit\b|sticker|strap|spare", ""),
    (r"slip ?ring|parts?\b", ""),
    (r"charger", "charger"),
    (r"4-in-1|\besc\b(?!.*stack)", "esc"),
    (r"stack|flight controller|\baio\b|\bfc\b", "flight"),
    (r"\bprops?\b|propeller", "propeller"),
    (r"motor", "bldc"),
    (r"battery", "battery"),
    (r"\bgps\b", "gnss"),
    (r"receiver|\bvtx\b|transmitter|antenna", "radio"),
]


def iflight(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Motors, ESCs, flight controllers and propellers for small drones, and gimbal motors."""
    urls = [u for u in _map(web, f"{IFLIGHT}/sitemap.xml") if re.search(r"-pro\d+$", u, re.I)
            and next((k for rx, k in IF if re.search(rx, re.sub(r"[-_]", " ", u.rsplit("/", 1)[1]).lower().replace("4 in 1", "4-in-1"))), "")]  # fmt: skip
    return "Specification lists of iFlight", _each(urls, web, _iflight, say)


def _inches(name: str, has: dict[str, str]) -> tuple[float, float, float] | None:
    """Across, pitch and blades of a propeller. In its name 5136 and 5.1x3.6x3 are the same. Their tables write mm at times and mean inches."""
    found = {k: re.search(r"\d+(?:\.\d+)?", v) for k, v in has.items()}
    n = {k: float(m[0]) for k, m in found.items() if m}
    blades = next((v for k, v in n.items() if re.match("blades?$", k, re.I)), 3.0 if re.search(r"tri-?blade", name, re.I) else 2.0)
    if m := re.search(r"(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(?:x([2-6]))?(?!\d)", name, re.I):
        return float(m[1]), float(m[2]), float(m[3] or blades)
    if m := re.search(r"(?<!\d)[A-Z]{0,2}([2-9]\d)(\d\d)(?:-([2-6]))?(?!\d)", name):
        return int(m[1]) / 10, int(m[2]) / 10, float(m[3] or blades)
    across, pitch = n.get("Propeller Diameter", 0), n.get("Pitch", 0)
    across = across / 25.4 if "mm" in has.get("Propeller Diameter", "") else across
    return (round(across, 1), pitch, blades) if across and 0 < pitch < 1.6 * across else None


def _iflight(url: str, page: str) -> list[Item]:
    said = (re.findall(r'"@type":"Product(?:Group)?".{0,400}?"name":"([^"]+)"', page, re.S) or [""])[0]
    name = plain(re.sub(r"\\u([0-9a-f]{4})", lambda m: chr(int(m[1], 16)), said))
    kind = next((k for rx, k in IF if re.search(rx, name.lower())), "")
    head = r'new_overview-title"[^>]*>\s*(?:Specifications?|Specs|Parameters?)\s*</div>\s*'
    lists = re.findall(head + r'<div class="new_overview-desc"[^>]*>(.*?)</div>', page, re.S | re.I)
    has: dict[str, str] = {}
    for line in re.split(r"</p>|<br ?/?>|</li>|</tr>", "\n".join(lists)):
        k, colon, v = plain(line).replace("：", ":").partition(":")
        if colon and 1 < len(k) <= 48 and 0 < len(v.strip()) <= 100:
            has.setdefault(_name(k), _value(v.strip()))
    if not name or not kind or len(has) < 3:
        return []
    size, is_round = next((_box(v.replace("⌀", "φ")) for k, v in has.items() if re.match(r"(?:motor )?(?:dimension|size)s?", k, re.I)), (None, False))
    if not size:
        across, high = (next((float(m[0]) for k, v in has.items() if re.match(rx, k, re.I) and (m := re.search(r"\d+(?:\.\d+)?", v))), 0.0)
                        for rx in (r"motor out(?:er)? diameter", r"motor height"))  # fmt: skip
        size, is_round = ([across, across, high], True) if across and high else (None, False)
    if kind == "propeller" and (inches := _inches(name, has)):
        deep = _first(has.get("Hub Thickness", ""), "mm")
        rest = {k: v for k, v in has.items() if not re.search(r"^(?:propeller )?diameter|pitch|blade|quantity|colou?r|name|adapt", k, re.I)}
        has = {"Diameter": f"{inches[0]:g} in", "Pitch": f"{inches[1]:g} in", "Blades": f"{inches[2]:g}"} | rest
        size, is_round = ([round(25.4 * inches[0], 1)] * 2 + [deep], True) if deep else (size, is_round)
    base = Item(id="iflight-" + _slug(re.sub(r"-pro\d+$", "", url.rsplit("/", 1)[1], flags=re.I)), name=f"iFlight {name}"[:120], kind=kind, maker="iFlight",
                specs={k: v for k, v in has.items() if k.lower() not in ("model", "product name", "weight")}, size_mm=size, round=is_round,
                grams=_grams(next((v for k, v in has.items() if re.match(r"(?:net )?weight", k, re.I)), "")), usd=_price(page), url=url)  # fmt: skip
    kvs = re.findall(r"(\d{3,5}) ?K?V", has.get("KV", ""), re.I) or ([has["KV"]] if re.fullmatch(r"\d{2,5}", has.get("KV", "")) else [])
    if kind != "bldc" or not kvs:
        return [base]
    out = []
    for n, kv in enumerate(kvs):  # one page has the motor in several windings, and lists their values with slashes between them
        own = {k: p[n].strip() if len(p := v.split("/")) == len(kvs) > 1 else v for k, v in base.specs.items()}
        out.append(Item(**{**base.__dict__, "id": f"{base.id}-kv{kv}", "name": f"{base.name} {kv} KV"[:120], "specs": own | {"KV": f"{kv} KV"}}))
    return out


# ------------------------------------------------------------------------------------------- CubeMars

CUBE = "https://www.cubemars.com"
CM = [(r"thruster", "thruster"), (r"actuator", "actuator"), (r"\besc\b|driver", "esc"), (r"motor", "bldc")]


def cubemars(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Actuators for the joints of robots, gimbal motors, frameless motors and underwater thrusters."""
    start = web.text(f"{CUBE}/categorys/product")
    urls: list[str] = []
    for at in dict.fromkeys(["categorys/product", *re.findall(r'href="/?(categorys/[\w.-]+)"', start)]):
        try:
            urls += re.findall(rf'href="(?:{CUBE})?/?(product/[\w.-]+\.html)"', web.text(f"{CUBE}/{at}"))
        except GONE:
            continue
    return "Specification tables of CubeMars", _each([f"{CUBE}/{u}" for u in dict.fromkeys(urls)], web, _cubemars, say)


def _cubemars(url: str, page: str) -> list[Item]:
    title = plain((re.findall(r"<h1[^>]*>.*?</h1>", page, re.S) or [""])[0])
    group = " ".join(re.findall(r'item_category\d?: "([^"]*)"', page)[:4]).lower()
    kind = next((k for rx, k in CM if re.search(rx, group) or re.search(rx, url)), "")
    has: dict[str, str] = {}
    tables = [_rows(t) for t in re.findall(r"<table.*?</table>", page.partition("basicParameterBox")[2], re.S)]
    for cells in tables[0] if tables else []:
        for k, v in zip(cells[::2], cells[1::2], strict=False):
            if k and v and len(v) <= 100:
                k, v = _whole(_name(k), _value(v))
                has.setdefault(k, v)
    size, is_round = None, False
    for t in tables[1:]:  # the whole series side by side, with the sizes
        col = {c.lower().split(" (")[0].strip(): n for n, c in enumerate(t[0])}
        if "model" in col and "size" in col:
            own = [r[col["size"]] for r in t[1:] if len(r) > max(col["size"], col["model"]) and _slug(r[col["model"]]) == _slug(title)]
            size, is_round = _box(own[0]) if own else (size, is_round)
    if not title or not kind or len(has) < 3:
        return []
    key = next((k for k in has if re.match(r"(?:motor |net )?weight", k, re.I)), "")
    weight = has.get(key, "")
    grams = _grams(weight)
    if not size and (own := next((v for k, v in has.items() if re.match(r"(?:motor )?(?:size|dimension)s?\b", k, re.I) and "mm" in v), "")):
        size, is_round = _box(own.replace("⌀", "φ"))
    if wet := re.search(r"(\d+(?:\.\d+)?) ?g? ?\((?:in the water|underwater)\)", weight, re.I):
        has["Weight in water"] = f"{wet[1]} g"
        grams = grams or float((re.match(r"\d+", weight) or [0])[0]) or None
    if grams:
        has.pop(key)
    word = {"thruster": "underwater thruster", "actuator": "robot actuator", "bldc": "motor", "esc": "ESC"}[kind]
    skip = r"withstand|insulation|usage tips|environmental|winding type|application"
    name = f"CubeMars {title}" + ("" if word.split()[-1] in title.lower() else f" {word}")
    return [Item(id=f"cubemars-{_slug(url.rsplit('/', 1)[1].removesuffix('.html'))}", name=name, kind=kind,
                 maker="CubeMars", specs={k: v for k, v in has.items() if not re.search(skip, k, re.I)}, grams=grams, size_mm=size, round=is_round,
                 usd=next((float(p) for p in re.findall(r"(?m)^\s*price: ([\d.]+)", page) if float(p)), None), url=url)]  # fmt: skip


# ------------------------------------------------------------------------------------------- ServoCity

SERVOCITY = "https://www.servocity.com"
SC = re.compile(
    r"gear-?motor|motor(?!-mount)|servo(?!-(?:block|mount|frame|plate|arm|horn|city))|actuator|encoder|batter|charger|controller|roboclaw"
    r"|bearing|pulley|belt|sprocket|wheel|tire|coupler|hub|regulator|switch|slide|spring|gear"
)
NOT = {"", "screw", "nut", "washer", "standoff", "bracket", "cable", "other"}  # those are in the list from the standards, or fit only their own system

OWN = re.compile(r"mount(?:ing)?\b(?! (?:sprocket|spur|bevel|pinion|gear|disc))|bracket|standoff|spacer|idler plate"
                 r"|drive tilt|input board|battery lead|power jack|switch trigger"
                 r"|servo (?:horn|saver)|servoblock|wheel horn|adapt[oe]r$", re.I)  # fmt: skip


def servocity(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Gearmotors, servos, linear actuators, controllers, bearings, belts and wheels. Its pages are built like those of goBILDA."""

    def ours(url: str) -> bool:
        s = url.rstrip("/").rsplit("/", 1)[1]
        return bool(SC.search(s)) and "/rd-" not in url and next((k for rx, k in GO if re.search(rx, s.replace("-", " "))), "") not in NOT

    urls = [u for u in _map(web, f"{SERVOCITY}/xmlsitemap.php?type=products&page=1") if ours(u)]
    return "Specification tables of ServoCity", _each(urls, web, lambda u, p: [i] if (i := _servocity(u, p)) else [], say)


def _servocity(url: str, page: str) -> Item | None:
    maker = plain((re.findall(r'"brand":\s*\{[^}]*"name":\s*"([^"]+)"', page) or ["ServoCity"])[0]).replace("®", "").replace("™", "")
    i = _gobilda(url, page)
    if not i or "gobilda" in maker.lower() or i.kind in NOT or OWN.search(i.name):  # goBILDA's are in the list from their own shop
        return None
    if re.search(r"o-ring belt", i.name, re.I):
        i.kind = "other"
    if "spline" in i.specs.get("Output Shaft Style", "").lower() and any("torque" in k.lower() for k in i.specs):
        i.kind = "servo"  # some are only called by a first name
    if re.search(r"\bBEC\b|switching regulator", i.name):
        i.kind = "regulator"
    across, deep = (_first(next((v for k, v in i.specs.items() if re.fullmatch(rx, k, re.I)), ""), "mm") for rx in ("od|outer diameter", "thickness|width"))
    if i.kind == "bearing" and not across and (m := re.search(r'([\d./]+ ?(?:mm|"|”)) OD, ([\d./]+ ?(?:mm|"|”)) Thick', i.name)):
        across, deep = _first(m[1], "mm"), _first(m[2], "mm")
    if i.kind == "bearing" and across and deep:
        i.size_mm, i.round = [across, across, deep], True
    i.id, i.maker = i.id.replace("gobilda-", "servocity-", 1), maker
    return i


# ------------------------------------------------------------------------------------------- Same Sky

SAMESKY = "https://www.sameskydevices.com"
SS = {
    "motion-and-control/rotary-encoders": ("encoder", "rotary encoder"),
    "motion-and-control/stepper-servo-motors": ("stepper", "stepper motor"),
    "thermal-management/dc-fans/centrifugal-blowers": ("fan", "blower"),
    "thermal-management/dc-fans/axial-fans": ("fan", "fan"),
    "thermal-management/peltier-devices": ("cooler", "Peltier module"),
    "audio/speakers/standard": ("sound", "speaker"),
    "sensors/ultrasonic-sensors": ("sensor", "ultrasonic sensor"),
    "sensors/pressure-sensors": ("sensor", "pressure sensor"),
    "sensors/current-sensors": ("sensor", "current sensor"),
    "thermal-management/heat-sinks": ("heatsink", "heat sink"),
    "thermal-management/thermoelectric-generators": ("cooler", "thermoelectric generator"),
    "relays/power-relays": ("relay", "power relay"),
    "relays/signal-relays": ("relay", "signal relay"),
    "switches/push-button-switches": ("switch", "push button"),
    "switches/slide-switches": ("switch", "slide switch"),
    "switches/tactile-switches": ("switch", "tactile switch"),
    "motion-and-control/potentiometers": ("switch", "potentiometer"),
    "audio/buzzers": ("sound", "buzzer"),
    "audio/speakers/miniature": ("sound", "small speaker"),
    "audio/microphones": ("sensor", "microphone"),
    "interconnect/connectors/terminal-blocks": ("connector", "terminal block"),
    "interconnect/connectors/usb-connectors": ("connector", "USB connector"),
    "interconnect/connectors/dc-power-connectors": ("connector", "DC power connector"),
    "interconnect/connectors/circular-connectors": ("connector", "round connector"),
    "interconnect/connectors/pogo-pins": ("connector", "pogo pin"),
}
MANY = {"thermal-management/dc-fans/axial-fans": 300, "thermal-management/peltier-devices": 300, "motion-and-control/rotary-encoders": 300}
MOST = 100  # of the others, evenly through the list
NEMA = {"NEMA 8": 20.3, "NEMA 11": 28.2, "NEMA 14": 35.2, "NEMA 17": 42.3, "NEMA 23": 56.4, "NEMA 34": 86.0}  # mm across


def samesky(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    """Encoders, fans, Peltier modules, heat sinks, relays, switches, potentiometers, buzzers, speakers, microphones and connectors, formerly CUI Devices."""
    all_ = _map(web, f"{SAMESKY}/sitemap/productsen")
    urls: list[str] = []
    for at in SS:  # many differ in voltage, color or plug only
        have = [u for u in all_ if f"/product/{at}" in u]
        urls += have[:: max(1, ceil(len(have) / MANY.get(at, MOST)))]
    return "Product pages of Same Sky", _each(urls, web, lambda u, p: [i] if (i := _samesky(u, p)) else [], say)


def _samesky(url: str, page: str) -> Item | None:
    kind, word = next(v for at, v in SS.items() if f"/product/{at}" in url)
    no = url.rstrip("/").rsplit("/", 1)[1]
    short = re.search(r'<meta name="description" content="([^"]+)"', page)
    has: dict[str, str] = {"In short": plain(html.unescape(short[1]))[:100]} if short else {}
    for t in re.findall(r"<table.*?</table>", page, re.S):
        for cells in _rows(t):
            if len(cells) >= 2 and 1 < len(cells[0]) <= 48 and 0 < len(cells[1]) <= 100 and "$" not in "".join(cells):
                k, v = _whole(cells[0], cells[1])
                has.setdefault(k, v)
    for k in ("Type", "Qty.", "Select"):
        has.pop(k, None)
    if len(has) < 3:
        return None
    mm = next((n for k, v in has.items() if (n := _sides(k, v))), None)
    if (face := NEMA.get(has.get("Frame Size", ""))) and (long := re.match(r"([\d.]+) in Length", has.get("In short", ""))):
        mm = [face, face, round(25.4 * float(long[1]), 1)]
    return Item(id=f"samesky-{_slug(no)}", name=f"Same Sky {no.upper()} {word}", kind=kind, maker="Same Sky", specs=has, size_mm=mm, url=url)


def _sides(k: str, v: str) -> list[float] | None:
    """`Dimensions LxWxH (mm)`, `40 x 40 x 4`."""
    m = re.fullmatch(r"dimensions.*\((mm|in)\)", k, re.I)
    n = re.fullmatch(r"([\d.]+) x ([\d.]+) x ([\d.]+)", v)
    return [round(float(x) * (25.4 if m[1].lower() == "in" else 1), 2) for x in n.groups()] if m and n else None
