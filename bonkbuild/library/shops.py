"""Shops with a table of specifications on every page, for what drives a robot or a drone. Only facts are taken, each with a link to its page."""

from __future__ import annotations

import html
import re
import urllib.error
from collections.abc import Callable
from typing import Any

from .item import Item, amounts
from .web import Refused, Web

# ------------------------------------------------------------------------------------------- goBILDA

GOBILDA = "https://www.gobilda.com"
GO = [  # words in its category or name: our kind, the first that fits. What isn't in here, such as their channels and plates, only fits their own system
    (r"replacement|bundle|apparel|merch|sticker|gift|discontinued|assembled kit|robot kit", ""),
    (r"cable|extension|harness|adaptor lead|pigtail", "cable"),
    (r"linear (?:actuator|servo)", "actuator"),
    (r"servo (?:arm|horn|frame|mount|block|case|gear|shaft|hub)|motor mount", "bracket"),
    (r"analyzer|tester|checker", "tool"),
    (r"motor (?:controller|commander)|servo (?:controller|programmer|driver)|roboclaw|motor driver", "motor_driver"),
    (r"yellow jacket|saturn|gear ?motor", "gearmotor"),
    (r"\bmotors?\b", "motor"),
    (r"\bservos?\b", "servo"),
    (r"charger", "charger"),
    (r"batter", "battery"),
    (r"encoder|odometry", "encoder"),
    (r"voltage regulator|power distribution|converter", "regulator"),
    (r"switch", "switch"),
    (r"sensor|camera", "sensor"),
    (r"transmitter|receiver", "radio"),
    (r"\bleds?\b|\blights?\b", "led"),
    (r"bearing", "bearing"),
    (r"belt|pulley|sprocket|chain|gear|rack", "gear"),
    (r"wheel|tire|track", "wheel"),
    (r"coupler|hub|collar|shaft|lead screw", "hub"),
    (r"standoff|spacer", "standoff"),
    (r"insert", "insert"),
    (r"nut", "nut"),
    (r"washer|shim", "washer"),
    (r"screw|bolt", "screw"),
    (r"slide|linear (?:rail|guide|motion)|shock|spring", "other"),
]
FOR = [  # named after what it is for, not after what it is
    (r"chassis kit", "other"),
    (r"\b(?:mount|case|tray) for\b|battery tray|smart dock|servo (?:pattern )?plate|servo stand|servoblock|connector clip", "bracket"),
    (r"servo lead|travel reverser", "cable"),
    (r"gear rack kit", "actuator"),
    (r"servo to shaft|servo-mount winch", "hub"),
]


def plain(s: str) -> str:
    s = re.sub(r"<sup>.*?</sup>", "", s, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def gobilda(web: Web, say: Callable[[str], None] = lambda _: None) -> tuple[str, list[Item]]:
    """Motors, servos, controllers, batteries, bearings, gears, belts and wheels."""
    urls: list[str] = []
    for n in range(1, 9):
        try:
            new = re.findall(rf"<loc>({GOBILDA}/[^<]+)</loc>", web.text(f"{GOBILDA}/xmlsitemap.php?type=products&page={n}"))
        except urllib.error.HTTPError:
            break
        if not new or new[0] in urls:
            break
        urls += new
    urls = [u for u in urls if "/rd-" not in u and next((k for rx, k in GO if re.search(rx, u.rsplit("/", 2)[1].replace("-", " "))), "")]
    say(f"{len(urls)} pages")
    out = []
    for n, u in enumerate(urls):
        try:
            if i := _gobilda(u, web.text(u)):
                out.append(i)
        except (urllib.error.HTTPError, Refused):
            continue
        if n % 100 == 99:
            say(f"{n + 1} of {len(urls)}")
    return "Specification tables of goBILDA", out


def _gobilda(url: str, page: str) -> Item | None:
    name = plain((re.findall(r'<h1 class="productView-title">.*?</h1>', page, re.S) or [""])[0])
    path = plain((re.findall(r'<ul class="breadcrumbs">.*?</ul>', page, re.S) or [""])[0]).lower()
    specs: dict[str, str] = {}
    for k, v in re.findall(r'product-specsTable-headerCell">(.*?)</th>\s*<td[^>]*>(.*?)</td>', page, re.S):
        k, v = plain(k).rstrip(":"), plain(v)
        if k and v and len(v) <= 100 and not re.search(r"formula|^ip$", k, re.I):
            specs.setdefault(k[:48], v)
    kind = next((k for text in (name.lower(), path) for rx, k in GO if re.search(rx, text)), "")
    kind = next((k for rx, k in FOR if re.search(rx, name.lower())), kind)
    if kind == "servo" and not any("torque" in k.lower() for k in specs) and "servo size" not in map(str.lower, specs):
        kind = "other"  # something that tests or steers servos
    if not name or len(specs) < 2 or not kind:
        return None
    price = re.search(r'product:price:amount" content="([\d.]+)"', page)
    weight = next((specs.pop(k) for k in list(specs) if re.fullmatch(r"(?:unit )?weight(?: \(.*\))?", k, re.I)), "")
    grams = next((lo for x, lo, _ in amounts(weight) if x == "g" and lo > 0), None)
    no = re.search(r'"sku":\s*"([\w-]+)"|data-product-sku[^>]*>\s*([\w-]+)\s*<', page)
    slug = url.rstrip("/").rsplit("/", 1)[1]
    return Item(
        id="gobilda-" + re.sub(r"[^a-z0-9]+", "-", ((no[1] or no[2]) if no else slug).lower()).strip("-")[:70],
        name=name[:120],
        kind=kind,
        maker="goBILDA",
        specs=specs,
        grams=round(grams, 2) if grams else None,
        usd=float(price[1]) if price and float(price[1]) else None,
        url=url,
    )


# ------------------------------------------------------------------------------------------- T-Motor

TMOTOR = "https://store.tmotor.com"


def tmotor(web: Web, say: Callable[[str], None] = lambda _: None) -> tuple[str, list[Item]]:
    """Brushless motors, ESCs and propellers. One page often has a motor in several windings, and each is a part of its own."""
    todo, seen, out = [""], set(), []
    while todo:
        at = todo.pop()
        if at in seen:
            continue
        seen.add(at)
        try:
            page = web.text(f"{TMOTOR}/{at}")
        except (urllib.error.HTTPError, Refused):
            continue
        for link in re.findall(rf'href="(?:{TMOTOR})?/?(?:cn/)?(product/[\w.-]+\.html)"', page):
            if link not in seen:
                todo.append(link)
        if at:
            out += _tmotor(f"{TMOTOR}/{at}", page)
        if len(seen) % 50 == 0:
            say(f"{len(seen)} pages read, {len(todo)} to go")
    return "Specification tables of T-Motor", out


TM = [(r"propulsion|combo", ""), (r"\bescs?\b", "esc"), (r"propeller", "propeller"), (r"motors?\b", "bldc")]


def _tmotor(url: str, page: str) -> list[Item]:
    title = plain((re.findall(r'<h1 class="title">.*?</h1>', page, re.S) or [""])[0])
    name = re.sub(r" ?-? ?\d ?PCS ?/ ?(?:SET|PAIR|BOX|\d ?PAIRS?)\b", "", title, flags=re.I)
    group = " ".join(re.findall(r'item_category\d?: "([^"]*)"', page)[:3]).lower()
    kind = next((k for rx, k in TM if re.search(rx, group)), "")
    if not name or not kind:
        return []
    tables, box = [], page.partition('class="basicParameterBox"')[2].split("testParameterBox")[0].split("Packing List")[0]
    for t in re.findall(r"<table.*?(?=<table|</table>)", box, re.S):
        cells = [[plain(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)] for row in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)]
        tables.append({_name(k): _value(v) for row in cells for k, v in zip(row[::2], row[1::2], strict=False) if k and v and len(v) <= 100})
    if not tables:
        return []
    kinds = [t for t in tables if re.fullmatch(r"\d+", t.get("KV", ""))]
    common = {k: v for t in tables if t not in kinds for k, v in t.items()}
    if kv := re.fullmatch(r"KV ?(\d+)", common.pop("Test Item", "")):
        common["KV"] = f"{kv[1]} KV"
    price, many = re.search(r"(?m)^\s*price: ([\d.]+)", page), re.search(r"\d ?PCS", title, re.I)
    usd = float(price[1]) / (int(many[0][0]) if many else 1) if price and float(price[1]) else None
    slug = url.rsplit("/", 1)[1].removesuffix(".html").lower().replace("_", ".")
    if not kinds:
        own = re.search(r"\d+", common.get("KV", "")) or re.search(r"KV ?(\d+)$", name)
        tests = _tested(page, own[own.lastindex or 0] if own else None) if kind == "bldc" else {}
        return [_part(slug, name, kind, common | tests, usd, url)] if len(common) > 2 else []
    here = re.search(r"kv ?(\d+)", name, re.I)
    short = re.sub(r",? ?-?kv ?\d+(?:/\d+)*", "", name, flags=re.I).strip()
    out = []
    for t in kinds:
        same = here is None or here[1] == t["KV"]
        id, kv = re.sub(r"-?kv\d+", "", slug) + f"-kv{t['KV']}", f"{t['KV']} KV"
        out.append(_part(id, f"{short} {kv}", kind, common | t | {"KV": kv} | (_tested(page, t["KV"]) if kind == "bldc" else {}), usd if same else None, url))
    return out


def grid(table: str) -> list[list[str]]:
    """The cells of a table. What reaches over several rows or columns is there once for each."""
    out: list[list[str]] = []
    over: dict[int, tuple[int, str]] = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S):
        cells, line = re.findall(r"<t[dh]([^>]*)>(.*?)</t[dh]>", row, re.S), []  # type: ignore[var-annotated]
        while cells or over.get(len(line), (0, ""))[0] > 0:
            left, text = over.get(len(line), (0, ""))
            if left > 0:
                over[len(line)] = (left - 1, text)
                line.append(text)
                continue
            how, text = cells.pop(0)
            down, wide = (min(60, int(m[1])) if (m := re.search(rf'{x}=["\'\s]*(\d+)', how)) else 1 for x in ("rowspan", "colspan"))
            for _ in range(max(1, wide)):
                over[len(line)] = (down - 1, plain(text))
                line.append(plain(text))
        out.append(line)
    return out


BENCH = {"motor": r"type|item", "prop": r"prop", "throttle": r"throttle", "volts": r"voltage", "grams": r"(?:recommended ?)?thrust",
         "watts": r"(?:input ?)?power", "rpm": r"rpm", "amps": r"current"}  # fmt: skip


def bench(page: str) -> list[dict[str, Any]]:
    """What the maker measured with real propellers: motor and prop in its words, and throttle in %, volts, grams, watts, rpm and amps."""
    out = []
    for t in re.findall(r"<table.*?</table>", page.partition("testParameterBox")[2], re.S):
        rows = grid(t)
        if rows and len(set(rows[0])) == 1 or len(rows) > 1 and rows[0] == rows[1]:
            rows = rows[1:]
        at = {n: i for n, rx in BENCH.items() for i, h in enumerate(rows[0] if rows else []) if re.match(rx, h, re.I)}
        if set(BENCH) - set(at):
            continue
        for r in rows[1:]:
            try:
                b: dict[str, Any] = {n: r[i] if n in ("motor", "prop") else float(re.sub(r"[%,\s]|V$", "", r[i])) for n, i in at.items()}
            except (ValueError, IndexError):
                continue
            if 0.85 < b["watts"] / max(0.01, b["volts"] * b["amps"]) < 1.15 and 0.5 < b["grams"] / b["watts"] < 50:  # otherwise the columns are mixed up
                out.append(b)
    return out


def _tested(page: str, kv: str | None, most: int = 5) -> dict[str, str]:
    """The bench tests of one winding, short enough to choose by."""
    runs: dict[tuple[float, str], list[dict[str, Any]]] = {}
    for b in bench(page):
        its, m = re.search(r"KV ?(\d+)", b["motor"], re.I), re.search(r"(\d+(?:\.\d+)?)\D{0,3}?[*x×] ?(\d+(?:\.\d+)?)", b["prop"])
        if m and (not kv or not its or its[1] == kv):
            runs.setdefault((round(b["volts"] / 3.7) * 3.7, f"{m[1]}x{m[2]} in"), []).append(b)
    out = {}
    for (_, prop), rows in list(runs.items())[:most]:
        rows = sorted(rows, key=lambda b: b["throttle"])
        some = [rows[0], rows[len(rows) // 2], rows[-1]] if len(rows) > 2 else rows
        out[f"Measured at {rows[0]['volts']:.3g} V with {prop}"] = ", ".join(f"{b['grams']:.0f} g for {b['watts']:.0f} W at {b['rpm']:.0f} rpm" for b in some)
    return out


# ------------------------------------------------------------------------------------------- T-Hobby, the small drones of T-Motor

THOBBY = "https://www.ligpower.com"  # T-Motor sells them under its new name
ODD = {"51466": (5.1, 4.66), "49436": (4.94, 3.6), "70403": (7.0, 4.0)}  # inches. The others are like 5143, 5.1 across with a pitch of 4.3
STATED = {"6143": 3, "51466": 3, "70403": 3, "7042": 2}  # blades, where one table says them and the next one doesn't


def thobby(web: Web, say: Callable[[str], None] = lambda _: None) -> tuple[str, list[Item]]:
    """Motors for small drones with what they pulled on the maker's bench, and propellers. Only the pages about small drones are followed."""
    todo, seen, out = [""], set(), []
    while todo:
        at = todo.pop()
        if at in seen:
            continue
        seen.add(at)
        try:
            page = web.text(f"{THOBBY}/{at}")
        except (urllib.error.HTTPError, Refused):
            continue
        if at and "fpv" not in _group(page):
            continue
        todo += [link for link in re.findall(rf'href="(?:{THOBBY})?/?(product/[\w.-]+\.html)"', page) if link not in seen]
        if at:
            out += _thobby(f"{THOBBY}/{at}", page)
        if len(seen) % 50 == 0:
            say(f"{len(seen)} pages read, {len(todo)} to go")
    return "Bench tests and lists of T-Motor for small drones", sorted(out, key=lambda i: (i.usd is None, i.id))


def _group(page: str) -> str:
    return " ".join(re.findall(r'item_category\d?: "([^"]*)"', page)[:3]).lower()


def blades(text: str) -> tuple[str, float, float, int] | None:
    """Name, inches across, pitch in inches and blades of a propeller that a bench test names, such as "T-HOBBY T5143S-3"."""
    t = re.sub(r"^T-HOBBY |^GEMFAN ", "", text.upper().replace("*", "X").replace("TRI", "3")).strip()
    t = re.sub(r"^(GF|HQ) ", r"\1", t)
    if re.search(r"DUCT|MM|\bD\d", t):
        return None
    if m := re.search(r"(\d+(?:\.\d+)?) ?X ?(\d+(?:\.\d+)?)", t):
        d, pitch, key = float(m[1]), float(m[2]), ""
    elif m := re.search(r"\d{4,5}", t):
        key = m[0]
        if key in ODD:
            d, pitch = ODD[key]
        elif len(key) == 4:
            d, pitch = (float(key[:2]) if key[:2] in ("10", "11", "13") else int(key[:2]) / 10), int(key[2:]) / 10
        else:
            return None
    else:
        return None
    n = re.search(r"^[ -]*(\d) ?- ?BLADE|^S?[ -]*(?:3|X ?\d|-\d)\b", t[m.end():])
    many = int(re.findall(r"\d", n[0])[0]) if n else STATED.get(key)
    return (t[: m.end()] + ("S" if t[m.end():].startswith("S") else ""), d, pitch, many) if many else None  # fmt: skip


def _thobby(url: str, page: str) -> list[Item]:
    title, group = plain((re.findall(r'<h1 class="title">.*?</h1>', page, re.S) or [""])[0]), _group(page)
    price = re.search(r"(?m)^\s*price: ([\d.]+)", page)
    usd = float(price[1]) if price and float(price[1]) else None
    slug = url.rsplit("/", 1)[1].removesuffix(".html").lower()
    if "propeller" in group:
        got, bag = blades(re.sub(r"\d ?Pairs?.*", "", title, flags=re.I) + "-3"), re.search(r"(\d) ?Pairs?", title, re.I)
        if not got or not bag:
            return []
        name, d, pitch, n = got
        return [Item(f"thobby-{name.lower().replace(' ', '-')}", f"T-Motor {name} propeller", "propeller", "T-Motor",
                     {"Diameter": f"{d:g} in", "Pitch": f"{pitch:g} in", "Blades": str(n), "In a bag": str(2 * int(bag[1]))},
                     usd=round(usd / 2 / int(bag[1]), 2) if usd else None, url=url)]  # fmt: skip
    if "motor" not in group:
        return []
    kinds: list[dict[str, str]] = []
    for t in re.findall(r"<table.*?</table>", page.partition('class="basicParameterBox"')[2].split("testParameterBox")[0], re.S):
        for row in grid(t):
            for k, v in zip(row[::2], row[1::2], strict=False):
                k = "KV" if k == "Test Item" else _name(k).replace("(Incl. Cable)", "(Incl.Cable)")
                if k == "KV" and (kv := re.search(r"\d+", v)):
                    kinds.append({"KV": f"{kv[0]} KV"})
                elif k and v and kinds:
                    kinds[-1][k] = _value(v)
    title = re.sub(r"\s+", " ", title).replace("T-HOBBY ", "")
    model = re.split(r"(?i) (?:fpv|brushless|racing|motor|tiny|\d+-\d+(?:mm|s|\"))\b| \d\"| ?-?kv ?\d", title)[0].strip()
    base, own = re.sub(r"-?kv\d+|-?fpv-motor", "", slug), re.search(r"kv(\d+)", slug)
    out = []
    for facts in kinds:
        kv = facts["KV"].split()[0]
        specs = {k: v for k, v in facts.items() if not re.search(r"^(?:Configuration|Lead)$", k)}
        if stator := re.search(r"(?<!\d)(\d\d)(\d\d(?:\.\d)?)(?![\d.])", model):
            specs["Stator"] = f"{int(stator[1])} × {float(stator[2]):g} mm"
        weight = next((v for k, v in facts.items() if k.startswith("Weight")), "")
        n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", next((v for k, v in facts.items() if "Dimension" in k), ""))]
        name = f"T-Motor {model} brushless motor {kv} KV"
        out.append(Item(f"thobby-{base}-kv{kv}", name, "bldc", "T-Motor", specs | _pulled(page, kv),
                        size_mm=[n[0], n[0], n[1]] if len(n) == 2 else None, round=len(n) == 2,
                        grams=next((lo for x, lo, _ in amounts(weight) if x == "g" and lo > 0), None),
                        usd=usd if not own or own[1] == kv else None, url=url))  # fmt: skip
    return out


def _pulled(page: str, kv: str, points: int = 5) -> dict[str, str]:
    """The bench tests of one winding, each with a few points from idle to full power."""
    runs: dict[tuple[float, tuple[str, float, float, int]], list[dict[str, Any]]] = {}
    for b in bench(page):
        its, prop = re.search(r"KV ?(\d+)|(\d{3,5}) ?(?:KV)?$", b["motor"], re.I), blades(b["prop"])
        if prop and its and kv in its.groups():
            runs.setdefault((round(b["volts"] / 4), prop), []).append(b)
    out = {}
    for (_, (name, d, pitch, n)), rows in runs.items():
        rows.sort(key=lambda b: b["throttle"])
        usual = sorted(b["grams"] / b["rpm"] ** 2 for b in rows)[len(rows) // 2]  # thrust goes with the square of the speed, so a slip of the pen shows
        rows = [b for b in rows if 0.6 < b["grams"] / b["rpm"] ** 2 / usual < 1.6]
        some = [rows[round(i * (len(rows) - 1) / (points - 1))] for i in range(points)] if len(rows) > points else rows
        out[f"Measured at {rows[0]['volts']:.3g} V with {name}, {d:g}x{pitch:g}x{n} in"] = ", ".join(
            f"{b['grams']:.0f} g for {b['watts']:.0f} W at {b['rpm']:.0f} rpm" for b in some)
    return out


def _name(k: str) -> str:
    return re.sub(r"\s*\(\s*", " (", k.replace("（", "(").replace("）", ")")).strip().rstrip(":：")[:48]


THEIRS = {"Φ": "⌀", "Ø": "⌀", "：": ": ", "*": " × ", "℃": "°C", "（": " (", "）": ")", "，": ", "}


def _value(v: str) -> str:
    return "".join(THEIRS.get(c, c) for c in v)


def _mm(v: str | None) -> float | None:
    return next((lo for x, lo, _ in amounts(v or "") if x == "mm" and lo > 0), None)


def _part(slug: str, name: str, kind: str, facts: dict[str, str], usd: float | None, url: str) -> Item:
    specs = {k: v for k, v in facts.items() if not re.search(r"pack|recommend|cable$|logo|copper|stator|balance|insulation|magnet|cooling|^bearing", k, re.I)}
    weight = next((v for k, v in specs.items() if re.search(r"weight", k, re.I)), "")
    grams = next((lo for x, lo, _ in amounts(weight) if x == "g" and lo > 0), None)
    size, is_round = None, False
    for k, v in list(specs.items()):
        n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
        if re.fullmatch(r"(?:motor |product |esc )?(?:size|dimensions?)(?: \(.*\))?", k, re.I) and "mm" in v and all(x < 1000 for x in n):
            if "⌀" in v and len(n) == 2:
                size, is_round = [n[0], n[0], n[1]], True
            elif len(n) == 3:
                size = n
    if not size and (across := _mm(specs.get("Diameter"))) and (high := _mm(specs.get("Height"))):
        size, is_round = [across, across, high], True
    if kind == "propeller" and (m := re.search(r"([A-Z]+) ?(\d+(?:\.\d+)?) ?[*x×] ?(\d+(?:\.\d+)?)", name)):
        name = f"T-Motor {m[1]} {m[2]}x{m[3]} {'pusher ' if 'push' in name.lower() else ''}propeller"
        specs = {"Diameter": f"{m[2]} in", "Pitch": f"{m[3]} in"} | specs
    if kind == "propeller" and "single blade" in " ".join(specs).lower() and re.search(r"fold|separated", " ".join(specs.values()).lower()):
        grams = None  # the page weighs one of its blades
    if kind == "propeller" and "propeller" not in name:
        name = f"T-Motor {name} propeller"
    if kind == "bldc" and "KV" not in specs and (m := re.search(r"KV ?(\d+)$", name)):
        specs["KV"] = f"{m[1]} KV"
    if len(name) < 40 and kind != "propeller" and not re.search(r"motor|esc\b", name, re.I):
        name += {"bldc": " brushless motor", "esc": " ESC"}[kind]
    return Item(
        id="tmotor-" + re.sub(r"[^a-z0-9.]+", "-", slug).strip("-")[:72],
        name=name,
        kind=kind,
        maker="T-Motor",
        specs=specs,
        size_mm=size,
        round=is_round,
        grams=grams,
        usd=round(usd, 2) if usd else None,
        url=url,
    )


# ------------------------------------------------------------------------------------------- Dynamixel

ROBOTIS = "https://raw.githubusercontent.com/ROBOTIS-GIT/emanual/master/_data/"
SERIES = {"x": "x", "mx": "mx", "p": "p", "pro": "pro", "proa": "pro", "y": "y"}  # file: folder of its manual
SAYS = {
    "stalltorque": "Stall torque",
    "noloadspeed": "No-load speed",
    "voltage_en": "Voltage",
    "gearratio": "Gear ratio",
    "resolution": "Resolution",
    "backlash": "Backlash",
    "motor": "Motor",
    "encoder": "Encoder",
    "physicalconnection": "Connection",
    "standbycurrent": "Standby current",
    "opvoltage": "Voltage",
    "conttorque": "Continuous torque",
    "contspeed": "Continuous speed",
    "contcurrent": "Continuous current",
    "maximumtorque": "Most torque",
    "maximumcurrent": "Most current",
    "output": "Power",
    "radialload_en": "Radial load",
    "axialload": "Axial load",
    "gear_material": "Gears",
    "temperature": "Operating temperature",
}


MARKS = r"\*\*|`|\(#[^)]*\)|\[\(see.*?\)\]|\[|\]"  # their Markdown


def dynamixel(web: Web) -> tuple[str, list[Item]]:
    """Smart servos of ROBOTIS, from the data files behind their manuals."""
    import yaml

    out = []
    for file, folder in SERIES.items():
        text = web.text(f"{ROBOTIS}dxl_{file}_info.yml")
        named = set(re.findall(r"&(\w+)", text))
        text = re.sub(r"(?m)(:\s+)\*(\w+)", lambda m, have=named: m[0] if m[2] in have else f"{m[1]}null", text)  # one of them points at nothing
        for id, d in yaml.safe_load(text).items():
            if id.startswith("common") or not isinstance(d, dict) or "weight" not in d:
                continue
            said = {k: re.sub(MARKS, "", plain(re.sub(r"<br ?/?>", ", ", str(v)))).strip() for k, v in d.items() if v}
            size = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", said.get("dimensions", ""))]
            grams = next((lo for x, lo, _ in amounts(said["weight"]) if x == "g"), None)
            out.append(
                Item(
                    id=f"dynamixel-{id.lower()}",
                    name=f"Dynamixel {id.upper()} smart servo",
                    kind="servo",
                    maker="ROBOTIS",
                    specs={name: said[k][:120] for k, name in SAYS.items() if said.get(k) not in (None, "-", "N/A")},
                    size_mm=size if len(size) == 3 else [size[0], size[0], size[1]] if len(size) == 2 and "Ø" in said["dimensions"] else None,
                    round="Ø" in said.get("dimensions", ""),
                    grams=grams,
                    url=f"https://emanual.robotis.com/docs/en/dxl/{folder}/{id.lower()}/",
                )
            )
    return "Data files of the ROBOTIS e-Manual", out
