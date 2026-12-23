"""Looks up how a thing like this is designed, before anything is drawn. A language model searches and reads, code opens the same page. Research
papers are found and read by code (papers.py), so that works with every model.

A fact counts when its quote is on the page, word for word, and every number in it is in the quote.
"""

from __future__ import annotations

import re
import urllib.error
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from typing import Any

from pydantic import BaseModel, Field

from . import doing, papers, proof
from .library import get
from .library.scout import _flat, public, text_of
from .library.web import Refused, Web
from .things.model import Circuit, Device, Source

EACH = 3  # questions one search takes on
MOST = 16


class Finding(BaseModel):
    n: int = Field(1, description="the number of the question it answers")
    says: str = Field(max_length=380, description="the fact in one plain sentence, with its number and unit")
    quote: str = Field(max_length=380, description="the exact words of the page that say so")
    url: str = Field(max_length=300)


class Findings(BaseModel):
    facts: list[Finding] = Field(max_length=16)


def together(jobs: list[Callable[[], Any]]) -> list[Any]:
    """Runs them at the same time. Each still belongs to the job of the page that waits for it."""
    if len(jobs) < 2:
        return [j() for j in jobs]
    with ThreadPoolExecutor(len(jobs)) as pool:
        return [f.result() for f in [pool.submit(copy_context().run, j) for j in jobs]]


def numbers(s: str) -> set[str]:
    return {n.rstrip("0").rstrip(".") if "." in n else n for n in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3})", "", s))}


def loose(f: Finding) -> str:
    """What is wrong with it before anybody looks at the page."""
    if len(_flat(f.quote)) < 12:
        return "the quote is too short"
    if extra := numbers(f.says) - numbers(f.quote):
        return f"the quote doesn't have the number {sorted(extra)[0]}"
    return ""


def problem(f: Finding, web: Web) -> str:
    """Why it doesn't count. Empty when it does."""
    if not public(f.url):
        return "it isn't a public https page"
    if bad := loose(f):
        return bad
    try:
        page = _flat(text_of(f.url, web))
    except (Refused, urllib.error.URLError, ValueError, OSError):
        return "a program can't open it"
    return "" if _flat(f.quote) in page else "the quote isn't on it word for word"


def from_papers(goal: str, questions: list[str], about: list[str], model: Any = None, web: Web | None = None) -> list[Finding]:
    """What research papers say to the questions. `about` are the words to look for. The model only gets passages, and quotes them."""
    from .agents import _agent

    got = [p for ps in papers.look_up(about, web) for p in ps]
    if not got:
        return []
    shown = "\n\n".join(f"{i}. {p.paper.title} ({p.paper.year}) {p.paper.url}\n{p.text}" for i, p in enumerate(got, 1))
    asked = "\n".join(f"{n}. {q}" for n, q in enumerate(questions, 1))
    try:
        facts = _agent("read", Findings, model).run_sync(f"What will be built:\n{goal}\n\nThe questions:\n{asked}\n\nThe passages:\n{shown}").output.facts
    except doing.Stopped:
        raise
    except RuntimeError:  # the other facts are still worth something
        return []
    return [f for f in facts if not loose(f) and any(p.paper.url == f.url and _flat(f.quote) in _flat(p.text) for p in got)]


def study(goal: str, questions: list[str], model: Any = None, web: Web | None = None, about: list[str] | None = None) -> list[Source]:
    """Facts with their source, from the web when this model can search it, and from papers when there are words to look for (`about`)."""
    from .agents import _agent
    from .models import online

    questions, searching = questions[:MOST], online(model)
    if not questions or not (searching or about):
        return []

    def some(part: list[tuple[int, str]]) -> list[Finding]:
        agent, own, good, todo = _agent("study", Findings, searching), web or Web(wait=1.0, ok=public), [], dict(part)
        why = dict.fromkeys(todo, "")
        for _ in range(2):  # the second time it knows which pages didn't work
            ask = "\n".join(f"{n}. {q}{why[n]}" for n, q in todo.items())
            for f in agent.run_sync(f"What will be built:\n{goal}\n\nThe questions:\n{ask}").output.facts:
                if f.n not in why:
                    continue
                if bad := problem(f, own):
                    why[f.n] = f" (Not {f.url}: {bad}.)"
                else:
                    good.append(f)
            todo = {n: q for n, q in todo.items() if not any(f.n == n for f in good)}
            if not todo:
                break
        return good

    numbered = list(enumerate(questions, 1))
    jobs: list[Callable[[], Any]] = [lambda p=numbered[i : i + EACH]: some(p) for i in range(0, len(numbered), EACH)] if searching else []
    if about:
        jobs.append(lambda: from_papers(goal, questions, about, model, web))
    found = [f for part in together(jobs) for f in part]
    out, seen = [], set()
    for f in found:
        if (key := (_flat(f.quote), f.url)) in seen:
            continue
        seen.add(key)
        s = Source(id=f"f{len(out) + 1}", says=f.says, quote=f.quote, url=f.url)
        proof.put("source", [s.quote, s.url])
        out.append(s)
    return out


def _page(d: Device, sources: dict[str, Source]) -> str:
    i = get(d.part) if d.part else None
    return sources[d.source].url if d.source in sources else (i.datasheet or i.url) if i else ""


def pins(c: Circuit, sources: list[Source], web: Web | None = None) -> list[str]:
    """Looks for the name of every pin on the page the part is from. Says which names aren't there, and remembers what was found."""
    web, by, out = web or Web(wait=1.0, ok=public), {s.id: s for s in sources}, []
    for d in c.devices:
        url = _page(d, by)
        if len(d.pins) < 3 or not url or proof.get("pins", [d.model_dump(), url]):
            continue
        try:
            page = _flat(text_of(url, web)) if public(url) else ""
        except (Refused, urllib.error.URLError, ValueError, OSError):
            continue
        gone = [p.name for p in d.pins if not any(_flat(x) in page for x in _ways(p.name))]
        if len(gone) * 2 > len(d.pins):
            continue  # the page has no list of pins, so it says nothing about them
        if gone:
            out.append(f"`{d.id}`: {', '.join(gone[:6])} {'are' if len(gone) > 1 else 'is'} not on {url}. Name pins the way the maker does.")
        else:
            proof.put("pins", [d.model_dump(), url], url)
    return out


def _ways(name: str) -> list[str]:
    bare = re.sub(r"\s*\(.*?\)", "", name)
    more = {"3V3": ["3.3V", "3V3"], "GND": ["GND", "ground", "G"], "5V": ["5V", "VBUS", "5.0V"]}.get(bare.upper(), [])
    return [bare, *more, *([m[1] + m[2]] if (m := re.fullmatch(r"(IO|GPIO|GP|D|A)(\d+)", bare, re.I)) else []), *re.split(r"[/_ ]", bare)[:1]]


def seen(c: Circuit, sources: list[Source]) -> tuple[list[str], list[str]]:
    """Labels of the parts whose pins were found on the maker's page, and of the ones where they weren't."""
    by, yes, no = {s.id: s for s in sources}, [], []
    for d in c.devices:
        if len(d.pins) >= 3:
            (yes if proof.get("pins", [d.model_dump(), _page(d, by)]) else no).append(d.label)
    return yes, no
