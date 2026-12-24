"""The files for a thing: what a printer, a saw, a laser, a board house and a person need. Everything comes from the same drawing."""

from __future__ import annotations

import csv
import io
import json
from html import escape

from .. import program
from ..case import stl
from ..schemas import VerifiedBuild
from . import circuit, ready
from .judge import KERF, SHEET, STUFF, Work, _bar, bars, plank, sheets, work
from .kernel import Poly
from .model import Circuit

INK, PALE = "#24313f", "#8a94a0"
KIND = {"unproven": "Not shown yet", "maker": "Needs a maker with special machines", "law": "Needs approval", "danger": "Can hurt someone"}

STATE = {"met": "worked out", "part": "there is a part for it", "code": "the program does it", "open": "only a test can show it", "unmet": "not met",
         "aim": "what its sizes were improved for"}


def files(b: VerifiedBuild) -> dict[str, str]:
    assert b.spec.object and b.thing
    w = work(b.spec.object)
    out = {"report.md": report(b), "drawing.svg": drawing(w, b.name), "shopping.csv": shopping(b)}
    good = b.status == "FEASIBLE"  # what fails its checks is explained and drawn, but nobody should make it by accident
    for m in w.made if good else []:
        if m.piece.make == "print":
            out[f"{m.piece.id}.stl"] = stl(m.mesh, m.piece.id)
        elif m.piece.make == "cut":
            out[f"{m.piece.id}.dxf"] = dxf(w.flats[m.piece.id])
        elif m.piece.make == "board":
            out[f"{m.piece.id}.kicad_pcb"] = outline(w.flats[m.piece.id], m.size[2], m.piece.label)
    if good and any(m.piece.make == "cut" for m in w.made):
        out["cutting.csv"] = cut_list(b)
        if _layout(b):
            out["cutting.svg"] = cutting(w)
    if good and _on_bars(w):
        out["sawing.csv"] = saw_list(w)
    if c := w.thing.circuit:
        out["circuit.svg"] = circuit.drawing(c, b.name)
        if good:
            out |= {"circuit.kicad_sch": circuit.schematic(c, b.name), "wiring.csv": circuit.wiring_csv(c)} | _board(w, c, b.name)
            if w.thing.program:
                out |= program.files(c, w.thing.program)
    if good and b.spec.object.ready and (also := ready.get(b.spec.object.ready).also):
        out |= also(b.spec.object.own)
    out["thing.json"] = json.dumps(w.thing.model_dump(mode="json", exclude_defaults=True) | {"set": b.spec.object.own}, indent=1, ensure_ascii=False)
    return out | {"verified_build.json": b.model_dump_json(indent=2)}


def _board(w: Work, c: Circuit, name: str) -> dict[str, str]:
    try:
        from . import hub
    except ImportError:  # the browser has no numpy, which the copper is laid with
        return {}
    return hub.files(c, name, [(m.piece.label, *sorted(m.size)[:0:-1]) for m in w.made if m.piece.make == "board"])


# ----------------------------------------------------------------------------------------- text


def verdict(b: VerifiedBuild) -> str:
    t = b.thing
    if t is None:
        return b.summary
    bad = [c for c in b.checks if c.status == "FAIL"]
    if bad:
        return "Not like this. " + " ".join(f"{c.label}: {c.detail}" for c in bad[:3])
    look = sum(c.status == "WARN" for c in b.checks)
    tail = f" {look} things to look at." if look > 1 else " One thing to look at." if look else ""
    if t.new:
        n = len(t.open)
        open_ = f"{n} {'questions are' if n != 1 else 'question is'} open that only a prototype can answer"
        return f"This design is new and nobody has built it. The sums work out, and {open_}.{tail}"
    if t.drawn:
        return "The sums work out, but a language model drew this and nobody has built it yet." + tail
    return "This can be made." + tail


def report(b: VerifiedBuild) -> str:
    from ..report import GROUPS, MARK
    from .build import steps, weight

    t, p = b.thing, b.physics
    assert t
    out = [f"# {b.name}", "", verdict(b), "", t.about, ""]
    if b.spec.unread:
        out += [f"Not used from what you wrote: {', '.join(b.spec.unread)}.", ""]
    if b.relaxations:
        out += ["Change one of these and it works:", ""] + [f"- {r.text}" for r in b.relaxations] + [""]
    out += ["| | |", "|---|---|", f"| Size | {p['long_mm']:g} × {p['wide_mm']:g} × {p['high_mm']:g} mm |", f"| Weight | {weight(p['auw_g'] or 0)} |",
            f"| Material and bought parts | {'at least' if 'at least $' in b.summary else 'about'} "
            f"${p['cost_usd']:.2f}, without screws, glue and shipping |"]  # fmt: skip
    if p.get("print_h"):
        out.append(f"| Printing | about {p['print_h']:g} hours |")
    for title, expert in (("What you asked for", False), ("What else decides if it is any good", True)):
        if some := [a for a in t.asks if a["expert"] == expert]:
            out += ["", f"## {title}", ""] + [f"- {a['words']}: {STATE[a['state']]}. {a['how']}".rstrip() for a in some]
    if c := t.concept:
        out += ["", "## Why it is built like this", "", c["why"], "", "| Way to build it | For it | Against it |", "|---|---|---|"]
        for o in c["options"]:
            took = " (chosen)" if o["name"].lower() == c["chosen"].lower() else ""
            out.append(f"| {_cell(o['name'])}{took} | {_cell(o['good'])} | {_cell(o['bad'])} |")
    if t.tuned and t.tuned["sizes"]:
        u = t.tuned
        tried = f"Code tried {u['tries']} versions. " if u["tries"] else ""
        out += ["", "## Better sizes", "", f"{tried}{u['label']}: {u['before']:g} → {u['after']:g} {u['unit']}. {u['why']}", ""]
        out += [f"- {s}" for s in u["sizes"]]
    if t.open:
        out += ["", "## Not proven yet", ""] + [f"- **{KIND[o['kind']]}.** {o['what']} How to find out: {o['test']}" for o in t.open]
    if t.plan:
        out += ["", "## From idea to thing", ""]
        out += [f"{i + 1}. **{s['title']}.** {s['text']}" + (f" After it you know: {s['shows']}" if s["shows"] else "") for i, s in enumerate(t.plan)]
    out += ["", "## Sizes", "", "| | | Why |", "|---|---|---|"]
    out += [f"| {s.label} | {s.value:g} {s.unit} | {_cell(s.why)}{' Follows from the others.' if s.follows else ''} |" for s in t.sizes]
    out += ["", "## Pieces", "", "| Piece | How | Size in mm | Each |", "|---|---|---|---|"]
    for x in t.pieces:
        name = f"[{_cell(x.label)}]({x.url})" if x.url else _cell(x.label)
        out.append(f"| {x.n} × {name} | {x.material} | {' × '.join(f'{v:g}' for v in x.size)} | {weight(x.grams)}, ${x.usd:.2f} |")
    if t.buy:
        out += ["", "Also needed:", ""] + [f"- {x['n']} × {x['name']}" + (f". {x['why']}" if x["why"] else "") for x in t.buy]
    if t.circuit:
        out += ["", "## Circuit", "", "| Connection | Pins |", "|---|---|"] + [f"| {x['id']} | {_cell('; '.join(x['pins']))} |" for x in t.circuit["wires"]]
        out += [""] + [f"- {n}" for n in t.circuit["notes"]] if t.circuit["notes"] else []
    if t.program:
        out += ["", "## Program", "", f"For the {t.program['board']}, in `firmware/`. Plug the board in, then `pio run -t upload` with PlatformIO.", ""]
        out += [f"- {x}" for x in t.program["use"]]
    out += ["", "## Checks"]
    for g, title in GROUPS:
        if cs := [c for c in b.checks if c.group == g]:
            out += ["", f"### {title}", ""] + [f"- {MARK[c.status]}: {c.label}. {c.detail}" for c in cs]
    if b.spec.assumptions_made:
        out += ["", "## What we assumed", ""] + [f"- {a}" for a in b.spec.assumptions_made]
    out += ["", "## Making it", ""] + [f"{i + 1}. **{s['title']}.** {s['text']}" for i, s in enumerate(steps(b))]
    if t.sources:
        out += ["", "## Where the numbers are from", ""]
        for s in t.sources:
            when = f"found on the page on {s['found']}" if s["found"] else "not checked on this computer"
            out.append(f"- {s['says']} “{s['quote']}” <{s['url']}>, {when}." + (f" Used for: {', '.join(s['uses'])}." if s["uses"] else ""))
    out += ["", "Strength is beam theory with careful figures for the material. It doesn't see sharp corners, bad prints or impact. "
            "Test anything that carries a person, or hangs over one, with more than it has to hold."]  # fmt: skip
    return "\n".join(out) + "\n"


def _cell(s: str) -> str:
    return s.replace("|", "/")


def shopping(b: VerifiedBuild) -> str:
    assert b.thing
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["item", "how many", "about usd each", "link", "note"])
    for p in b.thing.pieces:
        if p.make in ("buy", "board"):
            w.writerow([p.label, p.n, p.usd or "", p.url or "", p.note])
    stuff: dict[str, float] = {}
    for p in b.thing.pieces:
        if p.make == "print":
            stuff[p.material] = stuff.get(p.material, 0) + p.grams * p.n
    for name, g in stuff.items():
        w.writerow([f"{name} filament", f"{g:.0f} g", "", "", ""])
    for name, t, _ in _layout(b):
        w.writerow([f"{name} {t:g} mm, {SHEET[0]:.0f} × {SHEET[1]:.0f} mm", 1, "", "", "See cutting.svg"])
    if b.spec.object:
        for kind, on in _on_bars(work(b.spec.object)):
            w.writerow([kind, f"{sum(v + KERF for _, v in on) / 1000:.2f} m", "", "", f"{len(on)} pieces, see sawing.csv"])
    for x in b.thing.buy:
        w.writerow([x["name"], x["n"], "", "", x["why"]])
    return f.getvalue()


def cut_list(b: VerifiedBuild) -> str:
    assert b.thing
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["piece", "how many", "long mm", "wide mm", "thick mm", "material"])
    for p in b.thing.pieces:
        if p.make == "cut":
            w.writerow([p.label, p.n, f"{max(p.size[:2]):g}", f"{min(p.size[:2]):g}", f"{p.size[2]:g}", p.material])
    return f.getvalue()


def saw_list(w: Work) -> str:
    """Every bar with what is sawn off it, in that order."""
    f, names = io.StringIO(), {m.piece.id: m.piece.label for m in w.made}
    out = csv.writer(f)
    out.writerow(["bar", "of", "piece", "long mm"])
    for i, (kind, on) in enumerate(_on_bars(w), 1):
        for id, long in on:
            out.writerow([i, kind, names[id], f"{long:.1f}"])
    return f.getvalue()


def _on_bars(w: Work) -> list:
    return bars([(m.piece.id, _bar(m), max(m.size), len(m.placed)) for m in w.made if m.piece.make == "saw" or plank(m.piece, m.size)])


def _layout(b: VerifiedBuild) -> list:
    assert b.thing
    return sheets([(p.id, p.material, p.size, p.n) for p in b.thing.pieces if p.make == "cut" and not plank(p, p.size)])


# -------------------------------------------------------------------------------------- drawings


def _path(polys: list[Poly], x: float, y: float, k: float) -> str:
    """Up on paper is up in the drawing."""
    return "".join("M" + "L".join(f"{x + p[0] * k:.1f} {y - p[1] * k:.1f}" for p in q) + "Z" for q in polys)


def _dim(x0: float, y0: float, x1: float, y1: float, text: str) -> str:
    """A dimension line with the number in the middle, along x or along y."""
    flat, mx, my = y0 == y1, (x0 + x1) / 2, (y0 + y1) / 2
    ends = f"M{x0:.1f} {y0 - 4:.1f}v8M{x1:.1f} {y1 - 4:.1f}v8" if flat else f"M{x0 - 4:.1f} {y0:.1f}h8M{x1 - 4:.1f} {y1:.1f}h8"
    turn = "" if flat else f' transform="rotate(-90 {mx - 6:.1f} {my:.1f})"'
    at = (mx, my - 5) if flat else (mx - 6, my)
    return (f'<path d="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}{ends}" fill="none" stroke="{PALE}"/>'
            f'<text x="{at[0]:.1f}" y="{at[1]:.1f}" text-anchor="middle" font-size="13" fill="{INK}"{turn}>{escape(text)}</text>')  # fmt: skip


def _long(v: float) -> str:
    return f"{v:.0f}" if v >= 100 or abs(v - round(v)) < 0.05 else f"{v:.1f}"


def drawing(w: Work, name: str) -> str:
    """Front, side and top, with the size over all. Hidden lines show, so nothing is lost behind something else."""
    box = {}
    for v, ps in w.views.items():
        pts = [p for _, q in ps for one in q for p in one]
        box[v] = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    wide = [box[v][2] - box[v][0] for v in ("front", "side", "top")]
    high = [box[v][3] - box[v][1] for v in ("front", "side", "top")]
    k = min(430 / (max(wide[0], wide[2]) + wide[1]), 560 / (max(high[0], high[1]) + high[2]))
    left, top, gap = 90.0, 90.0, 90.0
    a, c = max(wide[0], wide[2]) * k, max(high[0], high[1]) * k
    spots = {"front": (left, top), "side": (left + a + gap, top), "top": (left, top + c + gap)}
    full_w, full_h = left + a + gap + wide[1] * k + 50, top + c + gap + high[2] * k + 70
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {full_w:.0f} {full_h:.0f}" font-family="system-ui,sans-serif">',
         f'<rect width="{full_w:.0f}" height="{full_h:.0f}" fill="#fff"/>',
         f'<text x="{left}" y="34" font-size="20" font-weight="600" fill="{INK}">{escape(name)}</text>',
         f'<text x="{left}" y="54" font-size="12" fill="{PALE}">All sizes in mm. Don\'t measure on the paper, read the numbers.</text>']  # fmt: skip
    for v, title in (("front", "Front"), ("side", "Right side"), ("top", "From above")):
        (x, y), (x0, y0, x1, y1) = spots[v], box[v]
        ww, hh = (x1 - x0) * k, (y1 - y0) * k
        for _, polys in w.views[v]:
            d = _path(polys, x - x0 * k, y + y1 * k, k)
            o.append(f'<path d="{d}" fill="{INK}" fill-opacity=".05" fill-rule="evenodd" stroke="{INK}" stroke-width="1.2"/>')
        o.append(f'<text x="{x:.1f}" y="{y + hh + 22:.1f}" font-size="12" fill="{PALE}">{title}</text>')
        o.append(_dim(x, y - 14, x + ww, y - 14, _long(x1 - x0)))
        if v == "front":
            o.append(_dim(x - 18, y, x - 18, y + hh, _long(y1 - y0)))
    return "\n".join(o) + "\n</svg>\n"


def cutting(w: Work) -> str:
    """Every sheet with its boards on it, and the size of each board."""
    names = {m.piece.id: m.piece.label for m in w.made}
    pages = sheets([(m.piece.id, m.piece.material, m.size, len(m.placed)) for m in w.made if m.piece.make == "cut" and not plank(m.piece, m.size)])
    k, tall = 0.4, SHEET[1] * 0.4 + 60
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SHEET[0] * k + 40:.0f} {tall * len(pages) + 20:.0f}" font-family="system-ui,sans-serif">',
         '<rect width="100%" height="100%" fill="#fff"/>']  # fmt: skip
    for i, (stuff, t, cuts) in enumerate(pages):
        y0 = tall * i + 44
        about = f"\u2003Sheet {i + 1} of {len(pages)}, {SHEET[0]:.0f} × {SHEET[1]:.0f} mm, {KERF:.0f} mm between boards for the saw"
        o.append(f'<text x="20" y="{y0 - 14:.0f}" font-size="15" font-weight="600" fill="{INK}">{STUFF[stuff].name}, {t:g} mm thick'
                 f'<tspan font-weight="400" fill="{PALE}">{about}</tspan></text>')  # fmt: skip
        o.append(f'<rect x="20" y="{y0:.0f}" width="{SHEET[0] * k:.0f}" height="{SHEET[1] * k:.0f}" fill="#f4f5f6" stroke="{PALE}"/>')
        for id, x, y, ww, hh, lay in cuts:
            px, py = 20 + x * k, y0 + y * k
            shape = [[(p[1], -p[0]) for p in q] for q in w.flats[id]] if lay else w.flats[id]
            lx, hy = min(p[0] for q in shape for p in q), max(p[1] for q in shape for p in q)
            o.append(f'<path d="{_path(shape, px - lx * k, py + hy * k, k)}" fill="#e9dcc3" fill-rule="evenodd" stroke="{INK}"/>')
            size = f"{_long(ww)} × {_long(hh)}"
            fs = min(13.0, hh * k * 0.42, ww * k / max(1, len(names[id]) + len(size) + 2) * 1.8)
            if fs >= 5:
                o.append(f'<text x="{px + ww * k / 2:.1f}" y="{py + hh * k / 2 + fs * 0.35:.1f}" text-anchor="middle" font-size="{fs:.1f}" fill="{INK}" '
                         'stroke="#e9dcc3" stroke-width="4" paint-order="stroke">'
                         f"{escape(names[id])}  {size}</text>")  # fmt: skip
    return "\n".join(o) + "\n</svg>\n"


def dxf(polys: list[Poly]) -> str:
    """The outline in mm, as closed polylines every laser, router and CAD program reads (R12)."""
    o = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", "9", "$INSUNITS", "70", "4", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for q in polys:
        o += ["0", "POLYLINE", "8", "CUT", "66", "1", "70", "1", "10", "0", "20", "0", "30", "0"]
        for x, y in q:
            o += ["0", "VERTEX", "8", "CUT", "10", f"{x:.3f}", "20", f"{y:.3f}", "30", "0"]
        o += ["0", "SEQEND", "8", "CUT"]
    return "\n".join([*o, "0", "ENDSEC", "0", "EOF"]) + "\n"


def outline(polys: list[Poly], thick: float, title: str) -> str:
    """An empty KiCad board with the right outline and holes. The circuit on it is still to be designed."""
    ox, oy = 100.0, 100.0
    o = ['(kicad_pcb (version 20241229) (generator "bonkbuild") (generator_version "9.0")',
         f'(general (thickness {thick:g}) (legacy_teardrops no)) (paper "A4")', f"(title_block (title {json.dumps(title, ensure_ascii=False)}))",
         '(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen") (1 "F.Mask" user) (3 "B.Mask" user) '
         '(13 "F.Paste" user) (15 "B.Paste" user) (17 "Dwgs.User" user "User.Drawings") (25 "Edge.Cuts" user) (27 "Margin" user) '
         '(31 "F.CrtYd" user "F.Courtyard") (29 "B.CrtYd" user "B.Courtyard") (35 "F.Fab" user) (33 "B.Fab" user))',
         "(setup (pad_to_mask_clearance 0))", '(net 0 "")']  # fmt: skip
    for q in polys:
        pts = " ".join(f"(xy {ox + x:.3f} {oy - y:.3f})" for x, y in q)
        o.append(f'(gr_poly (pts {pts}) (stroke (width 0.05) (type solid)) (fill no) (layer "Edge.Cuts"))')
    return "\n".join([*o, ")"]) + "\n"
