"""bonkbuild build "a goal"  |  serve  |  fly "a goal"  |  parts list|verify|add"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from . import pipeline
from .db import default_db, load_dir
from .report import verdict


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bonkbuild", description="Say what the robot must do. Get a machine that fits and wires up.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="work out a machine for a goal")
    b.add_argument("goal")
    b.add_argument("-o", "--out", type=Path, help="write all files to this folder")
    b.add_argument("--json", action="store_true", help="print verified_build.json instead of the report")
    b.add_argument("--llm", action="store_true", help="read the goal and explain the result with a language model")
    b.add_argument("--without", action="append", default=[], metavar="PART", help="leave out a part, for example one that is sold out")
    s = sub.add_parser("serve", help="open the configurator in a browser")
    s.add_argument("--port", type=int, default=8787)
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
    a = ap.parse_args(argv)
    try:
        return {"build": _build, "serve": _serve, "fly": _fly, "parts": _parts}[a.cmd](a)
    except (RuntimeError, FileNotFoundError, FileExistsError, ValueError) as e:
        print(f"bonkbuild: {e}", file=sys.stderr)
        return 2


def _build(a: argparse.Namespace) -> int:
    db = default_db()
    if unknown := [x for x in a.without if x not in db.parts]:
        raise ValueError(f"unknown part: {', '.join(unknown)}. See: bonkbuild parts list")
    r = pipeline.run(a.goal, db, llm=a.llm, exclude=a.without)
    print(r.best.model_dump_json(indent=2) if a.json else r.report)
    for n in r.notes:
        print(n, file=sys.stderr)
    if a.out:
        for path in pipeline.save(r, a.out, db):
            print(path, file=sys.stderr)
    return 0 if r.best.status == "FEASIBLE" else 1


def _serve(a: argparse.Namespace) -> int:
    from .server import serve

    serve(a.port)
    return 0


def _fly(a: argparse.Namespace) -> int:
    from .fly import run

    best = pipeline.run(a.goal).best
    print(f"{best.name}: {verdict(best)}")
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
    part, problems = m.draft(a.text.read_text(encoding="utf-8"), a.url)
    print(m.write_draft(part, a.out))
    for x in problems:
        print(f"  {x}")
    print("Read it against the source before moving it into parts_db.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
