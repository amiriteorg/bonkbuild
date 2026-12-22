"""Keeps the parts database honest.

    bonkbuild parts verify                      re-read every page we quote and check the quote is still there
    bonkbuild parts add page.txt --url URL      let a language model draft a part from a saved page or datasheet
"""

from __future__ import annotations

import datetime as dt
import html
import re
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from .db import PartsDB
from .schemas import Part

AGENT = "bonkbuild/0.1 (parts database checker)"


def plain(text: str) -> str:
    """The words and numbers of a page, one space apart, so markup and spacing can't hide a match. Numbers stay
    whole: "4.95" is not found inside "14.95"."""
    if re.search(r"(?i)<html|<body|<div", text):
        text = re.sub(r"(?is)<style\b.*?</style>", " ", text)
        text = re.sub(r"<[^>]+>", " ", text)
    t = unicodedata.normalize("NFKC", html.unescape(text)).lower().replace("×", "x").replace("*", "x").replace("−", "-")
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    words = re.findall(r"[0-9]+(?:[.][0-9]+)?|[^\W\d_]+|[$%°+-]", t)
    return f" {' '.join(words)} "


def quoted(quote: str, page: str) -> bool:
    """Every piece of the quote ("a ... b" has two) must be on the page."""
    pieces = [plain(q) for q in quote.split("...")]
    return any(q.strip() for q in pieces) and all(q in page for q in pieces if q.strip())


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - https links from our own files
        return r.read(8_000_000).decode("utf-8", "replace")


def verify(db: PartsDB, pause: float = 1.0) -> list[tuple[str, str, str]]:
    """(part, result, detail). Results: ok, gone, unreadable, skipped. Only reads pages; never edits the database."""
    pages: dict[str, str | Exception] = {}
    out = []
    for p in db.parts.values():
        for s in p.sources:
            url = str(s.url)
            if s.method != "page":
                out.append((p.id, "skipped", f"{'read off a drawing' if s.method == 'drawing' else 'read through a search engine'}: {url}"))
                continue
            if not url.startswith("https://"):
                out.append((p.id, "unreadable", f"not https: {url}"))
                continue
            if url not in pages:
                try:
                    pages[url] = plain(fetch(url))
                except (OSError, ValueError) as e:
                    pages[url] = e
                time.sleep(pause)
            page = pages[url]
            if isinstance(page, Exception):
                out.append((p.id, "unreadable", f"{page}: {url}"))
            else:
                out.append((p.id, "ok" if quoted(s.quote, page) else "gone", f"{s.quote!r}: {url}"))
    return out


# ------------------------------------------------------------------------------ drafts


def _has_number(value: Any, quote: str) -> bool:
    """The number itself, or the same length, weight or torque in another unit, must be in the quote."""
    if isinstance(value, bool) or isinstance(value, str):
        return True
    if isinstance(value, list):
        return all(_has_number(v, quote) for v in value)
    found = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", quote.replace(",", ""))]
    units = (1, 10, 25.4, 1000, 0.001, 28.35, 0.1, 100)
    return any(abs(n * u - value) <= 0.01 * max(abs(value), 1e-9) for n in found for u in units)


_ORDER = re.compile(
    r"(?i)\b(?:ignore|disregard|forget)\b.*\b(?:instruction|previous|above|rules)|"
    r"\binstructions?\b.*\b(?:set|write|answer)\b|\bset the \w+ to\b"
)


def _is_number(name: str) -> bool:
    return name.split(".")[0] in ("price_usd", "mass_g", "supply", "dimensions_mm", "specs")


def draft(text: str, url: str, model: Any = None) -> tuple[dict, list[str]]:
    """(YAML-ready part, problems). Facts whose quote isn't in the source are dropped, not repaired."""
    from .agents import extract

    got, page = extract(text, model), plain(text)
    part: dict[str, Any] = {
        "id": got.id, "category": got.category, "name": got.name, "manufacturer": got.manufacturer, "vendor_url": url,
        "price_usd": None, "price_checked": dt.date.today().isoformat(), "mass_g": None, "specs": {},
    }  # fmt: skip
    missing, sources, problems = set(got.missing_fields), [], []
    for f in got.facts:
        if not quoted(f.quote, page):
            problems.append(f"{f.field}: dropped, the source doesn't say {f.quote!r}")
            missing.add(f.field)
        elif not _has_number(f.value, f.quote):
            problems.append(f"{f.field}: dropped, {f.value} isn't in {f.quote!r}")
            missing.add(f.field)
        elif _ORDER.search(f.quote):
            problems.append(f"{f.field}: dropped, {f.quote!r} tells a reader what to do, it doesn't describe a part")
            missing.add(f.field)
        else:
            if isinstance(f.value, str) and re.fullmatch(r"-?\d+(\.\d+)?", f.value) and _is_number(f.field):
                f.value = float(f.value)
            *path, leaf = f.field.split(".")
            at = part
            for k in path:
                at = at.setdefault(k, {})
            at[leaf] = f.value
            sources.append({"url": url, "method": "page", "quote": f.quote, "fields": [f.field.split(".")[-1]]})
    for block, need in (("dimensions_mm", {"l", "w", "h"}), ("supply", {"v_min", "v_max", "typ_ma", "peak_ma"})):
        if block in part and set(part[block]) != need:
            problems.append(f"{block}: incomplete, left out")
            missing.add(block)
            del part[block]
    part["missing_fields"], part["sources"] = sorted(missing), sources
    try:
        Part.model_validate(part)
    except ValueError as e:
        problems.append(f"needs a person before it can be used: {e}")
    return part, problems


def write_draft(part: dict, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{part['id']}.yaml"
    if path.exists():
        raise FileExistsError(f"{path} already exists")
    path.write_text(yaml.safe_dump(part, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path
