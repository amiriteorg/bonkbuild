"""Research papers: found, read and quoted, with canned answers instead of the internet."""

import json
import time
import urllib.error

import pytest

from bonkbuild import cli, papers
from bonkbuild.library.web import Refused, Web

ALEX = {"results": [
    {"title": "Strength of printed <i>PLA</i> between layers", "publication_year": 2021, "doi": "https://doi.org/10.1/a", "cited_by_count": 9,
     "best_oa_location": {"landing_page_url": "https://arxiv.org/abs/2101.00001v2", "pdf_url": None},
     "locations": [], "abstract_inverted_index": {"We": [0], "pulled": [1], "printed": [2], "PLA": [3], "layers": [4], "apart": [5], "at": [6], "22": [7], "MPa.": [8]}},
    {"title": "Cheese", "publication_year": 1999, "doi": None, "cited_by_count": 900, "best_oa_location": None, "locations": [], "abstract_inverted_index": None},
]}  # fmt: skip
EPMC = {"resultList": {"result": [{"title": "PLA parts under load", "pubYear": "2020", "pmcid": "PMC1", "abstractText": "<h4>Aim</h4>We load printed PLA layers.", "citedByCount": 1},
                                  {"title": "Other", "pubYear": "2020", "pmcid": "PMC2", "abstractText": "", "citedByCount": 0}]}}  # fmt: skip
XML = """<article><front><p>PLA layers 99 MPa in the front matter</p></front><body><sec><title>Results</title>
<p>Across the layers the printed PLA broke at 28.4&#160;MPa, and along them at 51.2 MPa <xref>[12]</xref>, for five samples each.</p>
<table><tr><th>Sample</th><th>Strength</th><th>Stiffness</th></tr><tr><td>PLA layers, printed upright</td><td>28.4 MPa</td><td>1.8 GPa</td></tr></table></sec></body>
<back><ref-list><p>PLA layers printed, J. Mat. 12, 345 MPa</p></ref-list></back></article>"""


ATOM = """<feed><title>arXiv Query</title><entry><id>http://arxiv.org/abs/2101.00001v3</id><title>Strength of printed
  PLA between layers</title><published>2021-01-02T00:00:00Z</published><summary>Again.</summary></entry>
<entry><id>http://arxiv.org/abs/cond-mat/0102003v1</id><title>PLA gears</title><published>2001-02-03T00:00:00Z</published><summary>Printed in layers &amp; run.</summary></entry></feed>"""


class Fake:
    """Answers from here, and remembers what was asked."""

    def __init__(self, broken=()):
        self.asked, self.broken = [], broken

    def get(self, url):
        self.asked.append(url)
        if any(b in url for b in self.broken):
            raise urllib.error.HTTPError(url, 503, "busy", {}, None)
        if "openalex" in url:
            return json.dumps(ALEX).encode()
        if "export.arxiv" in url:
            return ATOM.encode()
        if "search?" in url:
            return json.dumps(EPMC).encode()
        if "fullTextXML" in url:
            return XML.encode()
        raise Refused("no")

    def text(self, url):
        return self.get(url).decode()


@pytest.fixture(autouse=True)
def anywhere(monkeypatch):
    monkeypatch.setattr(papers, "public", lambda url: url.startswith("https://"))


def test_finds_papers_in_both_places_and_the_fitting_ones_first():
    got = papers.search("printed PLA strength between layers", web := Fake())
    assert [p.title for p in got[:2]] == ["Strength of printed PLA between layers", "PLA parts under load"]
    assert got[0].url == "https://arxiv.org/abs/2101.00001" and got[0].read == "https://export.arxiv.org/pdf/2101.00001" and "at 22 MPa." in got[0].abstract
    assert not {p.title for p in got} & {"Cheese", "Other"} and len(web.asked) == 3  # nothing to open, and nothing about it
    gears = next(p for p in got if p.title == "PLA gears")  # arXiv, and what two of them know is there once
    assert (gears.read, gears.year, gears.abstract) == ("https://export.arxiv.org/pdf/cond-mat/0102003", 2001, "Printed in layers & run.") and len(got) == 3
    assert [p.year for p in papers.search("printed PLA layers", Fake(broken=["openalex", "arxiv"]))] == [2020]
    assert papers.search("what is the", Fake()) == []


def test_a_paper_with_two_common_words_is_about_something_else(monkeypatch):
    chia = {"title": "Whole and ground chia seeds", "pubYear": "2026", "pmcid": "PMC3", "abstractText": "The effect of grinding on fatty acids, 2 g.", "citedByCount": 5}
    near = {"title": "Ground effect on multicopters", "pubYear": "2025", "pmcid": "PMC4", "abstractText": "Thrust grows by 20 % near it.", "citedByCount": 0}
    monkeypatch.setitem(EPMC, "resultList", {"result": [chia, near]})
    got = papers.search("ground effect hexacopter thrust", Fake(broken=["openalex", "arxiv"]))
    assert [p.title for p in got] == ["Ground effect on multicopters"]
    assert papers._has(["ground", "thrust"], "In the background of thrusters") == {"thrust"}


def test_picks_the_passages_with_numbers_and_leaves_out_the_references():
    (found,) = papers.look_up(["printed PLA strength between layers"], Fake())
    said = " ".join(p.text for p in found)
    assert "28.4 MPa, and along them at 51.2 MPa" in said and "pulled printed PLA layers apart at 22 MPa." in said
    assert "Sample Strength Stiffness; PLA layers, printed upright 28.4 MPa 1.8 GPa" in said
    assert "345" not in said and "99 MPa" not in said
    assert papers.look_up(["printed PLA layers"], Fake(), seconds=0) == [[]]


def test_a_page_that_asks_whether_you_are_a_person_is_no_paper():
    p = papers.Paper("PLA", 2020, "https://x.org/1", "https://x.org/1.pdf", "We load PLA.")
    page = type("W", (), {"get": lambda self, url: b"<html>Prove that you are a person. 12 MPa</html>"})()
    assert papers.load(p, page) == "We load PLA."


def test_a_pdf_reads_like_text():
    page = "The lay-\ners broke at\n22 MPa.\nNext\nReferences\n[1] PLA 1999"
    assert papers._pages(page).startswith("The layers broke at 22 MPa.\nNext") and "1999" not in papers._pages(page)


def test_a_site_that_asks_for_time_gets_it():
    web = Web(wait=1.0)
    web._open = lambda url: b"User-agent: *\nCrawl-delay: 15\nDisallow: /api"
    assert web.may("https://arxiv.org/pdf/1") and not web.may("https://arxiv.org/api/x") and web.slow == {"arxiv.org": 15.0}


def test_one_call_at_a_time_for_a_site_and_a_break_after_too_many():
    from concurrent.futures import ThreadPoolExecutor

    web, now, most, calls = Web(wait=0, again=(), rest=60, offered={"https://a.org/": 0.01}), [0], [0], []

    def read(url, to):
        now[0] += 1
        most[0] = max(most[0], now[0])
        time.sleep(0.02)
        now[0] -= 1
        calls.append(url)
        if "busy" in url:
            raise urllib.error.HTTPError(url, 429, "slow down", {}, None)
        return b"x"

    web._read = read
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(web.get, [f"https://a.org/{n}" for n in range(4)])) == [b"x"] * 4
    assert most == [1] and len(calls) == 4
    for _ in range(2):
        with pytest.raises(Refused, match="come back later"):
            web.get("https://a.org/busy")
    assert len(calls) == 5  # the second time nobody asked


def test_a_model_only_quotes_what_is_in_the_passages(monkeypatch, tmp_path):
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    from bonkbuild import models, study

    monkeypatch.setenv("BONKBUILD_HOME", str(tmp_path))
    monkeypatch.setattr(study.proof, "put", lambda *a, **k: None)
    monkeypatch.setattr(models, "online", lambda name: None)  # it can't search the web, and gets papers all the same
    url, seen = "https://europepmc.org/article/PMC/PMC1", []
    good = {"n": 1, "says": "Across the layers it broke at 28.4 MPa.", "quote": "Across the layers the printed PLA broke at 28.4 MPa", "url": url}
    bad = [good | {"quote": "Across the layers the printed PLA broke at 82.4 MPa"}, good | {"says": "At 30 MPa."}, good | {"url": "https://arxiv.org/abs/2101.00001"}]

    def reply(messages, info):
        seen.append(str(messages[-1]))
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"facts": [good, *bad]})])

    facts = study.study("a hook", ["How strong is it?"], FunctionModel(reply), Fake(), ["printed PLA strength between layers"])
    assert [(f.id, f.quote, f.url) for f in facts] == [("f1", good["quote"], url)] and "1. How strong is it?" in seen[0]
    assert study.study("a hook", ["How strong is it?"], FunctionModel(reply), Fake()) == [] and len(seen) == 1


def test_from_the_command_line(monkeypatch, capsys):
    monkeypatch.setattr(papers, "browser", Fake)
    assert cli.main(["papers", "printed PLA strength between layers"]) == 0
    assert "https://europepmc.org/article/PMC/PMC1" in capsys.readouterr().out


def test_a_broken_pdf_is_a_page_that_cant_be_read():
    pytest.importorskip("pypdf")
    from bonkbuild.library.scout import text_of

    with pytest.raises(Refused, match="can't be read"):
        text_of("https://example.org/a.pdf", type("W", (), {"get": lambda self, url: b"%PDF-1.4\n1 0 obj <</Type /Catalog /Pages 9 0 R>> endobj\ntrailer <</Root 1 0 R>>"})())


def test_two_long_addresses_are_kept_apart_and_searches_grow_old(tmp_path):
    import os

    web = Web(wait=0, keep=tmp_path, days=30)
    web.may = lambda url: True
    web._open = lambda url: url.encode()
    urls = [f"https://api.openalex.org/works?search={w}&{'x' * 190}" for w in ("glue", "wood")]
    assert [web.get(u) for u in [*urls, *urls]] == [u.encode() for u in [*urls, *urls]]
    web._open = lambda url: b"new"
    assert web.get(urls[0]) == urls[0].encode()
    for f in tmp_path.iterdir():
        os.utime(f, (0, 0))
    assert web.get(urls[0]) == b"new"


def test_one_paper_in_both_places_counts_once(monkeypatch):
    twin = json.loads(json.dumps(ALEX))
    twin["results"][0]["title"] = "PLA Parts under Load"
    monkeypatch.setitem(globals(), "ALEX", twin)
    got = [p for p in papers.search("PLA load", Fake()) if "load" in p.title.lower()]
    assert len(got) == 1 and got[0].read.endswith("PMC1/fullTextXML")  # the one with the whole text, clean
