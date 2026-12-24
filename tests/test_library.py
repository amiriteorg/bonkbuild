"""The list of parts: units, search, how pages are read, and that nothing gets in without a quote."""

import html
import json
import re
from importlib import import_module

import pytest

from bonkbuild.api import handle
from bonkbuild.library import scout, update
from bonkbuild.library.item import KINDS, Item, amounts
from bonkbuild.library.web import Refused, Web

f = import_module("bonkbuild.library.find")  # the package has a function with that name


@pytest.fixture
def home(tmp_path, monkeypatch):
    """The user's own folder, empty, and a list that forgets it afterwards."""
    monkeypatch.setenv("BONKBUILD_HOME", str(tmp_path))
    f.forget()
    yield tmp_path / "library"
    f.forget()


class Pages(Web):
    """A web with only these pages."""

    def __init__(self, **pages):
        super().__init__(wait=0)
        self.pages = pages

    def _open(self, url, to=None):
        for name, text in {"robots": "", **self.pages}.items():
            if name in url:
                return text.encode()
        raise AssertionError(f"nobody should read {url}")


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("20 kg·cm", [("Nm", 1.96, 1.96)]),
        ("6 V to 12 V", [("V", 6, 12)]),
        ("4.5-28 V", [("V", 4.5, 28)]),
        ("900KV", [("kv", 900, 900)]),
        ("250 mA", [("A", 0.25, 0.25)]),
        ("1,500 mAh", [("Ah", 1.5, 1.5)]),
        ("0.5 in", [("mm", 12.7, 12.7)]),
        ('5/8"', [("mm", 15.88, 15.88)]),
        ("1-1/4 in", [("mm", 31.75, 31.75)]),
        ("5.00”", [("mm", 127, 127)]),
        ("12/24 V", [("V", 24, 24)]),
        ("20.5 Nm/kg", []),
        ("7.4V/2A", [("V", 7.4, 7.4), ("A", 2, 2)]),
        ("model A4988", []),
    ],
)
def test_units(text, want):
    got = [(w, round(a, 2), round(b, 2)) for w, a, b in amounts(text)]
    assert got == want


@pytest.mark.parametrize(
    ("q", "kind", "in_name"),
    [
        ("M3x12 countersunk screw", "screw", "M3 × 12"),
        ("bearing 8 mm bore 22 mm outside", "bearing", "608"),
        ("ball bearing 8 mm", "bearing", "608"),
        ("servo 20 kg·cm under $30", "servo", "servo"),
        ("LiPo charger 1A", "charger", ""),
        ("10x4.7 propeller", "propeller", "10x4.7"),
        ("resistor 10k 0402", "resistor", ""),
        ("M3 nut", "nut", "M3"),
        ("6 axis IMU", "sensor", "accelerometer"),
        ("ESP32 board with wifi", "board", "ESP32"),
        ("2207 motor 1750kv", "bldc", "2207"),
        ("Peltier 12V 5A", "cooler", "Peltier"),
        ("fan 40 mm 5V", "fan", "fan"),
        ("rotary encoder 2048 PPR", "encoder", "encoder"),
        ("stepper motor NEMA 17", "stepper", "NEMA17"),
        ("pressure sensor 10 bar", "sensor", "pressure"),
        ("LiPo 3S 450 mAh", "battery", "450mAh 3S"),
        ("robot joint actuator 20 Nm", "actuator", "AK80-9"),
        ("underwater thruster", "thruster", "thruster"),
    ],
)
def test_a_search_gives_what_was_asked_for(q, kind, in_name):
    top = f.find(q, limit=1)[0]
    assert top.kind == kind and in_name.lower() in top.name.lower(), top


def test_a_servo_has_the_torque_and_the_price_that_were_asked_for():
    for i, fit, says in f.rated("servo 20 kg·cm under $30", limit=5):
        torque = [x for v in i.specs.values() for what, *_, x in amounts(v) if what == "Nm"] + [x for what, *_, x in amounts(i.name) if what == "Nm"]
        assert i.kind == "servo" and f.fits(fit, says) and i.usd <= 30 and max(torque) >= 20 * 0.0980665 * 0.999, i


def test_a_price_limit_is_kept():
    assert all(i.usd is None or i.usd <= 30 for i in f.find("servo under $30", limit=20))


@pytest.mark.parametrize("q", ["gas turbine", "smoke detector module", "thermal printer module", "E-ink display 2.9 inch", "time machine core", "load cell 5 kg", "turbocharger"])
def test_what_the_list_doesnt_have_isnt_called_a_match(q):
    assert not any(f.fits(fit, says) for _, fit, says in f.rated(q))


def test_things_for_under_water_are_found():
    first = lambda q: f.find(q, limit=1)[0]  # noqa: E731
    tube = first("watertight acrylic tube 100 mm 100 m depth")
    assert tube.kind == "hull" and "tube" in tube.name and "100 mm" in tube.name
    assert "~100 m" in first("depth sensor 100 m").name and "100 m" in first("tether 100 m neutrally buoyant").name  # a number in the name counts too
    assert first("propeller under water").specs["For"] == "water" and "Slip Ring" in first("slip ring").name and "Gland" in first("cable gland").name
    assert "steel" in first("steel tube 25 mm").name  # and not the carbon tube that has exactly 25 mm


def test_every_part_has_a_kind_a_source_and_an_id_of_its_own():
    parts = f.shelf()
    assert len(parts) > 11000
    for i in parts.values():
        assert i.kind in KINDS and i.source and i.name and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", i.id), i
        assert not i.url or i.url.startswith("https://"), i
        assert not i.size_mm or len(i.size_mm) == 3 and all(v > 0 for v in i.size_mm), i
        assert i.grams is None or i.grams >= 0, i


def test_what_the_page_gets():
    r = handle({"op": "find", "q": "stepper motor", "kind": "<b>"})
    assert r["total"] == len(f.shelf()) and r["items"][0]["kind_name"] and {s["id"] for s in r["sources"]} >= {"standards", "jlc", "apc"}
    assert handle({"op": "find", "q": "", "kind": ""})["items"] == []
    assert handle({"op": "find", "q": "((( \\ $$ 5..5 kg", "kind": ""})["total"]
    json.dumps(r)


def test_robots_txt_is_followed_and_redirects_stay_public():
    w = Pages(robots="User-agent: *\nDisallow: /private", page="hello")
    assert w.get("https://shop.example/page") == b"hello"
    with pytest.raises(Refused):
        w.get("https://shop.example/private/page")
    move = next(h for h in Web(ok=scout.public).opener.handlers if type(h).__name__ == "_Moved")
    with pytest.raises(Refused):
        move.redirect_request(None, None, 302, "", {}, "http://127.0.0.1:8787/api")


@pytest.mark.parametrize("url", ["http://example.com/", "https://127.0.0.1/", "https://192.168.1.1/", "https://localhost/", "https://user@1.1.1.1/", "https://1.1.1.1:8443/", "file:///etc/hosts"])
def test_only_public_pages_are_opened(url):
    assert not scout.public(url)


PAGE = """<html><script>var price = "$1";</script><h1>Volt X2216 motor</h1><p>KV: 900</p><p>Size: &Phi;27.8&times;34 mm</p><p>Weight: 75 g</p>
<script type="application/ld+json">{"price": "19.90 USD"}</script></html>"""


def fact(field, value, quote):
    return scout.Fact(field=field, value=value, quote=quote)


def test_only_what_the_page_says_gets_into_the_list():
    x = scout.Found(name="Volt X2216 motor", kind="bldc", url="https://shop.example/x2216", facts=[
        fact("Motor size", "Φ27.8×34 mm", "Size: Φ27.8×34 mm"), fact("weight", "75 g", "Weight: 75 g"), fact("price", "$19.90", '"price": "19.90 USD"'),
        fact("KV", "900 KV", "KV: 900"), fact("Max current", "20 A", "Max current: 20 A"), fact("Thrust", "1200 g", "Weight: 75 g"), fact("Trick", "$1", 'price = "$1"'),
    ])  # fmt: skip
    i = scout.item(x, scout.text_of(x.url, Pages(x2216=PAGE)))
    assert (i.size_mm, i.round, i.grams, i.usd, i.specs) == ([27.8, 27.8, 34.0], True, 75, 19.9, {"KV": "900 KV"})
    assert scout.item(x.model_copy(update={"name": "Other Z9999"}), "a page about something else") is None


def test_what_was_found_is_there_next_time(home):
    scout.remember([Item(id="yours-volt-x2216", name="Volt X2216 brushless motor", kind="bldc", specs={"KV": "900 KV"}, source="yours", checked="2026-01-01")])
    assert f.get("yours-volt-x2216").specs == {"KV": "900 KV"} and any(i.id == "yours-volt-x2216" for i in f.find("brushless motor 900 kv"))
    scout.remember([Item(id="yours-second", name="Second", kind="other")])
    assert f.get("yours-volt-x2216") and f.get("yours-second")


def test_a_broken_or_older_list_in_the_users_folder_changes_nothing(home):
    n = len(f.shelf())
    home.mkdir(parents=True)
    (home / "jlc.jsonl").write_text('{"id": "jlc", "checked": "2020-01-01", "parts": 0}\n', encoding="utf-8")
    (home / "apc.jsonl").write_text("<html>not found", encoding="utf-8")
    f.forget()
    assert len(f.shelf()) == n and len(f.sources()) >= 3


def test_a_source_that_lost_its_parts_keeps_the_old_list(tmp_path, monkeypatch):
    from bonkbuild.library import sources

    many = [Item(id=f"apc-{n}", name=str(n), kind="propeller") for n in range(10)]
    monkeypatch.setitem(sources.ALL, "apc", lambda web: ("APC", many))
    said = []
    assert update.collect(["apc"], out=tmp_path, say=said.append) == 0
    monkeypatch.setitem(sources.ALL, "apc", lambda web: ("APC", many[:3]))
    assert update.collect(["apc"], out=tmp_path, say=said.append) == 1
    assert f.read(tmp_path / "apc.jsonl")[0]["parts"] == 10 and "kept the old list" in said[-1]
    with pytest.raises(ValueError):
        update.collect(["nowhere"], out=tmp_path)


def test_new_lists_are_fetched_whole_or_not_at_all(home, monkeypatch):
    good = '{"id": "apc", "name": "APC", "url": "https://x", "checked": "2099-01-01", "parts": 1}\n{"id": "apc-new", "name": "New", "kind": "propeller"}\n'
    half = '{"id": "jlc", "name": "JLC", "url": "https://x", "checked": "2099-01-01", "parts": 2}\n{"id": "lcsc-1", "name": "One", "kind": "chip"}\n'
    monkeypatch.setattr("bonkbuild.library.web.Web", lambda **_: Pages(**{"apc.jsonl": good, "jlc.jsonl": half, "standards.jsonl": "404", "pololu.jsonl": "404"}))
    monkeypatch.delenv("BONKBUILD_OFFLINE", raising=False)
    update.fetch(lambda _: None)
    assert f.get("apc-new") and not f.get("lcsc-1") and f.get("lcsc-c25744") and [p.name for p in home.glob("*.jsonl")] == ["apc.jsonl"]


def test_nothing_is_fetched_when_the_user_says_so(home, monkeypatch):
    monkeypatch.setenv("BONKBUILD_OFFLINE", "1")
    monkeypatch.setattr(update, "fetch", lambda *_: pytest.fail("it went online"))
    update.freshen(days=-1)


GOBILDA = """<ul class="breadcrumbs"><li><a>MOTION</a></li><li><a>Motors</a></li></ul><h1 class="productView-title">5203 Series Yellow Jacket Planetary Gear Motor</h1>
<meta property="product:price:amount" content="54.99" /><script>"sku": "5203-2402-0019"</script><table>
<tr><th scope="row" class="product-specsTable-headerCell">Stall Torque @12VDC</th> <td class="product-specsTable-cell">24.3 kg.cm (338 oz-in)</td></tr>
<tr><th scope="row" class="product-specsTable-headerCell">Nominal Voltage</th> <td class="product-specsTable-cell">12VDC</td></tr>
<tr><th scope="row" class="product-specsTable-headerCell">Weight</th> <td class="product-specsTable-cell">437g</td></tr></table>"""

TMOTOR = """<h1 class="title">MN5008 UAV Motor KV340 </h1><div class="basicParameterBox"><table><tr><td>Motor Size</td><td>&Phi;55.6*32mm</td><td>Configuration</td><td>24N28P</td></tr></tbody>
<table><tr><td>KV</td><td>170</td><td>Motor Weight&#65288;Incl. Cable&#65289;</td><td>128g</td></tr></table>
<table><tr><td>KV</td><td>340</td><td>Motor Weight&#65288;Incl. Cable&#65289;</td><td>135g</td></tr></table></div><div class="testParameterBox"><table><tr><td>40%</td><td>23</td></tr></table></div>
<script>item_category: "Multi-rotor UAV Power", item_category2: "Multi-rotor UAV Motors",
  price: 89.99</script>"""


def test_shop_tables_are_read():
    from bonkbuild.library import shops

    m = shops._gobilda("https://www.gobilda.com/a-motor/", GOBILDA)
    assert (m.id, m.kind, m.usd, m.grams) == ("gobilda-5203-2402-0019", "gearmotor", 54.99, 437) and m.specs["Stall Torque @12VDC"] == "24.3 kg.cm (338 oz-in)"
    assert f._meets(m, "Nm", "least", 2.3, 2.3) > 0.9 and f._meets(m, "Nm", "least", 2.5, 2.5) == 0
    a, b = shops._tmotor("https://store.tmotor.com/product/mn5008-kv340.html", TMOTOR)
    assert (a.id, a.usd, a.grams) == ("tmotor-mn5008-kv170", None, 128) and (b.id, b.usd, b.grams, b.size_mm) == ("tmotor-mn5008-kv340", 89.99, 135, [55.6, 55.6, 32])
    assert b.kind == "bldc" and "40%" not in b.specs  # the price is that of the winding on the page, and the test bench isn't a specification


def test_the_shops_are_visited_once_a_month_and_the_files_every_week(home, monkeypatch):
    import datetime

    day = lambda n: (datetime.date.today() - datetime.timedelta(days=n)).isoformat()  # noqa: E731
    monkeypatch.setattr(update, "sources", lambda: [{"id": "jlc", "checked": day(7)}, {"id": "apc", "checked": day(2)}, {"id": "pololu", "checked": day(20)}, {"id": "tmotor", "checked": day(28)}])
    assert {"jlc", "tmotor"} <= set(update.due()) and not {"apc", "pololu"} & set(update.due())


def test_the_page_loads_every_list():
    from pathlib import Path

    text = (Path(__file__).parents[1] / "web" / "worker.js").read_text(encoding="utf-8")
    assert json.loads(re.search(r"const LISTS = (\[.*?\]);", text)[1]) == list(update.SOURCES)


def test_a_page_that_cant_be_checked_gets_a_second_try(home, monkeypatch):
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    from bonkbuild import models

    asked = []

    def reply(messages, info):
        asked.append(str(messages[-1]))
        fine = {"n": 1, "name": "Volt X2216 motor", "kind": "bldc", "url": "https://shop.example/x2216", "facts": [{"field": "KV", "value": "900", "quote": "KV: 900"}]}
        lost = {"n": 2, "name": "Tiny printer TP58", "kind": "other", "url": "https://shop.example/tp58", "facts": [{"field": "Voltage", "value": "5 V", "quote": "Voltage: 5 V"}]}
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"parts": [fine, lost] if len(asked) == 1 else [lost | {"url": "https://other.example/good"}]})])

    monkeypatch.setattr(models, "online", lambda name: FunctionModel(reply))
    monkeypatch.setattr(scout, "public", lambda url: True)
    got = scout.scout(["motor 900 KV", "thermal printer"], "claude-code", Pages(x2216=PAGE, tp58="nothing here", good="TP58 printer. Voltage: 5 V"))
    assert [i.name for i in got] == ["Volt X2216 motor", "Tiny printer TP58"] and len(asked) == 2
    assert "the quotes aren't on it" in asked[1] and "motor 900 KV" not in asked[1]


def test_what_is_for_a_part_comes_after_the_part():
    top = [i.name for i in f.find("camera", limit=4)]
    assert all("Camera" in re.split(" for | compatible with ", n)[0] for n in top), top  # a camera for a Raspberry Pi is one


def test_torque_the_way_people_write_it():
    for q in ("servo 25 kg cm", "25 kg/cm servo", "servo 25 kg·cm", "25kg servo", "waterproof servo 25 kg"):
        assert [(w, round(a, 2)) for w, _, a, _ in f.asked(q)[0]] == [("Nm", 2.45)], q
    assert f.asked("servo for an arm of 2 kg and 30 cm")[0][0][0] == "g" and f.asked("load cell 5 kg")[0][0][0] == "g"


def test_a_servo_is_a_servo_and_not_what_belongs_to_one():
    from bonkbuild.library import shops

    page = lambda name: GOBILDA.replace(re.search(r'<h1 class="productView-title">.*?</h1>', GOBILDA, re.S)[0], f'<h1 class="productView-title">{name}</h1>')  # noqa: E731
    kind = lambda name: shops._gobilda("https://www.gobilda.com/x/", page(name)).kind  # noqa: E731
    assert kind("2000 Series Dual Mode Servo (25-2, Torque)") == "servo"
    assert kind("3-Pos TJC8 Servo Lead (MH-FC, 100mm Length) - 2 Pack") == "cable"
    assert kind("1801 Series Servo Plate (For Large Size Servos)") == "bracket" == kind("Battery Mount for 12V NiMH Nested Battery")
    assert kind("Servo-Driven Gear Rack Kit (27kg Thrust, 60 mm/sec, Dual Gear Rack)") == "actuator"


def test_bench_tests_of_a_motor():
    from bonkbuild.library import shops

    head = "".join(f"<th>{h}</th>" for h in ("Type", "Propeller", "Throttle", "Voltage (V)", "Thrust (g)", "Torque (N*m)", "Current (A)", "RPM", "Power (W)"))
    rows = [
        "<td rowspan='2'>M KV170</td><td rowspan='2'>T-MOTOR P17*5.8&rdquo; CF</td><td>40%</td><td>48.1</td><td>900</td><td>0.2</td><td>2.0</td><td>3000</td><td>96</td>",
        "<td>100%</td><td>47.9</td><td>4,100</td><td>0.9</td><td>18.0</td><td>6100</td><td>862</td>",
        '<td>M KV340</td><td>P15*5</td><td>50%</td><td>24</td><td>800</td><td>0.2</td><td>3.5</td><td>4000</td><td>84</td>',
        "<td>M KV340</td><td>P15*5</td><td>60%</td><td>9000</td><td>5</td><td>0.2</td><td>3.5</td><td>4000</td><td>84</td>",
    ]
    page = f'testParameterBox"><table><tr>{head}</tr>{"".join(f"<tr>{r}</tr>" for r in rows)}</table>'
    tests = shops.bench(page)
    assert [(t["throttle"], t["grams"], t["prop"]) for t in tests] == [(40, 900, "T-MOTOR P17*5.8” CF"), (100, 4100, "T-MOTOR P17*5.8” CF"), (50, 800, "P15*5")]
    assert shops._tested(page, "170") == {"Measured at 48.1 V with 17x5.8 in": "900 g for 96 W at 3000 rpm, 4100 g for 862 W at 6100 rpm"}
    assert shops._tested(page, "340") == {"Measured at 24 V with 15x5 in": "800 g for 84 W at 4000 rpm"}


@pytest.mark.parametrize(("text", "is_"), [
    ("T5143S-3", ("T5143S", 5.1, 4.3, 3)), ("T-HOBBY T5143S-3<br>6S", ("T5143S", 5.1, 4.3, 3)), ("GF51466-3", ("GF51466", 5.1, 4.66, 3)),
    ("HQ 70403", ("HQ70403", 7.0, 4.0, 3)), ("GF7042", ("GF7042", 7.0, 4.2, 2)), ("GF1050-3", ("GF1050", 10.0, 5.0, 3)),
    ("T5146", None), ("D90 duct", None), ("HQ 40mm", None),
])  # fmt: skip
def test_the_codes_of_propellers(text: str, is_: tuple | None) -> None:
    from bonkbuild.library import shops

    assert shops.blades(text) == is_


def test_the_bench_of_small_motors_is_read_without_its_slips():
    from bonkbuild.library import shops

    group = 'item_category: "FPV Drone Parts", item_category2: "FPV Drone %s",\n   price: 17.50\n'
    head = "".join(f"<td>{h}</td>" for h in ("Type", "Propeller", "Throttle", "Thrust<br>(g)", "Voltage<br>(V)", "Current<br>(A)", "RPM", "Power<br>(W)"))
    bench = ((50, 547, 23.77, 5.85, 18761, 139.03), (60, 7413, 23.58, 9.93, 21863, 234.31), (80, 1141, 23.17, 19.98, 26916, 462.9), (100, 1508, 22.51, 33.17, 31106, 746.43))
    rows = "".join(f"<tr><td>V2207.5 V2 KV1750</td><td>T5143S-3</td><td>{t}%</td>" + "".join(f"<td>{v}</td>" for v in r) + "</tr>" for t, *r in bench)
    page = (f"""<h1 class="title">T-HOBBY V2207.5 V2 5"FPV Freestyle&Racing Motor 4-6S KV1750/KV1950</h1>{group % "Motors"}<div class="basicParameterBox">
        <table><tr><td>Test Item</td><td>1750</td><td>Configuration</td><td>12N14P</td></tr><tr><td>Internal Resistance</td><td>74m&#8486;</td>
        <td>Motor Dimensions</td><td>&Phi;27.6*31.45mm</td></tr><tr><td>Weight(Incl.Cable)</td><td>34.6g</td></tr></table></div>
        <div class="testParameterBox"><table><tr>{head}</tr>{rows}</table></div>""")  # fmt: skip
    (m,) = shops._thobby("https://www.ligpower.com/product/v2207-5-v2-fpv-motor.html", page)
    assert (m.kind, m.usd, m.grams, m.size_mm) == ("bldc", 17.5, 34.6, [27.6, 27.6, 31.45]) and m.specs["Stator"] == "22 × 7.5 mm"
    # 7413 g at 21863 rpm is a comma too few: ten times what it pulls just below and above that speed
    assert m.specs["Measured at 23.8 V with T5143S, 5.1x4.3x3 in"] == "547 g for 139 W at 18761 rpm, 1141 g for 463 W at 26916 rpm, 1508 g for 746 W at 31106 rpm"
    prop = f'<h1 class="title">T-HOBBY T5143S 2Pairs/bag</h1>{group % "Propellers"}'
    (p,) = shops._thobby("https://www.ligpower.com/product/t5143s.html", prop)
    assert p.specs == {"Diameter": "5.1 in", "Pitch": "4.3 in", "Blades": "3", "In a bag": "4"} and p.usd == 4.38


def test_what_goes_under_water_comes_with_its_depth():
    from bonkbuild.library import sea

    def page(name, offers="", kinds="", table=""):
        ld = json.dumps({"@graph": [{"@type": "Product", "name": name, "sku": "BR-1", "offers": [{"priceSpecification": [{"price": offers, "priceCurrency": "USD"}]}]}]})
        kinds = f'<form data-product_variations="{html.escape(json.dumps(kinds))}">' if kinds else ""
        return f'<script type="application/ld+json">{ld}</script>{kinds}<table>{table}</table>'

    def rows(*lines):
        return "".join("<tr>" + "".join(f"<td>{c}</td>" for c in line) + "</tr>" for line in lines)

    table = rows(("Parameter", "Value", "Value"), ("Maximum Tested Depth (seawater)", "300 m", "984 ft"), ("Length", "113 mm", "4.45 in"), ("Diameter", "100 mm", "3.9 in"),
                 ("Weight in Air",), ("Standard", "427 g", ".9 lb"), ("Spare", "414 g", ".9 lb"), ("Weight in Water",), ("Standard", "239 g", ".5 lb"))  # fmt: skip
    (t,) = sea._blue("https://bluerobotics.com/store/thrusters/t100-t200-thrusters/t200-thruster-r2-rp/", page("T200 Thruster", "240.00", table=table))
    assert (t.id, t.kind, t.usd, t.grams, t.size_mm) == ("blue-br-1", "thruster", 240.0, 427.0, [100.0, 100.0, 113.0])
    assert t.specs["Weight in water"] == "239 g" and t.specs["Depth rating"] == "300 m"

    sold = [{"sku": f"BR-10-{n}", "display_price": usd, "attributes": {"attribute_length": f"{n} mm"}} for n, usd in ((150, 57), (300, 68))]
    head = "<tr>" + "".join(f"<th>{h}</th>" for h in ("Series Diameter", "Tube Material/Finish", "Tube ID (A)", "Tube OD (B)", "Overall Length&#185; (C)", "Weight",
                                                      "Depth Rating &#178;", "Part Number")) + "</tr>"  # fmt: skip
    both = '<td rowspan="2">{}</td>'
    table = (head + "<tr>" + both.format("75 mm (3&quot;)") + both.format("Cast Acrylic") + both.format("76.2 mm") + both.format("88.9 mm")
             + "<td>150 mm</td><td>264 g</td><td>275 m</td><td>BR-10-150</td></tr><tr><td>300 mm</td><td>560 g</td><td>135 m</td><td>BR-10-300</td></tr>")  # fmt: skip
    short, long = sea._blue("https://bluerobotics.com/store/watertight-enclosures/locking-series/wte-locking-tube-r1-vp/", page("Tubes", kinds=sold, table=table))
    assert short.name == 'Blue Robotics Watertight tube, 75 mm (3"), cast acrylic, 150 mm long' and (short.kind, short.usd) == ("hull", 57.0)
    assert (long.size_mm, long.round, long.grams, long.specs["Depth rating"]) == ([88.9, 88.9, 300.0], True, 560.0, "135 m")

    sold = [{"sku": f"BR-2-{n}", "display_price": 90, "attributes": {"attribute_range": f"Bar{n} - 0–{n} bar"}} for n in ("02", "30")]
    table = rows(("Model", "Bar02", "Bar30"), ("Performance", "Performance", "Performance"), ("Operating Depth &#178;", "0–10 m", "0–295.6 m"))
    low, deep = sea._blue("https://bluerobotics.com/store/sensors-cameras/sensors/bar/", page("Bar Depth Sensors", kinds=sold, table=table))
    assert (low.specs, deep.specs, deep.kind) == ({"Operating Depth": "0–10 m"}, {"Operating Depth": "0–295.6 m"}, "sensor")

    sold = [{"sku": f"BR-3-{i}", "display_price": 22, "attributes": {"attribute_size": s}} for i, s in enumerate(("1.9 in x 3.4 in x 4.9 in", "24 in x 8 in x 2.5 in", "2 in x 2 in x 2 in"))]
    table = rows(("Parameter", "Value"), ("Density", "288 kg/m3"), ("Sizes available", "(1) 124 x 86 x 48 mm (2) 610 x 203 x 64 mm"), ("Weight (in air)", "(1) 148 g (2) 2268 g"))
    small, big, new = sea._blue("https://bluerobotics.com/store/watertight-enclosures/buoyancy/float-r3318-r1/", page("Foam", kinds=sold, table=table))
    assert (small.grams, big.grams, new.grams) == (148.0, 2268.0, None) and big.size_mm == [610.0, 203.0, 64.0] and new.specs == {"Density": "288 kg/m3"}


def test_robots_txt_counts_except_for_what_a_site_offers_to_programs(monkeypatch):
    from bonkbuild.library.web import Refused, Web

    asked = []
    web = Web(wait=0, offered={"https://x.org/api/": 0.01})
    monkeypatch.setattr(web, "_open", lambda url, to=None: asked.append(url) or b"User-agent: *\nDisallow: /")
    assert web.get("https://x.org/api/query?q=1") and asked == ["https://x.org/api/query?q=1"] and web.slow == {"x.org": 0.01}
    with pytest.raises(Refused, match="asks us to leave"):
        web.get("https://x.org/other")


def test_a_size_with_the_unit_at_the_end_is_the_whole_size():
    assert [(w, a) for w, _, a, _ in f.asked("neodymium magnet 10 x 3 mm")[0]] == [("mm", 10), ("mm", 3)]
    assert [(w, a) for w, _, a, _ in f.asked("bar 40 x 20 x 4 mm")[0]] == [("mm", 40), ("mm", 20), ("mm", 4)]
    assert [(w, a) for w, _, a, _ in f.asked("screw M3 x 10 mm")[0]] == [("mm", 10)]
    assert f.rated("neodymium magnet 10 x 3 mm")[0][0].size_mm == [10, 10, 3]


def test_the_codes_of_rails_are_read_with_and_without_a_space():
    for q in ("MGN12 linear rail", "MGN 12 linear rail"):
        assert re.search(r"MGN[ -]?12", f.rated(q)[0][0].name), q


@pytest.mark.parametrize(("goal", "kind"), [("a bolt M8x30", "screw"), ("a ball bearing", "bearing"), ("a 12V water pump", "pump"), ("a heat sink", "heatsink"), ("a compression spring", "spring"), ("M8 threaded rod 1 m", "profile")])
def test_a_goal_that_is_a_part_can_be_bought(goal, kind):
    from bonkbuild.library.buy import ready_made

    got = ready_made(goal)
    assert got and all(i["kind"] == kind and i["fits"] for i in got)


@pytest.mark.parametrize("goal", ["a chess board", "a wheelbarrow", "a wheelchair ramp", "a stirling engine", "a bookshelf", "a water pump that turns on when the soil is dry", "a plant waterer"])
def test_and_other_goals_cant(goal):
    from bonkbuild.library.buy import ready_made

    assert ready_made(goal) == []


def test_a_speaker_is_no_amplifier():
    assert "speaker" in f.rated("speaker 8 ohm 3W")[0][0].name.lower()
    from bonkbuild.library.buy import ready_made

    assert all("speaker" in i["name"].lower() for i in ready_made("a bluetooth speaker"))


@pytest.mark.parametrize(
    ("text", "is_"),
    [("15±1.5g", [("g", 15)]), ("5.0 ± 0.1V", [("V", 5)]), ("110±11RPM", [("rpm", 110)]), ("18.0±0.1 mm × 31.4±0.1 mm", [("mm", 18), ("mm", 31.4)]),
     ("214mm +/-3mm", [("mm", 214)]), ("4.2V±0.05V", [("V", 4.2)]), ("39±0.2g", [("g", 39)]), ("measures ±2g", [("g", 2)]), ("16.8g/pc", [("g", 16.8)]),
     ("250 g/m", [])],
)  # fmt: skip
def test_how_far_it_may_be_off_is_not_the_number(text: str, is_: list) -> None:
    assert [(x, round(a, 6)) for x, a, _ in amounts(text)] == is_
