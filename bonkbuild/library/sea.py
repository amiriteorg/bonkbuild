"""Parts that go under water: watertight tubes and caps with the depth they are made for, thrusters, lights, cable glands, tethers and sensors.

Like in shops.py only facts are taken, as the page writes them, each with the link to its page.
"""

from __future__ import annotations

import html
import json
import re

from .item import Item
from .more import Say, _each, _map, _slug
from .shops import _mm, _name, grid, plain
from .shops import _value as _theirs
from .web import Web

BLUE = "https://bluerobotics.com"
SKIP = r"/store/(?:rov|boat|retired|uncategorized|other/education|the-reef)/|sticker|poster|-kit/|integration|mounting-bracket"
KIND = (  # the first that is in its name or address decides
    (r"battery-(?:li|lp)|mega-battery", "battery"), (r"charger", "charger"), (r"(?:m200|m500)-motor", "bldc"), (r"propeller", "propeller"),
    (r"speed-controllers", "esc"), (r"lights/lumen|led-indicator", "led"), (r"grippers", "actuator"), (r"bracket", "bracket"), (r"spare-comp|-core/", "other"),
    (r"thrusters/.*thruster", "thruster"), (r"o-ring", "oring"), (r"buoyancy|ballast", "float"), (r"camtilt|tilt-mount|clamp|rails|etray", "bracket"),
    (r"bec-|otps1kw-asm|psm-", "regulator"), (r"navigator", "flight"), (r"raspberry", "board"), (r"switch-10", "switch"),
    (r"tools?/|tools-supplies/tool|pry-tool|vacuum-pump|wrench|stripper|epoxy|potting|molykote|lubricant|desiccant|grease", "tool"),
    (r"rov-tether-(?!wetlink-connector-b)|cab-tether", "cable"), (r"sonars|sensors-cameras|celsius|sos-probe", "sensor"),
    (r"penetrator|connector|vent|prv-|plug", "connector"),
    (r"cables-connectors/cables|subsea-cable|cab-pur|extension-cables|cab-", "cable"),
    (r"watertight|wte|flange|end-cap", "hull"),
)  # fmt: skip
TITLES = (
    ("Tube ID", "Watertight tube"),
    ("Dome", "Dome for a watertight tube"),
    ("Flange OD", "Flange for a watertight tube"),
    ("End Cap", "End cap for a watertight tube"),
)
MARKS = r"(?<!I)[¹²³*†]"  # they point to notes below the table. I²C is a name


def _value(v: str) -> str:
    return _theirs(v.replace("*", "")).strip()


def bluerobotics(web: Web, say: Say = lambda _: None) -> tuple[str, list[Item]]:
    urls = [u for u in _map(web, f"{BLUE}/product-sitemap.xml") if "/store/" in u and not re.search(SKIP, u)]
    return "Specification tables of Blue Robotics", sorted(_each(urls, web, _blue, say), key=lambda i: (i.usd is None, i.id))  # some are on two pages


def _clean(k: str) -> str:
    """`Thickness ¹ (L)` is `Thickness`: the letter only points into a drawing."""
    return re.sub(r"\s*\([A-Z]\)$", "", re.sub(r"\s+", " ", _name(re.sub(MARKS, "", k)))).strip()


def _sold(page: str) -> tuple[str, dict[str, tuple[str, float | None]]]:
    """What the page sells: its name, and what each number stands for and costs."""
    name, out = "", {}
    for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        for one in (json.loads(block).get("@graph") or []) if "Product" in block else []:
            if one.get("@type") in ("Product", "ProductGroup"):
                name = plain(one.get("name", ""))
                costs = [p for o in one.get("offers") or [] for p in o.get("priceSpecification") or [] if p.get("priceCurrency") == "USD"]
                if one.get("sku"):
                    out[one["sku"]] = ("", float(costs[0]["price"] or 0) or None if costs else None)
    if found := re.search(r'data-product_variations="([^"]*)"', page):
        kinds = json.loads(html.unescape(found[1])) or []
        out = {} if kinds else out  # the page itself has a number too, which nobody can order
        for v in kinds:
            what = ", ".join(f"{k.split('_', 1)[1].replace('-', ' ')} {a}" if str(a).isdigit() else plain(str(a)) for k, a in v["attributes"].items() if a)
            out[v["sku"]] = (what, float(v["display_price"] or 0) or None)
    return name, out


def _facts(table: list[list[str]]) -> dict[str, str]:
    """A table with a name and a value in every line. A line that is one single cell opens a new group."""
    out: dict[str, str] = {}
    group = ""
    for line in table[1:]:
        k, v = _clean(line[0]), line[1] if len(line) > 1 else ""
        if len({*line}) == 1:
            group = k
        elif k and re.search(r"\w", v) and v not in ("NA", "N/A"):
            k = f"{group}: {k}" if k in out and group else k
            if group.startswith("Weight in"):
                k = group if group not in out else f"{group}, {k}"
            out.setdefault(k[:48], _value(v)[:120])
    return out


def _by_model(table: list[list[str]]) -> dict[str, dict[str, str]]:
    """A table that compares models, one in every column or one in every line: what it says about each."""
    head = [_clean(c) for c in table[0]]
    down = {h: _facts([["", ""], *([row[0], row[i]] for row in table[1:] if len(row) > i)]) for i, h in enumerate(head) if i and h}
    along = {_clean(row[0]): {h[:48]: _value(v)[:120] for h, v in zip(head[1:], row[1:], strict=False) if h and re.search(r"\w", v)}
             for row in table[1:] if row[0]}  # fmt: skip
    return along | down


def _same(what: str, models: dict[str, dict[str, str]]) -> dict[str, str]:
    flat = lambda s: " ".join(re.findall(r"[a-z0-9.]+", s.lower()))  # noqa: E731
    fits = [m for m in models if flat(m) and f" {flat(m)} " in f" {flat(what)} "]
    return models[max(fits, key=len)] if fits else {}


def _foam(what: str, specs: dict[str, str]) -> tuple[dict[str, str], list[float] | None]:
    """One page sells foam in several sizes and says `(1) 148 g (2) 2268 g`. Takes out what belongs to this one."""
    size = [round(float(n) * 25.4) for n in re.findall(r"([\d.]+) in\b", what)]
    lists = {k: re.split(r"\s*\(\d\)\s*", v)[1:] for k, v in specs.items() if v.startswith("(1)")}
    all_ = next(([float(n) for n in re.findall(r"\d+", one)] for k, v in lists.items() if k.lower().startswith("sizes") for one in v if all(
        min(abs(a - float(b)) for b in re.findall(r"\d+", one)) <= 2 for a in size)), None) if size else None  # fmt: skip
    if not all_:
        return {k: v for k, v in specs.items() if k not in lists}, None
    at = next(i for k, v in lists.items() if k.lower().startswith("sizes") for i, one in enumerate(v) if [float(n) for n in re.findall(r"\d+", one)] == all_)
    return {("Size" if k.lower().startswith("sizes") else k): (lists[k][at] if k in lists else v) for k, v in specs.items()}, all_


def _blue(url: str, page: str) -> list[Item]:
    page = re.sub(r'<table class="variations".*?</table>', "", re.sub(r"<sup>\s*2\s*</sup>", "²", page), flags=re.S)
    title, sold = _sold(page)
    path = url.split("/store/")[1].replace("cables-connectors/", "", 1) if "/cables/" not in url else url
    kind = next((k for rx, k in KIND if re.search(rx, path)), "other")
    tables = [g for t in re.findall(r"<table.*?</table>", page, re.S) if (g := grid(t)) and g[0]]
    out, facts, models = [], {}, {}  # type: ignore[var-annotated]
    for g in tables:
        head = [_clean(c) for c in g[0]]
        if head[0] == "Parameter":
            facts = facts or _facts(g)
            continue
        if any(re.fullmatch(r"Part Number|Product SKU", _clean(row[0])) for row in g[1:]):  # it lies on its side
            wide = max(map(len, g))
            g = [[row[i] if i < len(row) else "" for row in g] for i in range(wide)]
            head = [_clean(c) for c in g[0]]
        no = next((i for i, h in enumerate(head) if re.fullmatch(r"(?:Part Number|Product SKU)", h)), None)
        if no is None:
            models |= _by_model(g) if len(head) > 2 else {}
            continue
        what = next((t for word, t in TITLES if any(word in h for h in head)), title) if kind == "hull" else title
        for row in g[1:]:
            if len(row) == len(head) and re.fullmatch(r"BR-[\d-]+", row[no]):
                cells = [(h, v) for i, (h, v) in enumerate(zip(head, row, strict=True)) if h and i != no and not v.startswith("Note")]
                specs = {h[:48]: _value(v)[:120] for h, v in cells if v not in ("", "NA", "-")}
                out.append(_item(url, what, kind, row[no], specs, sold, f"{head[0]} {row[0]}"))
    if not out and len(sold) == 1:
        out = [_item(url, title, kind, next(iter(sold)), facts, sold)]
    elif not out:
        out = [_item(url, title, kind, no, facts or _same(what, models), sold) for no, (what, _) in sold.items()]
    return [i for i in out if i.specs or i.usd]


def _item(url: str, title: str, kind: str, no: str, specs: dict[str, str], sold: dict[str, tuple[str, float | None]], first: str = "") -> Item:
    what, usd = sold.get(no, (first, None))
    foam: list[float] | None = None
    if kind == "float":
        specs, foam = _foam(what, specs)
    has = lambda *names: next((v for n in names for k, v in specs.items() if k.startswith(n)), None)  # noqa: E731
    if title.endswith("watertight tube") or title == "Watertight tube":
        long = has("Overall Length") if title == "Watertight tube" else has("Hole Configuration")
        stuff = re.split(r" 6061| 7075|,", has("Tube Material/Finish", "Material") or "")[0].lower()
        stuff = "polycarbonate" if "polycarbonate" in stuff else stuff
        if title == "Watertight tube":
            long = f"{long} long" if long else ""
        for a, b in (("Thru", "holes"), ("Threaded", "threaded"), ("Blank (No holes)", "no holes")):
            long = (long or "").replace(a, b)
        what = ", ".join(x for x in (has("Series Diameter"), stuff, long) if x)
    if deep := has("Depth Rating", "Pressure Rating", "Maximum Tested Depth", "Max Depth", "Maximum Depth"):
        specs = {k: v for k, v in specs.items() if v != deep} | {"Depth rating": deep}
    if kind == "propeller":
        specs = specs | {"For": "water"}
    if wet := has("Weight in Water"):
        specs = {k: v for k, v in specs.items() if not k.startswith("Weight in Water")} | {"Weight in water": wet}
    weight = has("Weight in Air", "Weight")
    grams = _grams(weight) if weight else None
    size, round_ = None, False
    across, long_ = _mm(has("Tube OD", "Overall Diameter", "Outer Diameter", "Diameter")), _mm(has("Overall Length", "Length", "Thickness"))
    if inner := _mm(has("Dome Internal Radius")):
        wall = _mm(has("Dome Wall Thickness")) or 0
        across, long_ = 2 * (inner + wall), inner + wall
    if box := re.match(r"(\d+(?:\.\d+)?) ?(?:mm)? ?x ?(\d+(?:\.\d+)?) ?(?:mm)? ?x ?(\d+(?:\.\d+)?) ?mm", has("Size", "Dimensions") or ""):
        size = [float(x) for x in box.groups()]
    elif across and long_:
        size, round_ = [round(across, 1), round(across, 1), round(long_, 1)], True
    size, round_ = (foam, False) if foam else (size, round_)
    name = " ".join(f"Blue Robotics {title}{', ' if what else ''}{what}".split())
    return Item(f"blue-{_slug(no)}", name[:110], kind, "Blue Robotics", specs, size_mm=size, round=round_, grams=grams, usd=usd, url=url)


def _grams(v: str) -> float | None:
    m = re.search(r"([\d,]+(?:\.\d+)?) ?(kg|g)\b(?!/)", v)
    return round(float(m[1].replace(",", "")) * (1000 if m[2] == "kg" else 1), 1) or None if m else None
