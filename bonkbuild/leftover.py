"""Which words of a goal nothing here used. Dropping a wish in silence is worse than not having it, so the page and the report show them."""

from __future__ import annotations

import re
from collections.abc import Iterable

MOST = 8
# Words that say nothing about what a machine must do, or only where, for whom and how nicely. Everything not listed here is shown when it goes unused.
SMALL = set("""
a about above across actually affordable after afternoon again all also always am an and another any anybody anyone anything apartment are around
arrive arrived arrives as ask at attic automatic automatically away back backyard balcony based basement bathroom be because become becomes bed
bedroom beds beehive been beer bees before being below belt best better between bicycle big bigger biggest bike bird birds both box budget build
building built but buy by can cannot case cat cats cellar cheap cheapest cheaply chickens child children class classroom closet come comes compact
controller cost costs could create cupboard dad daily day days design desk device digital do does dog dogs doing don't done door down during each
easily easy eight either else enough even evening ever every everybody everyone everything exactly family farm feel feels few field fine first fish
five flat for forest four friend friendly from front full fully gadget garage garden get gets getting give gives go goes going good got grandma
grandpa great had half hallway hamster handy happen happens has have having he help helps her here him his hive home homemade hope horse hour hourly
hours house how husband i i'd i'll i'm i've idea if in indoor indoors inexpensive inside instead into is isn't it it's its itself just keep keeps kid
kids kind kitchen know knows lab large last later least less let lets like little living ll long look looking lot love low machine mail make makes making
many max maximum may me medium min mine mini minimum mins minute minutes mom month months more morning most mount much mum must my myself name near
nearby need needs neighbor neighbour never new next nice night nine no nobody none noon not nothing now of off office often ok okay old on once one
ones only onto opener or other our out outdoor outdoors outside over own park part parts people per perfect person pet pets place platform please plus
pm possible pretty price project put puts quite rather reach reached reaches ready really right robot robots roof room rooms run running runs safe
safely same school second seconds see self sense sensor sensors set seven several she shed shelf should side simple simply since single sink six size
small smart so some somebody someone something sometimes somewhere soon start starts station still street student students stuff style such sure
system table take takes teacher tell tells ten terrace than that that's the their them then there there's these they thing things think this those
three through time times tiny to today together told tonight too total toward try twelve twice two type under unit units university until up us use
used useful user using usually very wall want wants was way we week weekly weeks well were what when whenever where whether which while who whole why
wife will window wine wish with within without work working works workshop would yard year years yes yet you your
""".split())  # fmt: skip
ACTS = set("open opens opening close closes move moves moving turn turns turning switch switches press pull pulls".split())  # only met when something moves
NUMBER = r"\d+(?:[.,]\d+)?"
WITH_UNIT = rf"{NUMBER} ?(?:inch(?:es)?|in\b|\"|cells?\b|s\b|kv\b|mp\b|fps\b|x\b|km\b(?!/))"
CLEAR = (  # numbers with a unit the readers know, and money
    rf"(?:\$|usd ?|€) ?{NUMBER}k?|{NUMBER}k? ?(?:usd|dollars|bucks|€|eur\w*)",
    rf"{NUMBER} ?(?:°|deg\w*|kg[ ·*-]?cm|mm|cm|m|g|kg|grams?|ma?h|ml|l|v|volts?|a|amps?|w|watts?|ppm|lux|lx|rpm|%|percent|c|f|sec\w*|min\w*|"
        rf"h|hours?|m/s|mps|km/h|kph)\b",
    r"\b(?:celsius|fahrenheit|degrees|percent|level|value|limit|budget)\b",
)


def _stem(w: str) -> str:
    return re.sub(r"(?:'s|ing|ed|es|s)$", "", w) if len(w) > 4 else w


def leftover(text: str, used: Iterable[str], acts: bool) -> list[str]:
    """`used` are the expressions that were read. `acts` tells whether anything on the machine moves or switches."""
    seen = bytearray(len(text))
    for rx in (*used, *CLEAR):
        for m in re.finditer(rx, text):
            seen[m.start() : m.end()] = b"\1" * (m.end() - m.start())
    out: list[str] = []
    for m in re.finditer(rf"{WITH_UNIT}|[a-zß-ÿ][a-zß-ÿ'’-]*[a-zß-ÿ]", text):
        w = m[0].replace("’", "'").strip()
        if any(seen[m.start() : m.end()]) or w in SMALL or _stem(w) in SMALL or (w in ACTS and acts) or w in out:
            continue
        if re.fullmatch(r"[a-z]+(?:-[a-z]+)+", w) and all(x in SMALL or len(x) < 3 for x in w.split("-")):
            continue
        out.append(w)
    return out[:MOST]
