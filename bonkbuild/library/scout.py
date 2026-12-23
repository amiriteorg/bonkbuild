"""Looks for a part that isn't in the list: a language model searches the web, and code opens the page it names and checks every number there.

A fact only counts when its quote is on the page and its number is in the quote. What is found goes into the user's own list, so it is there next time.
"""

from __future__ import annotations

import datetime
import html
import io
import ipaddress
import json
import logging
import re
import socket
import urllib.error
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from .find import forget, mine
from .item import KINDS, Item, amounts
from .web import Refused, Web

MINE = "yours"


class Fact(BaseModel):
    field: str = Field(max_length=60, description="size, weight, price, or the name of any other number, such as `Stall torque`")
    value: str = Field(max_length=100, description="with its unit, as the page writes it")
    quote: str = Field(max_length=300, description="the exact text of the page that says so")


class Found(BaseModel):
    n: int = Field(1, description="the number of the request it is for")
    name: str = Field(max_length=120)
    maker: str = Field("", max_length=80)
    kind: str = Field(description="one of the ids you were given")
    url: str = Field(max_length=300, description="the page or the PDF all quotes are from")
    datasheet: str = Field("", max_length=300)
    facts: list[Fact] = Field(max_length=24)


class Finds(BaseModel):
    parts: list[Found] = Field(max_length=8)


def public(url: str) -> bool:
    """Only pages on the open internet, never something in the user's own network."""
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname or p.port not in (None, 443) or p.username:
        return False
    try:
        return all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(p.hostname, 443))
    except (OSError, ValueError):
        return False


def text_of(url: str, web: Web) -> str:
    data = web.get(url)
    if data[:5] == b"%PDF-":
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise Refused("reading data sheets needs: pip install 'bonkbuild[agents]'") from e
        logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # it reports every oddity of a file it can read all the same
        try:
            return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages[:60])
        except Exception as e:  # damaged files break it in many ways, and none of them is ours
            raise Refused("the PDF can't be read") from e
    raw = re.sub(r"<(script|style)\b.*?</\1>", " ", data.decode("utf-8", "replace"), flags=re.S | re.I)
    # Shops often keep the price in data for search engines, so that counts as part of the page too.
    said = " ".join(re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", data.decode("utf-8", "replace"), re.S | re.I))
    return html.unescape(re.sub(r"<[^>]+>", " ", raw)) + "\n" + said


def _flat(s: str) -> str:
    s = s.lower().replace("×", "x").replace("–", "-").replace("—", "-").replace("″", '"').replace("·", "").replace(",", "")
    return re.sub(r"\s+", "", s)


def true(f: Fact, page: str) -> bool:
    """The quote is on the page, and every number of the value is in the quote."""
    numbers = re.findall(r"\d+(?:\.\d+)?", f.value.replace(",", ""))
    has = set(re.findall(r"\d+(?:\.\d+)?", f.quote.replace(",", "")))
    return len(_flat(f.quote)) >= 4 and _flat(f.quote) in page and all(n in has for n in numbers)


def item(x: Found, page: str) -> Item | None:
    """What of it is true. Nothing, when the page doesn't even name the part."""
    words = [w for w in re.findall(r"[a-z0-9][\w.-]+", x.name.lower()) if any(c.isdigit() for c in w)] or re.findall(r"[a-z]{4,}", x.name.lower())
    flat = _flat(page)
    if not any(_flat(w) in flat for w in words):
        return None
    out = Item(id=f"{MINE}-" + re.sub(r"[^a-z0-9]+", "-", x.name.lower()).strip("-")[:60], name=x.name, kind=x.kind if x.kind in KINDS else "other")
    out.maker, out.url, out.source, out.checked = x.maker, x.url, MINE, datetime.date.today().isoformat()
    out.datasheet = x.datasheet if x.datasheet.startswith("https://") else ""
    for f in x.facts:
        if not true(f, flat):
            continue
        what, got = f.field.lower(), list(amounts(f.value))
        if re.fullmatch(r"(?:unit |net )?weight|mass", what) and got and got[0][0] == "g":
            out.grams = round(got[0][1], 2)
        elif what == "price" and (m := re.search(r"(?:\$|usd) ?(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?) ?usd", f.value.lower().replace(",", ""))):
            out.usd = float(m[1] or m[2])
        elif re.search(r"\bsize$|dimensions?$", what) and out.size_mm is None and (size := _three(f.value)):
            out.size_mm, out.round = size
        else:
            out.specs[f.field] = f.value
    return out if out.specs or out.size_mm else None


def _three(v: str) -> tuple[list[float], bool] | None:
    """Long, wide, high in mm. For something round: diameter, diameter, length, and True."""
    k = 1.0 if "mm" in v else 10.0 if "cm" in v else 25.4 if re.search(r"\bin|″|\"", v) else 0
    n = [round(float(x) * k, 2) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    across = re.match(r"\s*(?:[ΦφØø⌀∅]|dia)", v) is not None
    if across and len(n) == 2:
        n = [n[0], *n]
    return (n, across) if k and len(n) == 3 and max(n) < 3000 else None


def scout(wanted: list[str], model: Any = None, web: Web | None = None) -> list[Item]:
    """Real parts for what the list doesn't have. Empty when this model can't search the web."""
    from ..agents import _agent
    from ..models import online

    if not (searching := online(model)):
        return []
    ids = ", ".join(f"`{k}` ({n.lower()})" for k, (n, _) in KINDS.items())
    agent, web = _agent("scout", Finds, searching, f"\n\nKinds: {ids}\n"), web or Web(wait=1.0, ok=public)
    todo, out = dict(enumerate(wanted[:6], 1)), []
    why = dict.fromkeys(todo, "")
    for _ in range(2):  # the second time it knows which pages didn't work
        ask = "Find one part you can buy for each of these:\n" + "\n".join(f"{n}. {w}{why[n]}" for n, w in todo.items())
        for x in agent.run_sync(ask).output.parts:
            if x.n not in todo:
                continue
            got = _checked(x, web)
            if isinstance(got, Item):
                out.append(got)
                del todo[x.n]
            else:
                why[x.n] = f" (Not {x.url}: {got}. Use another site.)"
        if not todo:
            break
    if out:
        remember(out)
    return out


def _checked(x: Found, web: Web) -> Item | str:
    """The part with what is true of it, or what is wrong with the page."""
    if not public(x.url):
        return "it isn't a public https page"
    try:
        return item(x, text_of(x.url, web)) or "the quotes aren't on it"
    except (Refused, urllib.error.URLError, ValueError, OSError):
        return "a program can't open it"


def remember(items: list[Item]) -> None:
    path = mine() / f"{MINE}.jsonl"
    old = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines()[1:]:
            old[json.loads(line)["id"]] = line
    for i in items:
        old[i.id] = i.line()
    head = {"id": MINE, "name": "Parts found for you", "url": "", "checked": datetime.date.today().isoformat(), "parts": len(old)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([json.dumps(head), *old.values()]) + "\n", encoding="utf-8")
    forget()
