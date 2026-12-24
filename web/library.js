/** The big list of parts: search it, look at one, put it into the goal. */
import { call } from "./engine.js";
import { searcher } from "./reader.js";

export const usd = (v) => (v == null ? "" : `$${v < 0.1 ? +v.toFixed(4) : v.toFixed(2)}`);
const num = (v) => +v.toFixed(v < 10 ? 2 : 1);
const size = (x) => (x.size_mm ? (x.round && x.size_mm[0] === x.size_mm[1] ? `${num(x.size_mm[0])} mm round, ${num(x.size_mm[2])} mm long` : `${x.size_mm.map(num).join(" × ")} mm`) : "");
const link = (h, url, text) => (/^https:\/\//.test(url ?? "") ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text) : null);
const TRY = ["Gearmotor 12V 100 rpm", "M3x12 countersunk screw", "Bearing 8 mm bore 22 mm outside", "Servo 10 kg·cm under $30", "LiPo charger 1A", "10x4.7 propeller"];

export function library(h, use) {
  let turn = 0;
  const words = h("input", { type: "search", id: "find", placeholder: "Stepper motor 12V 1A", autocomplete: "off", maxLength: 200, oninput: () => { clearTimeout(words.wait); words.wait = setTimeout(look, 250); } });
  const kind = h("select", { id: "find-kind", "aria-label": "Kind of part", onchange: () => look() }, h("option", { value: "" }, "All kinds"));
  const list = h("div", { className: "found" }), note = h("p", { className: "quiet", role: "status" }), from = h("p", { className: "quiet from" });
  const box = h("dialog", { className: "library", "aria-labelledby": "library-title", onclick: (e) => e.target === box && box.close() },
    h("div", { className: "library-head" }, h("h2", { id: "library-title" }, "Parts"), h("form", { method: "dialog" }, h("button", {}, "Close")),
      h("form", { className: "find", role: "search", onsubmit: (e) => { e.preventDefault(); look(); } }, h("label", { htmlFor: "find" }, "What it is and what it must do"), h("div", { className: "row" }, words, kind)), note),
    list, from);
  document.body.append(box);

  function row(x) {
    const facts = Object.entries(x.specs), short = facts.slice(0, 3).map(([k, v]) => `${k}: ${v}`).join(", ");
    const rows = [["Kind", x.kind_name], ["Maker", x.maker], ["Size", size(x)], ["Weight", x.grams == null ? "" : `${num(x.grams)} g${x.worked_out.includes("grams") ? ", worked out from its shape" : ""}`], ...facts].filter(([, v]) => v);
    return h("details", { className: "part" }, h("summary", {}, h("span", {}, h("b", {}, x.name), h("span", { className: "quiet" }, short)), h("span", { className: "n" }, usd(x.usd))),
      h("div", { className: "facts" }, h("table", {}, h("tbody", {}, rows.map(([k, v]) => h("tr", {}, h("th", { scope: "row" }, k), h("td", {}, v))))),
        h("p", { className: "links" }, h("button", { type: "button", onclick: () => { box.close(); use(x); } }, "Add to my goal"), link(h, x.url, "Where it is from"), link(h, x.datasheet, "Data sheet"), h("span", { className: "quiet" }, `Read ${x.checked}`))));
  }

  /** What the list doesn't have: a model with web search names a page, and the program checks every number on it. */
  function further(q) {
    const m = searcher();
    if (!q || !m) return [];
    const who = m.label.split(",")[0], button = h("button", { type: "button", onclick: async () => {
      const mine = turn;
      button.disabled = true; button.textContent = "Reading shops and data sheets. This takes about a minute";
      try {
        const { items } = await call({ op: "look", q, model: m.id });
        if (mine !== turn) return;
        if (items.length) { list.prepend(...items.map(row)); list.querySelector("details").open = true; button.parentNode.remove(); box.scrollTo(0, 0); } else { button.replaceWith(h("p", {}, "It found no page where the numbers could be checked. Try the exact name of a product.")); }
      } catch (e) { if (mine === turn) button.replaceWith(h("p", { className: "bad", role: "alert" }, e.message)); }
    } }, `Search the web for it with ${who}`);
    return [h("div", { className: "further" }, button, h("p", { className: "quiet" }, `Your words go to ${m.to}. A number only gets into your list when the page really says it.`))];
  }

  async function look() {
    const mine = ++turn, q = words.value.trim(), asked = q || kind.value;
    note.textContent = "Searching";
    try {
      const r = await call({ op: "find", q, kind: kind.value }, (s) => { if (mine === turn) note.textContent = s; });
      if (mine !== turn) return;
      if (kind.options.length < 2) kind.append(...r.kinds.map((k) => h("option", { value: k.id }, `${k.name} (${k.n.toLocaleString("en-US")})`)));
      note.textContent = !asked ? `${r.total.toLocaleString("en-US")} parts. Say what it is and the numbers that matter.` : r.items.some((x) => x.fits) ? "" : "Nothing in the list fits that. Try fewer numbers, or another word.";
      list.replaceChildren(...(asked ? [...r.items.filter((x) => x.fits).map(row), ...further(q), ...(r.items.some((x) => !x.fits) ? [h("h3", {}, "Not quite that, or the list doesn’t say")] : []), ...r.items.filter((x) => !x.fits).map(row)] : [h("div", { className: "tries" }, TRY.map((t) => h("button", { type: "button", onclick: () => { words.value = t; look(); } }, t)))]));
      from.replaceChildren(...r.sources.flatMap((s, i, a) => [i ? (i < a.length - 1 ? ", " : " and ") : "From: ", link(h, s.url, s.name) ?? s.name, ` (${s.checked})`]), ". Prices change, so look at the shop before you order.");
    } catch (e) { if (mine === turn) note.textContent = e.message; }
  }
  return { open: (q) => { if (q) { words.value = q; kind.value = ""; } box.showModal(); words.focus(); look(); } };
}
