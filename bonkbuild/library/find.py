"""Search: words for what it is, numbers for what it must do. `servo 20 kg·cm under $30` or `M3x12 countersunk`."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict
from functools import cache
from math import log
from pathlib import Path
from typing import Any

from .item import _ASKED, KINDS, SMALL, Item, _f, amounts, decimal

MOST = r"(?:under|below|less than|at most|up to|max(?:imum)?|no more than|lighter than|smaller than|cheaper than|within|<=?|≤)"
LEAST = r"(?:over|above|more than|at least|min(?:imum)?|from|stronger than|>=?|≥)"
NAMES = {"Nm": r"torque", "A": r"current|\bamps?\b", "V": r"volt|supply|vin\b|vcc", "rpm": r"speed", "W": r"power", "Ah": r"capacity", "g": r"weight|mass"}
HEAD = re.compile(r"\b(?:for|to|with|that|which|compatible)\b|,")  # before it: what it is. After it: what it is for
MORE = {"Nm", "A", "Ah", "Wh", "W", "N", "cpr", "bit"}  # a bare number of these means at least
# The word for the kind itself. The others say more: a load cell isn't just any sensor, a lead screw not just any screw
TWO = ("sound", "hub", "pump", "pneumatic")
ALIKE = {
    "sensor": r"sensors?",
    "board": r"boards?",
    "screw": r"screws?|bolts?",
    "profile": r"profiles?",
    "stepper": r"stepper(?: motors?)?",
    "linear": r"linear|motion",
    "cable": r"cables?|wires?",
    **dict.fromkeys(TWO, r"(?!)"),  # two things in one kind: an amplifier is no speaker
}
NOT_PLAIN = r"slot|\bt[ -]?nut|square|wing|\bcap\b|spring|flange|thin|plate|lock"
METALS = {"steel", "aluminium", "aluminum", "carbon", "brass", "copper", "titanium", "plastic", "pvc", "acrylic", "stainless"}
NOISE = {
    "a",
    "an",
    "the",
    "for",
    "with",
    "and",
    "or",
    "of",
    "in",
    "on",
    "to",
    "that",
    "my",
    "i",
    "want",
    "need",
    "at",
    "is",
    "as",
    "by",
    "it",
    "which",
    "can",
    "from",
    "than",
    "x",
    "under",
    "over",
    "below",
    "above",
    "least",
    "most",
    "up",
    "less",
    "more",
    "max",
    "min",
    "about",
    "around",
    "cheap",
    "small",
    "mm",
    "v",
    "g",
    "kg",
    "cm",
}


def folder() -> Path:
    here = Path(__file__).resolve().parents[1]
    repo = here.parent / "library"
    return repo if repo.is_dir() else here / "_data" / "library"


def mine() -> Path:
    """Newer lists from `bonkbuild library update`, and parts the user added."""
    return Path(os.environ.get("BONKBUILD_HOME") or Path.home() / ".bonkbuild") / "library"


def read(path: Path) -> tuple[dict[str, Any], list[Item]]:
    """A list: its first line says where it comes from, every other line is one part."""
    with path.open(encoding="utf-8") as f:
        head = json.loads(f.readline())
        return head, [Item(**{"source": head["id"], "checked": head["checked"]} | json.loads(line)) for line in f if line.strip()]


@cache
def shelf() -> dict[str, Item]:
    """Every part, by its id. Of two lists with the same name the newer one counts."""
    lists: dict[str, tuple[dict[str, Any], list[Item]]] = {}
    for d in (folder(), mine()):
        for p in sorted(d.glob("*.jsonl")) if d.is_dir() else []:
            try:
                head, items = read(p)
            except (ValueError, KeyError, TypeError, OSError):
                if d == mine():
                    continue  # a broken download must not stop anything
                raise
            if head["id"] not in lists or head["checked"] >= lists[head["id"]][0]["checked"]:
                lists[head["id"]] = (head, items)
    from .known import known

    return {i.id: i for i in known()} | {i.id: i for _, items in lists.values() for i in items}


def forget() -> None:
    """After a list has changed."""
    shelf.cache_clear()
    _index.cache_clear()


def sources() -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for d in (folder(), mine()):
        for p in sorted(d.glob("*.jsonl")) if d.is_dir() else []:
            with p.open(encoding="utf-8") as f:
                try:
                    head = json.loads(f.readline())
                except ValueError:
                    continue
            if head["checked"] >= seen.get(head["id"], {"checked": ""})["checked"]:
                seen[head["id"]] = head
    return list(seen.values())


def shown(i: Item, fit: float = 1.0, says: float = 1.0) -> dict[str, Any]:
    return asdict(i) | {"kind_name": KINDS[i.kind][0], "fits": fits(fit, says)}


def fits(fit: float, says: float) -> bool:
    return fit >= 0.3 and says >= 0.5


def page(q: str, kind: str = "", limit: int = 40) -> dict[str, Any]:
    """What the page and the command line show for a search."""
    kind = kind if kind in KINDS else ""
    got = [shown(i, fit, says) for i, fit, says in rated(q, kind or None, limit) if says >= 0.3] if q.strip() or kind else []
    count = Counter(i.kind for i in shelf().values())
    return {
        "items": sorted(got, key=lambda i: not i["fits"]),
        "kinds": sorted(({"id": k, "name": KINDS[k][0], "n": n} for k, n in count.items()), key=lambda k: k["name"]),
        "sources": sources(),
        "total": len(shelf()),
    }


def get(id: str) -> Item | None:
    return shelf().get(id)


def tokens(text: str) -> list[str]:
    text = re.sub(r"\bimu\b", "imu accelerometer", text, flags=re.I)  # the shops only say the second
    text = re.sub(r"\b(mgn|hg[whr])[ -]?(\d+)([a-z]*)", r"\1\2 \1\2\3", text, flags=re.I)  # linear rails: 12 is their size
    text = re.sub(r"\bthread rods?\b", "threaded rod", text, flags=re.I)
    text = re.sub(r"\bcouplings?\b", "coupler", text, flags=re.I)
    text = re.sub(r"\bthreaded spindle", "threaded spindle lead screw", text, flags=re.I)
    text = re.sub(r"\banti-(?=[a-z])", "anti", text, flags=re.I)  # an anti-slip plate is no slip ring
    text = re.sub(r"\bnema[ -]?(\d+)", r"nema\1 ", text, flags=re.I)  # 17 and 23 are sizes, not a number of something
    text = re.sub(r"\bm ?(\d+(?:\.\d+)?) ?[x×*] ?(\d+)\b", r" m\1x\2 m\1 ", text.lower().replace("–", "-"))
    return [_stem(t) for t in re.findall(r"[a-zäöü]+[\w.]*\w|\d+(?:\.\d+)?[a-z]*(?:x\d+)?|[a-z]", text)]


def _stem(t: str) -> str:
    return t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t


@cache
def _index() -> tuple[dict[str, list[tuple[str, float]]], dict[str, float]]:
    """word -> [(part, weight)], and how rare each word is."""
    where: dict[str, dict[str, float]] = {}
    for i in shelf().values():
        what, use = (re.split(r" (?:for|compatible with) ", i.name, maxsplit=1) + [""])[:2]
        texts = (
            (what, 3.0),
            (use, 1.0),  # a case for a camera isn't a camera
            (KINDS[i.kind][0], 0.2 if " or " in KINDS[i.kind][0] else 1.5),  # a rail, shaft or lead screw is only one of them
            (i.maker, 1.5),
            (" ".join(i.specs.values()), 0.6),
            (" ".join(i.specs), 0.3),
            (i.id.replace("-", " "), 1.0),
        )
        for text, w in texts:
            for t in set(tokens(text)):
                row = where.setdefault(t, {})
                row[i.id] = max(w, row.get(i.id, 0))
    n = len(shelf()) or 1
    return {t: list(r.items()) for t, r in where.items()}, {t: log(1 + n / len(r)) for t, r in where.items()}


def asked(q: str) -> tuple[list[tuple[str, str, float, float]], str]:
    """[(what, how, from, to)] and the words that are left. `how` is most, least, near or in."""
    # People leave the cm out of a servo's torque, or put a space in it.
    q = re.sub(r"(?<=\d) ?kgf?[ ./*-]cm\b", " kg·cm", q, flags=re.I)
    q = re.sub(r"(?<=\d) ?kg(?= servo\b)|(?<=\d) ?kg(?=[\s,]*$)" if re.search(r"\bservo", q, re.I) else r"(?!)", " kg·cm", q, flags=re.I)
    q = decimal(q)
    q = re.sub(r"(?<![\w.])[\d.]+(?: ?[x×*] ?[\d.]+)+ ?mm\b", lambda m: re.sub(r" ?[x×*] ?", " mm x ", m[0]), q)  # 10 x 3 mm
    out, rest = [], q
    for m in _ASKED.finditer(q.lower()):
        unit = "$" if m[1] else m[4]
        if not unit or m[0].strip().startswith("m") or unit == "a" and not re.match(r"\S*\d ?a\b", m[0]):
            continue
        what, k = ("usd", 1.0) if unit == "$" else SMALL[unit]
        a, b = _f(m[2]) * k, _f(m[3] or m[2]) * k
        before = q.lower()[: m.start()]
        how = (
            "most"
            if re.search(rf"{MOST}\s*$", before) or what == "usd"
            else "least"
            if re.search(rf"{LEAST}\s*$", before)
            else "in"
            if what == "V"
            else "least"
            if what in MORE
            else "near"
        )
        if m[3] and how != "most":
            how = "in" if what == "V" else "between"
        out.append((what, how, min(a, b), max(a, b)))
        rest = rest.replace(q[m.start() : m.end()], " ", 1)
    return out, rest


def kinds(q: str) -> list[str]:
    """What a request asks for, the thing before what it is for."""
    head = HEAD.split(q.lower())[0]
    for text in (*re.split(r"(?<=\w) \d+(?:[.,]\d+)? ?[a-z]*\b", head), q.lower()):
        hits = [(m.end(), len(m[0]), k) for k, (_, rx) in KINDS.items() for m in re.finditer(rx, text)]
        if hits:
            end = max(hits)[0]  # in "lipo charger" the last word says what it is
            return [k for _, _, k in sorted((h for h in hits if h[0] == end), reverse=True)][:2]
    return []


def _meets(i: Item, what: str, how: str, a: float, b: float, alone: bool = False) -> float | None:
    """1 when it does, less the further off it is, None when the part doesn't say."""
    if what == "usd":
        return None if i.usd is None else 1.0 if i.usd <= b else 0.0
    if what == "g" and i.grams is not None:
        return _score(how, a, b, [(i.grams, i.grams)])
    said = [(k, x, lo, hi) for k, v in i.specs.items() for x, lo, hi in amounts(v) if x == what] + [
        ("", x, lo, hi) for x, lo, hi in amounts(i.name) if x == what
    ]
    if what == "mm" and i.size_mm:
        said += [("size", what, v, v) for v in i.size_mm]
    if named := [s for s in said if re.search(NAMES.get(what, ""), s[0], re.I)]:
        said = named
    if alone and what == "mm" and i.kind == "bearing" and (bore := [s for s in said if re.search(r"bore|internal|inner", s[0], re.I)]):
        said = bore  # a bearing of 8 mm fits a shaft of 8 mm
    return _score(how, a, b, [(lo, hi) for *_, lo, hi in said]) if said else None


def _score(how: str, a: float, b: float, got: list[tuple[float, float]]) -> float:
    if how == "most":
        return 1.0 if min(lo for lo, _ in got) <= b * 1.001 else 0.0
    if how == "least":
        far = [hi / a for _, hi in got if hi >= a * 0.999] if a else [1.0]
        return max(1 / (1 + 0.12 * log(max(1.0, x))) for x in far) if far else 0.0  # enough, and not ten times too much
    if how == "in":
        return 1.0 if any(lo * 0.999 <= a and b <= hi * 1.001 for lo, hi in got) else 0.5 if any(lo * 0.9 <= a and b <= hi * 1.1 for lo, hi in got) else 0.0
    if how == "between":
        return 1.0 if any(hi >= a * 0.999 and lo <= b * 1.001 for lo, hi in got) else 0.0
    return max(max(0.0, 1 - 4 * abs(log(max(v, 1e-12) / max(a, 1e-12)))) for r in got for v in r)


def find(q: str, kind: str | None = None, limit: int = 20, only: Iterable[str] | None = None) -> list[Item]:
    """The parts that fit a request best. Numbers that a part misses push it far down, numbers it doesn't mention a little."""
    return [i for i, *_ in rated(q, kind, limit, only)]


def rated(q: str, kind: str | None = None, limit: int = 20, only: Iterable[str] | None = None) -> list[tuple[Item, float, float]]:
    """The same, how well each meets the numbers, and how much of what was asked for it is by its words. 1 is all."""
    want, rest = asked(q)
    words = [t for t in dict.fromkeys(tokens(rest)) if t not in NOISE]
    where, rare = _index()
    kind_of = [kind] if kind else kinds(q)
    if kind_of[:1] == ["motor"] and any(w[0] == "kv" for w in want):
        kind_of = ["bldc"]  # only brushless motors have it
    parts, score = shelf(), Counter()  # type: ignore[var-annotated]
    for t in words:
        for id, w in where.get(t, ()):
            score[id] += w * rare[t]
    if kind_of := [k for k in kind_of if any(i.kind == k for i in parts.values())]:
        for i in parts.values():
            if i.kind in kind_of:
                score[i.id] += 14 if i.kind == kind_of[0] else 7
        score = Counter({id: s for id, s in score.items() if parts[id].kind in kind_of})
    if only is not None:
        score = Counter({id: s for id, s in score.items() if parts[id].source in set(only)})
    if not score and (want or kind) and not words:
        score = Counter({i.id: 1.0 for i in parts.values() if not kind or i.kind == kind})
    best = score.most_common(1)[0][1] if score else 0
    out, lengths = [], sum(w[0] == "mm" for w in want)
    for id, s in score.items():
        if s < best * 0.3:
            continue
        i, fit = parts[id], 1.0
        for w in want:
            m = _meets(i, *w, alone=lengths == 1)
            fit *= 0.35 if m is None else 0.02 + 0.98 * m
        if i.kind == "nut" and re.search(NOT_PLAIN, i.name, re.I) and not re.search(NOT_PLAIN + "|nyloc", q, re.I):
            s *= 0.7  # a nut is a hexagon one when nobody says more
        if i.kind == "profile" and any(id not in dict(where.get(t, ())) for t in words if t in METALS):
            s *= 0.4  # a steel tube that is a little thicker comes before a carbon tube of the right size
        size = [a for what, how, a, b in want if what == "mm" and how == "near" and a == b]
        if len(size) > 1 and i.size_mm:
            own = min(_score("near", a, a, [(v, v) for v in i.size_mm]) for a in size)  # its own size, and not a number somewhere
            turned = len(size) == 2 and (len(set(i.size_mm)) != 2 or not _score("near", size[0], size[0], [(i.size_mm[0], i.size_mm[0])]))
            s *= 1 + own * (0.8 if turned else 1)  # 10 x 3 is a disc before it is a rod or a block
        known = 1 + 0.04 * (i.usd is not None) + 0.04 * (i.size_mm is not None) + 0.03 * (i.grams is not None)
        if i.kind == "board" and i.usd is None and i.size_mm is None:
            known = 0.7  # a design needs both, so a board that has them goes first
        out.append((s * fit * known, i.usd if i.usd is not None else 1e9, i.id, fit))
    out.sort(key=lambda x: (-round(x[0], 3), x[1], x[2]))
    top = out[0][0] if out else 0
    head = asked(HEAD.split(q.lower())[0])[1]
    for k in kind_of:
        head = re.sub(ALIKE.get(k, KINDS[k][1]), " ", head)  # the kind already says that
    asks = {t: rare.get(t, log(1 + len(parts))) for t in tokens(head) if t not in NOISE and len(t) > 1}
    base = 0.0 if not kind_of else 2.0 if kind_of[0] in ALIKE else 4.5

    def says(id: str) -> float:
        all_ = base + sum(asks.values())
        got = (base + sum(r * min(1.0, dict(where.get(t, ())).get(id, 0) / 1.5) for t, r in asks.items())) / all_ if all_ else 1.0
        if parts[id].kind in ("profile", "other") and any(id not in dict(where.get(t, ())) for t in asks if t in METALS):
            got /= 2  # a steel tube is no carbon tube
        return got if kind_of or parts[id].kind == "other" else got**1.7  # a word or two of a part that is something else is a coincidence

    return [(parts[id], fit, says(id)) for s, _, id, fit in out[:limit] if s > top * 0.02]
