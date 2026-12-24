"""bonkbuild build "a goal"  |  design "a goal"  |  qa show|measure|waive|sign  |  serve
  fly "a goal"  |  parts list|verify|add  |  library find|show|add|update  |  models"""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from . import doing, pipeline
from .db import default_db, load_dir
from .library.buy import ready_made
from .report import verdict


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bonkbuild", description="Say what it must do. Get a machine that fits and wires up.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="work out a machine for a goal")
    b.add_argument("goal")
    b.add_argument("-o", "--out", type=Path, help="write all files to this folder")
    b.add_argument("--json", action="store_true", help="print verified_build.json instead of the report")
    b.add_argument("--llm", action="store_true", help="read the goal and explain the result with a language model")
    b.add_argument("--model", metavar="NAME", help="which one, see: bonkbuild models. Turns --llm on")
    b.add_argument("--without", action="append", default=[], metavar="PART", help="leave out a part, for example one that is sold out")
    c = sub.add_parser("change", help="something different in a thing that was built before, in your own words, with a language model")
    c.add_argument("folder", type=Path, help="what build -o wrote")
    c.add_argument("words", help='for example "10 cm longer, and with a light"')
    c.add_argument("-o", "--out", type=Path, required=True, help="a new folder for the changed one")
    c.add_argument("--model", metavar="NAME", help="which one, see: bonkbuild models")
    d = sub.add_parser("design", help="then draw the board, the printed part and the firmware, and check them")
    d.add_argument("goal")
    d.add_argument("-o", "--out", type=Path, required=True, help="a new folder for everything")
    d.add_argument("--look", default="", metavar="WORDS", help='for example "faceted, black with orange accents, hex vents"')
    d.add_argument("--image", type=Path, help="a picture whose colors to use; with --llm also its shapes")
    d.add_argument("--mark", type=Path, help="a logo to sink into the canopy")
    d.add_argument("--llm", action="store_true", help="read the goal and the picture with a language model")
    d.add_argument("--model", metavar="NAME", help="which one, see: bonkbuild models. Turns --llm on")
    d.add_argument("--without", action="append", default=[], metavar="PART")
    q = sub.add_parser("qa", help="the quality record of a design").add_subparsers(dest="what", required=True)
    q.add_parser("show").add_argument("folder", type=Path)
    x = q.add_parser("measure", help="write down a bench test")
    x.add_argument("folder", type=Path)
    x.add_argument("test")
    x.add_argument("value", help="a number, or yes or no")
    x.add_argument("--by", required=True, metavar="NAME")
    x = q.add_parser("waive", help="accept that a check could not run here")
    x.add_argument("folder", type=Path)
    x.add_argument("check")
    x.add_argument("--by", required=True, metavar="NAME")
    x.add_argument("--why", required=True, metavar="TEXT")
    x = q.add_parser("sign", help="approve, once every bench test has passed")
    x.add_argument("folder", type=Path)
    x.add_argument("--by", required=True, metavar="NAME")
    s = sub.add_parser("serve", help="open the configurator in a browser")
    s.add_argument("--port", type=int, default=8787)
    s.add_argument("--out", type=Path, default=Path("bonkbuild-designs"), help="where designs made on the page are saved")
    sub.add_parser("models", help="which language models are ready on this computer")
    f = sub.add_parser("fly", help="build it, then hover or drive it in a Bonk simulation")
    f.add_argument("goal")
    f.add_argument("--scene", default="room")
    p = sub.add_parser("parts", help="look after the parts database").add_subparsers(dest="what", required=True)
    p.add_parser("list")
    p.add_parser("verify", help="check that our quotes are still on the pages they came from")
    add = p.add_parser("add", help="draft a part from saved page text with a language model")
    add.add_argument("text", type=Path)
    add.add_argument("--url", required=True)
    add.add_argument("--out", type=Path, default=Path("parts_inbox"))
    add.add_argument("--model", metavar="NAME", help="which one, see: bonkbuild models")
    lib = sub.add_parser("library", help="the big list of parts you can buy").add_subparsers(dest="what", required=True)
    x = lib.add_parser("find", help='for example: bonkbuild library find "gearmotor 12V 100 rpm under $30"')
    x.add_argument("words")
    x.add_argument("--kind", default="", help="only this kind, for example servo")
    x.add_argument("-n", type=int, default=10, help="how many")
    lib.add_parser("show", help="everything the list knows about one part").add_argument("id")
    x = lib.add_parser("add", help="search the web for a part that isn't in the list, and check its numbers on the page")
    x.add_argument("words")
    x.add_argument("--model", metavar="NAME", help="which one, see: bonkbuild models. It has to be one that can search")
    x = lib.add_parser("update", help="fetch the newest lists")
    x.add_argument("--read", nargs="*", metavar="SOURCE", help="read the sources themselves instead, which can take hours")
    x.add_argument("--due", action="store_true", help="with --read: only what hasn't been read for a while")
    x.add_argument("--keep", type=Path, metavar="FOLDER", help="with --read: keep the pages here, so a second run is quick")
    r = sub.add_parser("papers", help="what open research papers say about something, with the numbers in them. No language model needed")
    r.add_argument("words", help='as their titles would have it, for example "FDM PLA interlayer tensile strength"')
    r.add_argument("-n", type=int, default=6, help="how many passages")
    a = ap.parse_args(argv)
    try:
        jobs = {"build": _build, "change": _change, "design": _design, "qa": _qa, "serve": _serve, "fly": _fly, "parts": _parts, "models": _models}
        return (jobs | {"library": _library, "papers": _papers})[a.cmd](a)
    except (RuntimeError, FileNotFoundError, FileExistsError, ValueError) as e:
        print(f"bonkbuild: {e}", file=sys.stderr)
        return 2


def _llm(a: argparse.Namespace) -> dict:
    """Which language model to use, and says who gets to read the goal."""
    if not (a.llm or a.model):
        return {"llm": False}
    from .agents import model_name
    from .models import reader

    name = a.model or model_name()
    print(f"Sending this to {reader(name)} ({name}).", file=sys.stderr)
    return {"llm": True, "model": name}


def _step() -> Callable[[str], None]:
    """Says what a long job is doing, and how long it has been at it."""
    start = time.monotonic()

    def tell(text: str) -> None:
        if text.endswith(" tried"):  # it counts up several times a second
            return
        m, s = divmod(int(time.monotonic() - start), 60)
        print(f"{m:3}:{s:02}  {text}", file=sys.stderr, flush=True)

    return tell


def _models(a: argparse.Namespace) -> int:
    from .agents import model_name
    from .models import here

    used = model_name()
    for m in here():
        print(f"{'*' if m['id'] == used else ' '} {m['id']:38}{m['lacks'] or 'ready'}")
    print("* is what --llm uses. Choose another with --model, or for good with BONKBUILD_MODEL.")
    return 0


def _build(a: argparse.Namespace) -> int:
    db = default_db()
    if unknown := [x for x in a.without if x not in db.parts]:
        raise ValueError(f"unknown part: {', '.join(unknown)}. See: bonkbuild parts list")
    with doing.job("cli", _step()):
        llm = _llm(a)
        if llm["llm"]:
            doing.say("Reading your goal")
        r = pipeline.run(a.goal, db, **llm, exclude=a.without)
    print(r.best.model_dump_json(indent=2) if a.json else r.report)
    if not a.json and (sold := ready_made(a.goal)):
        print("## You can buy this\n\nFrom the parts list:\n")
        for i in sold:
            print(f"- {i['name']}", "" if i["usd"] is None else f"${i['usd']:.2f}", i["url"], sep="  ")
    for n in r.notes:
        print(n, file=sys.stderr)
    if a.out:
        for path in pipeline.save(r, a.out, db):
            print(path, file=sys.stderr)
    return 0 if r.best.status == "FEASIBLE" else 1


def _change(a: argparse.Namespace) -> int:
    from .agents import change
    from .schemas import VerifiedBuild

    was = VerifiedBuild.model_validate_json((a.folder / "verified_build.json").read_text(encoding="utf-8"))
    if a.out.exists() and any(a.out.iterdir()):
        raise ValueError(f"{a.out} isn't empty. Name a new folder.")
    a.llm = True
    with doing.job("cli", _step()):
        r = pipeline.done(change(was.name, a.words, was.spec, _llm(a)["model"]))
    print(r.report)
    for path in pipeline.save(r, a.out):
        print(path, file=sys.stderr)
    return 0 if r.best.status == "FEASIBLE" else 1


def _library(a: argparse.Namespace) -> int:
    from .library import find, get, update

    if a.what == "update":
        if a.read is None:
            return 1 if update.fetch() else 0
        ids = a.read or (update.due() if a.due else list(update.SOURCES))
        return 1 if ids and update.collect(ids, keep=a.keep) else 0
    if a.what == "add":
        from .library.scout import scout
        from .models import online, reader

        if not online(a.model):
            raise RuntimeError("searching the web needs Claude with your plan. See: bonkbuild models")
        print(f"Sending this to {reader(online(a.model).removesuffix('+web'))}.", file=sys.stderr)
        got = scout([a.words], a.model)
        for i in got:
            print(f"{i.id}  {i.name}")
        return 0 if got else 1
    if a.what == "show":
        i = get(a.id)
        if not i:
            raise ValueError(f"nothing in the list is called {a.id}")
        size = " × ".join(f"{v:g}" for v in i.size_mm) + " mm" if i.size_mm else ""
        weight = f"{i.grams:g} g{' (worked out by us)' if 'grams' in i.worked_out else ''}" if i.grams else ""
        rows = {"Maker": i.maker, "Size": size, "Weight": weight, "Price": "" if i.usd is None else f"${i.usd:g}"} | i.specs
        rows |= {"Link": i.url, "Data sheet": i.datasheet, "Read from": f"{i.source}, {i.checked}"}
        print(i.name)
        for k, v in rows.items():
            if v:
                print(f"  {k:28}{v}")
        return 0
    found = find(a.words, a.kind or None, a.n)
    for i in found:
        price = "" if i.usd is None else f"${i.usd:g}"
        print(f"{i.id:26}{price:>9}  {i.name}  " + "; ".join(f"{k}: {v}" for k, v in list(i.specs.items())[:3]))
    return 0 if found else 1


def _papers(a: argparse.Namespace) -> int:
    from .papers import look_up

    print("Searching OpenAlex, arXiv and Europe PMC, and reading what is open.", file=sys.stderr)
    got = look_up([a.words], read=4, most=a.n)[0]
    for p in got:
        print(f"{p.paper.title} ({p.paper.year})\n{p.paper.url}\n  {p.text}\n")
    if not got:
        print("Nothing found. Fewer words, or the ones a researcher would use, may help.", file=sys.stderr)
    return 0 if got else 1


def _design(a: argparse.Namespace) -> int:
    try:
        from .design import direction, stage
    except ImportError as e:
        raise RuntimeError(f"The design stage needs: pip install 'bonkbuild[design]' ({e.name} is missing)") from e
    for f in (a.image, a.mark):
        if f and not f.is_file():
            raise FileNotFoundError(f"no such picture: {f}")
    db = default_db()
    if unknown := [x for x in a.without if x not in db.parts]:
        raise ValueError(f"unknown part: {', '.join(unknown)}. See: bonkbuild parts list")
    llm = _llm(a)
    best = pipeline.run(a.goal, db, **llm, exclude=a.without).best
    print(f"{best.name}: {verdict(best)}")
    if best.vehicle_type == "object":
        raise ValueError("This one is drawn already. bonkbuild build -o FOLDER writes its shapes, its drawing and its shopping list.")
    if best.vehicle_type == "system":
        raise ValueError("The design stage draws boards and frames for drones and robots. For this one, bonkbuild build -o FOLDER already writes the case "
            "and the firmware.")
    look = direction.read(a.look, a.image, a.mark, **llm)
    for line in look.because:
        print(f"  {line}")
    r = stage.run(best, db, look, a.out, say=print)
    return _state(a.out, r.record)


def _state(folder: Path, r) -> int:
    from .design import qa

    s = qa.state(r, folder)
    print(f"\n{s[0].upper() + s[1:]}. {qa.MEANS[s]}\n{folder / qa.REPORT}")
    return 1 if s in ("failed", "changed") else 0


def _qa(a: argparse.Namespace) -> int:
    from .design import qa

    if a.what == "measure":
        t = qa.measure(a.folder, a.test, a.value, a.by)
        print(f"{t.label}: {t.result}. Wanted {t.wanted}.")
    elif a.what == "waive":
        qa.waive(a.folder, a.check, a.by, a.why)
    elif a.what == "sign":
        qa.sign(a.folder, a.by)
    r = qa.load(a.folder)
    if a.what == "show":
        for c in r.checks:
            print(f"{c.result:8}{c.id:34}{c.detail}")
        for t in r.bench:
            print(f"{t.result:8}{t.id:34}{t.label}, wanted {t.wanted}")
    return _state(a.folder, r)


def _serve(a: argparse.Namespace) -> int:
    from .server import serve

    serve(a.port, a.out)
    return 0


def _fly(a: argparse.Namespace) -> int:
    from .fly import run

    best = pipeline.run(a.goal).best
    print(f"{best.name}: {verdict(best)}")
    if best.vehicle_type in ("system", "object"):
        raise ValueError("Only drones and robots can be flown or driven in the simulation.")
    result = run(best, scene=a.scene)
    for k, v in result.items():
        print(f"  {k}: {v}")
    return 0 if result["ok"] else 1


def _parts(a: argparse.Namespace) -> int:
    from . import maintain_part as m

    if a.what == "list":
        for p in sorted(load_dir().parts.values(), key=lambda p: (p.category, p.id)):
            price = "?" if p.price_usd is None else f"${p.price_usd:.2f}" + (f"/{p.pack_qty}" if p.pack_qty > 1 else "")
            print(f"{p.category:14}{p.id:32}{price:>12}  {p.name}")
        return 0
    if a.what == "verify":
        rows = m.verify(load_dir())
        for part, result, detail in rows:
            if result in ("gone", "unreadable"):
                print(f"{result:11}{part:32}{detail}")
        n = Counter(r for _, r, _ in rows)
        print(", ".join(f"{n[k]} {k}" for k in ("ok", "gone", "unreadable", "skipped")))
        return 1 if n["gone"] else 0
    part, problems = m.draft(a.text.read_text(encoding="utf-8"), a.url, a.model)
    print(m.write_draft(part, a.out))
    for x in problems:
        print(f"  {x}")
    print("Read it against the source before moving it into parts_db.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
