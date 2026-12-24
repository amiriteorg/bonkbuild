/** Things that are printed, sawn or new: the sizes you can change, the pieces, what isn't proven, and the drawings. */

const g = (v) => (v >= 1000 ? `${(v / 1000).toFixed(1)} kg` : `${v < 10 ? +v.toFixed(1) : Math.round(v)} g`);
const usd = (v) => `$${v < 100 ? v.toFixed(2) : Math.round(v)}`;
const by = (a) => a.map((v) => (v >= 100 ? Math.round(v) : +v.toFixed(1))).join(" × ");
const HOW = { print: "3D printed", cut: "cut to size", saw: "sawn off a bar", buy: "bought", board: "circuit board" };
const KIND = { unproven: "Not shown yet", maker: "Needs a factory", law: "Needs approval", danger: "Can hurt someone" };

/** Short words for what fails, for the headline. */
export function why(c) {
  const id = c.id.replace(/_[a-z0-9]+$/, (x) => (/^_\d+$/.test(x) ? "" : x)), low = c.label[0].toLowerCase() + c.label.slice(1);
  if (c.id.startsWith("range_")) return `${c.limit}${c.unit && ` ${c.unit}`} is the ${c.value > c.limit ? "most" : "least"} for “${c.label}”`;
  return { hold: "it isn’t strong enough", stands: "it tips over", bed: "it is too big for the printer", sheet: "a board is bigger than a sheet", clash: "two pieces are in the same place", budget: "it costs too much", mass: "it is too heavy", footprint: "it is too big", floats: c.label === "Hovers" ? c.value < 0 ? "it sinks" : c.value > 0 ? "it can’t stay down" : "it fills with water" : "it sinks", upright: "it turns over in the water", lifts: "it can’t take off", balance: "it tips over in the air", roll: "it is heavier on one side", climbs: "it can’t climb", speed: "it is too slow to fly", amps: "its motor gets too hot", grounded: "a wheel hangs in the air", drives: "it is too slow", pulls: "its motors get too hot", slope: "it can’t climb that", turns: "it can’t turn", warm: "it gets too hot inside", soft: "its walls go soft", level: c.label.startsWith("Hangs level") ? "it hangs askew" : "it doesn’t float level", program: "the program has a mistake", goal: c.value > c.limit ? `${low} is too high` : `${low} isn’t reached` }[id]
    ?? (c.id.startsWith("whole_") ? "a piece falls apart" : c.id.startsWith("wire_") ? "the circuit has a mistake" : c.id.startsWith("ask_") ? `“${c.label}” isn’t met` : c.id.startsWith("move_") ? "something is in the way when it moves" : c.id.startsWith("push_") ? "a motor is too weak" : c.id.startsWith("inside_") ? low.replace("fits inside", "doesn’t fit inside") : low);
}

/** One sentence for each of the first things that fail. The rest is in the checks. */
export const wrong = (b) => { const bad = b.checks.filter((c) => c.status === "FAIL"); return bad.length ? bad.slice(0, 3).map((c) => `${c.label}: ${c.detail.split(/(?<=\.)\s+(?=[A-Z])/)[0]}`).join(" ") + (bad.length > 3 ? ` And ${bad.length - 3} more.` : "") : ""; };

export const headline = (b, listed) => {
  const bad = [...new Set(b.checks.filter((c) => c.status === "FAIL").map(why))];
  return bad.length ? `Not quite: ${listed(bad.slice(0, 3))}` : b.thing.new ? "New. The sums work out, but nobody has built it" : b.thing.drawn ? "The sums work out. Nobody has built this one yet" : "This can be made";
};

/** The numbers under the picture. */
export const numbers = (p, least) => [[least ? "At least. Prices are missing" : "Material and parts", usd(p.cost_usd), "max_budget_usd"], ["Weight", g(p.auw_g), "max_mass_g"], ["Size in mm", by([p.long_mm, p.wide_mm, p.high_mm]), "max_footprint_mm"], p.print_h > 0 && ["Printing", p.print_h < 1.4 ? `${Math.round(p.print_h * 60)} min` : `${p.print_h.toFixed(p.print_h < 10 ? 1 : 0)} h`]].filter(Boolean);

/** The form: which thing, every size with what it does, the printer. */
export function editor(h, s, b, change, ready) {
  const o = s.object, t = b?.thing;
  const field = (id, label, input) => h("div", { className: "field" }, h("label", { htmlFor: id }, label), input);
  const which = field("which", "Which", h("select", { id: "which", onchange: (e) => change((x) => { x.object = { ...x.object, ready: e.target.value, drawn: null, own: {} }; }) },
    o?.drawn && h("option", { value: "", selected: true }, o.drawn.name), !o && h("option", { value: "" }, "Choose one"), ready.map((r) => h("option", { value: r.id, selected: r.id === o?.ready }, r.name))));
  if (!t) return [which];
  const set = (z, v) => change((x) => { if (v == null || Number.isNaN(v)) delete x.object.own[z.id]; else x.object.own[z.id] = v; });
  const one = (z) => {
    const id = `size-${z.id}`;
    if (z.result) return h("div", { className: "known" }, h("p", {}, z.label, h("b", {}, `${+z.value.toFixed(z.value < 10 ? 2 : 1)} ${z.unit}`)), z.why && h("p", { className: "why" }, z.why));
    if (z.whole && z.min === 0 && z.max === 1) return h("div", {}, h("label", { className: "tick" }, h("input", { type: "checkbox", id, checked: z.value > 0, onchange: (e) => set(z, e.target.checked ? 1 : 0) }), z.label), z.why && h("p", { className: "why" }, z.why));
    return h("div", {}, field(id, z.label, h("div", { className: "unit" }, h("input", { id, type: "number", step: z.whole ? 1 : "any", inputMode: "decimal", min: z.min, max: z.max, value: +z.value.toFixed(z.follows ? 1 : 2), className: z.follows ? "follows" : "",
      onchange: (e) => { if (e.target.validity.badInput) return; const v = e.target.valueAsNumber; set(z, Number.isNaN(v) ? null : Math.min(z.max ?? v, Math.max(z.min ?? v, v))); } }), h("span", {}, z.unit))),
      z.picked && h("p", { className: "why" }, z.picked), (z.why || z.follows) && h("p", { className: "why" }, z.why, z.follows && " Follows the others until you set it."));
  };
  const prints = t.pieces.some((p) => p.make === "print"), printer = (i, name) => h("input", { type: "number", min: 50, max: 2000, value: o.printer_mm[i], "aria-label": `Printer, ${name} in mm`, onchange: (e) => e.target.validity.valid && e.target.value && change((x) => { x.object.printer_mm[i] = e.target.valueAsNumber; }) });
  return [which, h("fieldset", { className: "dims" }, h("legend", {}, "Sizes"), t.sizes.map(one), Object.keys(o.own).length > 0 && h("button", { type: "button", className: "link", onclick: () => change((x) => { x.object.own = {}; }) }, "Back to the usual sizes")),
    prints && h("fieldset", {}, h("legend", {}, "Your printer"), h("div", { className: "bed" }, printer(0, "width"), "×", printer(1, "depth"), "×", printer(2, "height"), "mm"),
      field("plastic", "Prints in", h("select", { id: "plastic", onchange: (e) => change((x) => { x.object.plastic = e.target.value || null; }) }, [["", "What suits it"], ["pla", "PLA"], ["petg", "PETG, for sun and warmth"]].map(([k, l]) => h("option", { value: k, selected: k === (o.plastic ?? "") }, l)))))].filter(Boolean);
}

/** What it is made of. */
export function pieces(h, b, light) {
  const t = b.thing, link = (x) => (/^https:\/\//.test(x.url ?? "") ? h("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, x.label) : h("b", {}, x.label));
  return [h("p", { className: "lead" }, t.about), h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Piece"), h("th", { className: "n" }, "All of them"))), h("tbody", {}, t.pieces.map((x) => h("tr", { "data-part": x.id, onpointerenter: () => light(x.id), onpointerleave: () => light(null), onfocusin: () => light(x.id), onfocusout: () => light(null) },
    h("td", {}, x.n > 1 && `${x.n} × `, link(x), h("p", { className: "quiet" }, `${x.make === "buy" || x.make === "board" ? HOW[x.make] : `${x.material}, ${HOW[x.make]}`}, ${by(x.size)} mm, ${g(x.grams)}${x.n > 1 ? " each" : ""}${x.apart ? ". Not on board, so its weight doesn’t count" : ""}`), x.note && h("p", { className: "quiet" }, x.note)),
    h("td", { className: "n" }, x.usd ? usd(x.usd * x.n) : "")))), h("tfoot", {}, h("tr", {}, h("td", {}, b.summary.includes("at least $") ? "Total of what we know" : "Total"), h("td", { className: "n" }, usd(b.physics.cost_usd))))),
  t.buy.length > 0 && h("h2", {}, "Also needed"), t.buy.length > 0 && h("ul", { className: "needs" }, t.buy.map((x) => h("li", {}, `${x.n > 1 ? `${x.n} × ` : ""}${x.name}`, x.why && h("span", { className: "quiet" }, ` ${x.why}`)))),
  h("p", { className: "quiet" }, t.pieces.some((x) => x.make === "buy") ? "Prices are rough and can change. Screws, glue, tools and shipping come on top." : t.pieces.some((x) => x.make === "saw") ? "A tube from the parts list counts with its price there. For others we count $4 for a kilo of steel, $12 for aluminium and $250 for carbon fiber. You buy whole bars and sheets, and screws and paint come on top." : "Counted with $20 for a kilo of filament and usual prices for board. Screws, glue and whole sheets come on top.")].filter(Boolean);
}

/** What nobody has shown yet. It comes before the checks, because no check can answer it. */
export const open = (h, b) => (b.thing?.open.length ? [h("h2", {}, "Not proven yet"), h("p", { className: "quiet above" }, "No calculation answers these. Every one has a test that does."), ...b.thing.open.map((o) => h("div", { className: "check OPEN" }, h("span", { className: "mark" }, KIND[o.kind]), h("b", {}, o.what), h("span", {}, o.test)))] : []);

/** The prototypes on the way to something new. */
export const plan = (h, b) => (b.thing?.plan.length ? [h("h2", {}, "From idea to thing"), h("ol", { className: "plan-steps" }, b.thing.plan.map((s) => h("li", {}, h("b", {}, s.title), h("p", {}, s.text), s.shows && h("p", { className: "quiet" }, "Then you know: ", s.shows[0].toLowerCase() + s.shows.slice(1))))), h("h2", {}, "Building the first one")] : []);

const STATE = { met: ["PASS", "Worked out"], part: ["PASS", "Has a part"], code: ["PASS", "In the code"], open: ["OPEN", "Needs a test"], unmet: ["FAIL", "Not met"], aim: ["PASS", "Improved"] };

/** Whether there is anything to say about why it is like this. */
export const reasoned = (t) => !!t && !!(t.asks.length || t.concept || t.sources.length || t.tuned);

/** From the brief to the design: what was asked for and what answers it, why it is built like this, and what that rests on. */
export function reasons(h, b) {
  const t = b.thing, ask = (a) => { const [c, s] = STATE[a.state]; return h("div", { className: `check ${a.expert && c === "FAIL" ? "WARN" : c}` }, h("span", { className: "mark" }, s), h("b", {}, a.words), h("span", {}, a.how)); };
  const mine = t.asks.filter((a) => !a.expert), more = t.asks.filter((a) => a.expert), n = (v) => +v.toFixed(Math.abs(v) < 10 ? 2 : 0), c = t.concept, u = t.tuned, v = (x) => (u.unit === "$" ? usd(x) : u.unit === "g" ? g(x) : `${n(x)} ${u.unit}`);
  const when = (s) => (s.found ? `The quote was found on the page on ${s.found}.` : "Nobody has compared the quote with the page on this computer.");
  return [mine.length > 0 && h("h2", {}, "What you asked for"), ...mine.map(ask),
    more.length > 0 && h("h2", {}, "What else decides if it is any good"), ...more.map(ask),
    c && h("h2", {}, "Why it is built like this"), c && h("p", { className: "lead" }, c.why),
    c && h("table", { className: "ways" }, h("thead", {}, h("tr", {}, ["Way to build it", "For it", "Against it"].map((x) => h("th", {}, x)))), h("tbody", {}, c.options.map((o) => { const on = o.name.toLowerCase() === c.chosen.toLowerCase(); return h("tr", {}, h("td", {}, h("b", {}, o.name), on && h("p", { className: "quiet" }, "Chosen")), h("td", {}, o.good), h("td", {}, o.bad)); }))),
    u && u.sizes.length > 0 && h("h2", {}, t.drawn ? "Sizes the computer improved" : "Sizes we picked"), u && u.sizes.length > 0 && h("p", { className: "lead" }, `${u.label}: ${v(u.after)} instead of ${v(u.before)}${u.tries ? `, after ${u.tries} versions with every check on each` : ""}. ${u.why}`),
    u && !t.drawn && !u.sizes.length && h("h2", {}, "Sizes we picked"), u && !t.drawn && !u.sizes.length && h("p", { className: "lead" }, `The usual ones. We tried ${u.tries} versions, and none of the others was ${u.label === "Price" ? "cheaper" : "lighter"} and passed every check.`), u && u.sizes.length > 0 && h("ul", { className: "needs" }, u.sizes.map((s) => h("li", {}, s))),
    t.sources.length > 0 && h("h2", {}, "What was looked up"), ...t.sources.map((s) => h("div", { className: "fact" }, h("b", {}, s.says), h("p", {}, `“${s.quote}” `, /^https:\/\//.test(s.url) && h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, new URL(s.url).hostname.replace(/^www\./, ""))), h("p", { className: "quiet" }, s.uses.length ? `Used for: ${s.uses.join(", ")}. ` : "", when(s))))].filter(Boolean);
}

/** The circuit and its program, under their drawing. */
export function circuit(h, b, code) {
  const { circuit: c, program: p } = b.thing, link = (d) => (d.url ? h("a", { href: d.url, target: "_blank", rel: "noopener noreferrer" }, d.label) : h("b", {}, d.label));
  if (!c) return [];
  return [c.notes.length > 0 && h("ul", { className: "needs" }, c.notes.map((x) => h("li", {}, x))),
    h("h2", {}, `${c.wires.length} connections`), h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Connects"))), h("tbody", {}, c.wires.map((w) => h("tr", {}, h("td", {}, h("b", {}, w.id)), h("td", {}, w.pins.map((x) => h("p", {}, x)), w.note && h("p", { className: "quiet" }, w.note)))))),
    h("h2", {}, "Its parts"), h("table", {}, h("tbody", {}, c.devices.map((d) => h("tr", {}, h("td", {}, link(d), d.value && ` ${d.value}`, d.does && h("p", { className: "quiet" }, d.does)))))),
    p && h("h2", {}, "Its program"), p && h("p", { className: "lead" }, `${p.lines} lines for the ${p.board}. Plug the board in and run “pio run -t upload” in the firmware folder. That needs PlatformIO, which is free.`),
    p && p.use.length > 0 && h("ul", { className: "needs" }, p.use.map((x) => h("li", {}, x))), p && code && h("details", {}, h("summary", {}, "Read the program"), h("pre", {}, code))].filter(Boolean);
}

const ENDS = { stl: "For a 3D printer, already the right way up", dxf: "The outline, for a laser, a router or a CAD program", kicad_pcb: "The board’s outline for KiCad. Its parts and tracks are still to be placed" };
const FILES = { "circuit.svg": "The circuit, to print", "circuit.kicad_sch": "The circuit for KiCad, to draw a board from", "hub_board/README.md": "A circuit board that joins the parts: what is on it, what stays a wire, and where it fits", "hub_board/hub_board.kicad_pro": "Open this folder in KiCad", "hub_board/parts.csv": "What to order for that board", "hub_board/hub_board.svg": "That board from above", "wiring.csv": "Every connection, pin to pin", "firmware/platformio.ini": "Open this folder in PlatformIO", "firmware/src/pins.h": "Which pin does what, written from the circuit", "firmware/src/main.cpp": "The program", "report.md": "Everything on this page as text", "drawing.svg": "All sides with their sizes, to print", "cutting.svg": "How to saw the boards out of whole sheets", "cutting.csv": "Every board with its size", "sawing.csv": "Which lengths to saw off which bar", "shopping.csv": "What to buy", "thing.json": "The drawing itself: every shape and every sum", "verified_build.json": "All data, for other programs" };
export const about = (n, named = false) => FILES[n] ?? (named ? undefined : ENDS[n.split(".").pop()]);
