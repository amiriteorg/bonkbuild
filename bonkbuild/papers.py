"""Looks a question up in research papers: finds open ones, reads them, and picks the passages with numbers that belong to the question.

No language model is needed for that, so models that can't search the web get papers too. OpenAlex knows papers from everywhere. arXiv has the newest on
robots, control and flight. Europe PMC has the whole text of each, also of journals such as Materials and Polymers. All are free and need no key.
Thank you to arXiv for use of its open access interoperability.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.error
from collections import Counter
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from math import log
from urllib.parse import quote, urlencode

from .library.scout import _flat, public, text_of
from .library.web import Refused, Web

OPENALEX = "https://api.openalex.org/works"
ARXIV = "https://export.arxiv.org/api/query"  # for programs, one call every 3 seconds: https://info.arxiv.org/help/api/tou.html
ARXIV_PDF = "https://export.arxiv.org/pdf/"  # programs are asked to read papers there and not on the site for people: https://info.arxiv.org/help/bulk_data.html
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/"  # its team allows 10 calls a second: https://groups.google.com/a/ebi.ac.uk/g/epmc-webservices
LONG = 700  # letters in a passage
SECONDS = 150  # what looking up papers for one design may take
NO = set("""a about above after all also an and any are as at be been being below between by can could did do does down each else enough ever few for from get
gets give gives good had has have high how i if in into is it its just keep know large least less like long low made make makes many may more most much
must need needed needs no not of off often on one only or other our out over own per real same should show size small so some such take takes than that the
their them then there these they thing this those through to too typical typically under until up use used uses using usual very want was we well were what
when where which while who whole why will with within without would you your number value values rule common normal best better""".split())
TROUBLE = (Refused, urllib.error.URLError, ValueError, OSError, KeyError, TypeError)


@dataclass
class Paper:
    title: str
    year: int
    url: str  # where a person reads it
    read: str = ""  # where a program reads it. Empty: only the abstract
    abstract: str = ""
    cited: int = 0
    text: str = field(default="", repr=False)  # what was read


@dataclass
class Passage:
    paper: Paper
    text: str
    score: float


def words(question: str) -> list[str]:
    """What the question is about, in its own order."""
    out = [w for w in re.findall(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", question.lower()) if len(w) > 1 and w not in NO]
    return list(dict.fromkeys(out))


def _stem(w: str) -> str:
    return re.sub(r"(?:ies|es|s|ed|ing)$", "", w) if len(w) > 4 else w


def _openalex(about: list[str], web: Web) -> list[Paper]:
    ask = {"search": " ".join(about[:7]), "filter": "open_access.is_oa:true", "per-page": 8,
           "select": "title,publication_year,doi,cited_by_count,best_oa_location,locations,abstract_inverted_index"}  # fmt: skip
    out = []
    for w in json.loads(web.get(f"{OPENALEX}?{urlencode(ask)}"))["results"]:
        spots = [x for x in [w.get("best_oa_location"), *(w.get("locations") or [])] if x]
        page = w.get("doi") or next((x["landing_page_url"] for x in spots if x.get("landing_page_url")), "")
        arxiv = next((m[1] for x in spots if (m := re.search(r"arxiv\.org/(?:abs|pdf)/([\w./-]+?)(?:v\d+)?(?:\.pdf)?$", x.get("landing_page_url") or ""))), "")
        read = f"{ARXIV_PDF}{arxiv}" if arxiv else next((x["pdf_url"] for x in spots if (x.get("pdf_url") or "").startswith("https://")), "")
        said = sorted((n, k) for k, at in (w.get("abstract_inverted_index") or {}).items() for n in at)
        if page.startswith("https://") and w.get("title"):
            out.append(Paper(_plain(w["title"]), w.get("publication_year") or 0, f"https://arxiv.org/abs/{arxiv}" if arxiv else page, read,
                             _plain(" ".join(k for _, k in said)), w.get("cited_by_count") or 0))  # fmt: skip
    return out


def _epmc(about: list[str], web: Web) -> list[Paper]:
    """All words in one paper at first. If there are hardly any, those with some of them, and `search` drops what is about something else."""
    all_ = " AND ".join([f'TITLE_ABS:"{w}"' for w in about[:2]] + [f'"{w}"' for w in about[2:5]])
    some = " OR ".join(f'TITLE_ABS:"{w}"' for w in about[:7])
    for what in (all_, f"({some})"):
        ask = {"query": f"{what} AND OPEN_ACCESS:y AND IN_EPMC:y", "format": "json", "pageSize": 6 if what == all_ else 20, "resultType": "core"}
        got = json.loads(web.get(f"{EPMC}search?{urlencode(ask)}"))["resultList"]["result"]
        if len(got) >= 2 or what != all_:
            return [
                Paper(
                    title=_plain(r["title"]),
                    year=int(r.get("pubYear") or 0),
                    url=f"https://europepmc.org/article/PMC/{quote(r['pmcid'])}",
                    read=f"{EPMC}{quote(r['pmcid'])}/fullTextXML",
                    abstract=_plain(r.get("abstractText", "")),
                    cited=r.get("citedByCount") or 0,
                )
                for r in got
                if r.get("pmcid")
            ]
    return []


def _arxiv(about: list[str], web: Web) -> list[Paper]:
    for how, n in (("AND", 4), ("OR", 7)):
        ask = {"search_query": f" {how} ".join(f'all:"{w}"' for w in about[:n]), "max_results": 6 if how == "AND" else 20, "sortBy": "relevance"}
        out = []
        for x in re.findall(r"<entry>(.*?)</entry>", web.get(f"{ARXIV}?{urlencode(ask)}").decode("utf-8", "replace"), re.S):
            get = {t: _plain(m[1]) for t in ("id", "title", "summary", "published") if (m := re.search(rf"<{t}[^>]*>(.*?)</{t}>", x, re.S))}
            if (m := re.search(r"/abs/([\w./-]+?)(?:v\d+)?$", get.get("id", ""))) and get.get("title"):
                year = int(get.get("published", "0")[:4] or 0)
                out.append(Paper(get["title"], year, f"https://arxiv.org/abs/{m[1]}", ARXIV_PDF + m[1], get.get("summary", "")))
        if len(out) > 1:
            break
    return out


def _plain(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"</?[a-zA-Z][^<>]*>", "", html.unescape(s)))).strip()


def search(question: str, web: Web | None = None) -> list[Paper]:
    """Open papers about it, those first whose title and abstract have the most of its words. One index that fails doesn't stop the other."""
    web, about, found = web or browser(), words(question), {}
    if not about:
        return []

    def one(ask: Callable[[list[str], Web], list[Paper]]) -> list[Paper]:
        try:
            return ask(about, web)
        except TROUBLE:
            return []

    with ThreadPoolExecutor(3) as pool:
        for papers in pool.map(one, (_epmc, _openalex, _arxiv)):  # the first has clean text, so it wins when two know a paper
            for p in papers:
                found.setdefault(re.sub(r"\W", "", p.title.lower())[:60], p)
    want = [_stem(w) for w in about]

    need = min(3, len(want) // 2 + 1)  # one word in common is chance

    near = [(p, has) for p in found.values() if len(has := _has(want, f"{p.title} {p.abstract}")) >= need]
    often = Counter(w for _, has in near for w in has)

    def fits(x: tuple[Paper, set[str]]) -> float:
        p, has = x
        return sum((1 + (w in _has(want, p.title))) * log(1 + len(near) / often[w]) for w in has) + 0.1 * log(1 + p.cited)

    return [p for p, _ in sorted(near, key=fits, reverse=True)]


def _has(want: list[str], text: str) -> set[str]:
    """Which of the words are in it, from where a word starts: ground isn't in background."""
    return {w for w in want if re.search(rf"\b{re.escape(w)}", text, re.I)}


def browser() -> Web:
    from .library.find import mine

    return Web(wait=1.0, keep=mine().parent / "papers", ok=public, again=(4,), days=60, offered={ARXIV: 3.0, ARXIV_PDF: 3.0, EPMC: 1.0}, timeout=15, rest=600)


def load(p: Paper, web: Web) -> str:
    """The whole text where it is open to programs, otherwise the abstract."""
    if not p.text:
        p.text = p.abstract
        try:
            if p.read.startswith(EPMC):
                p.text = f"{p.abstract}\n\n{_jats(web.text(p.read))}"
            elif p.read and public(p.read) and web.get(p.read)[:5] == b"%PDF-":  # some send a page that asks whether you are a person
                p.text = f"{p.abstract}\n\n{_pages(text_of(p.read, web))}"
        except TROUBLE:
            pass
    return p.text


def _jats(x: str) -> str:
    """Paragraphs and tables, one per block. A row alone doesn't say what its numbers are. References and formulas in LaTeX aren't text."""
    x = re.sub(r"<(ref-list|tex-math|back|front)\b.*?</\1>", " ", x, flags=re.S)
    out = []
    for m in re.finditer(r"<(table|p|title)\b[^>]*>(.*?)</\1>", x, re.S):
        if m[1] == "table":
            rows = [_plain(re.sub(r"</t[dh]>", " ", r)) for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>", m[2], re.S)]
            out.append("; ".join(r for r in rows if r))
        elif s := _plain(m[2]):
            out.append(s)
    return "\n\n".join(out)


def _pages(s: str) -> str:
    """The text of a PDF has a break at every line. A sentence goes on over it."""
    ends = [m.start() for m in re.finditer(r"\n\s*(?:\d+\.?\s*)?(?:references|bibliography|literature cited)\s*\n", s, re.I) if m.start() > len(s) * 0.4]
    s = re.sub(r"(\w)-\n(?=[a-z])", r"\1", s[: ends[-1]] if ends else s)
    return re.sub(r"(?<![.:])\n(?=\S)", " ", s)


def passages(question: str, papers: list[Paper], most: int = 4) -> list[Passage]:
    """The places that have most of its words, and a number. Rare words count more. No paper gives more than two."""
    want, blocks = [_stem(w) for w in words(question)], []
    for p in papers:
        for block in re.split(r"\n\s*\n", p.text):
            says = re.split(r"(?<=[.;])\s+(?=[A-Z(])", block)
            now = ""
            for s in [*says, None]:
                if s is not None and len(now) + len(s) < LONG:
                    now = f"{now} {s}".strip()
                    continue
                if 40 < len(now) <= 2 * LONG and re.search(r"\d", re.sub(r"\[[\d,–\- ]+\]", "", now)):
                    blocks.append((p, now))
                now = s or ""
    has = [_has(want, b) for _, b in blocks]
    often = Counter(w for h in has for w in h)
    scored = [Passage(p, b, sum(log(1 + len(blocks) / often[w]) for w in h) + min(4, len(re.findall(r"\d(?:\.\d+)?\s*(?:[a-zµ°%Ω]|/)", b))) * 0.4)
              for (p, b), h in zip(blocks, has, strict=True) if len(h) >= min(2, len(want))]  # fmt: skip
    out: list[Passage] = []
    for x in sorted(scored, key=lambda x: -x.score):
        if sum(o.paper is x.paper for o in out) < 2 and not any(_flat(x.text) in _flat(o.text) for o in out):
            out.append(x)
    return out[:most]


def look_up(questions: list[str], web: Web | None = None, seconds: float = SECONDS, read: int = 2, most: int = 4) -> list[list[Passage]]:
    """For each question the best passages. Abstracts for all of them first, then whole papers as long as there is time. Different sites are read at once."""
    web, end = web or browser(), time.monotonic() + seconds
    pool = ThreadPoolExecutor(8)
    found: list[list[Paper]] = [[] for _ in questions]
    todo: set[Future] = set()
    at = {pool.submit(search, q, web): n for n, q in enumerate(questions)} if seconds > 0 else {}
    while (at or todo) and time.monotonic() < end:
        done, _ = wait([*at, *todo], end - time.monotonic(), FIRST_COMPLETED)
        for a in done:
            if a in at:
                found[n := at.pop(a)] = a.result()
                todo |= {pool.submit(load, p, web) for p in found[n][:read]}
        todo -= done
    pool.shutdown(wait=False, cancel_futures=True)
    for papers in found:
        for p in papers:
            p.text = p.text or p.abstract
    return [passages(q, papers, most) for q, papers in zip(questions, found, strict=True)]
