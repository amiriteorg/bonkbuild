// Who reads the goal: the built-in reader, or a language model you already have. Models only run behind `bonkbuild serve`,
// on your own computer, where your own Claude Code and Codex are signed in. The hosted page never sees a login or a key.
import { call, warm } from "./engine.js";

const RUN = `uvx --from "bonkbuild[agents] @ git+https://github.com/amiriteorg/bonkbuild" bonkbuild serve`;
const OWN = { id: "", label: "Bonkbuild’s own reader", lacks: "" };
let models = [OWN], picked = "";
try { picked = localStorage.getItem("reader") ?? ""; } catch { /* storage is off */ }

/** The model to use, or null for the built-in reader. */
export const reader = () => { const m = models.find((x) => x.id === picked); return m?.id && !m.lacks ? m : null; };

export async function readers(root, h, goal, changed) {
  if ((await warm()) !== "native") return root.replaceChildren(hosted(h, goal));
  const load = async (req) => { models = [OWN, ...(await call(req)).models]; };
  await load({ op: "models" });

  const hint = h("div", { className: "hint", id: "readerHint" });
  const select = h("select", { id: "reader", "aria-describedby": "readerHint", onchange: () => { picked = select.value; try { localStorage.setItem("reader", picked); } catch { /* fine */ } tell(); } });
  root.replaceChildren(h("label", { htmlFor: "reader" }, "Who reads it"), select, hint);
  fill(); tell();

  const $key = () => hint.querySelector("input");
  function fill() { select.replaceChildren(...models.map((m) => h("option", { value: m.id, selected: m.id === picked }, m.label))); if (select.value !== picked) picked = select.value; }

  function tell(bad = "", other = false) {
    const m = models.find((x) => x.id === picked) ?? OWN, line = (t, wrong) => h("p", { className: wrong ? "bad" : "", role: wrong ? "alert" : null }, t);
    changed();
    if (!m.id) return hint.replaceChildren(line("Looks for words it knows. A language model understands more."));
    if (!m.lacks && !other) return hint.replaceChildren(line(m.to ? `When you press Build it or Change it, your words go to ${m.to}.` : "Your words stay on this computer."),
      ...(m.key ? [h("button", { type: "button", className: "link", onclick: () => { tell("", true); $key()?.focus(); } }, "Use another key")] : []));
    const again = async (req) => { try { await load(req); fill(); tell(); select.focus(); } catch (e) { tell(e.message, other); } };
    if (!other && (!m.key || !/key/.test(m.lacks))) return hint.replaceChildren(line(m.lacks), h("button", { type: "button", onclick: () => again({ op: "models" }) }, "Check again"));
    const key = h("input", { type: "password", id: "readerKey", autocomplete: "off", spellcheck: false, onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); use(); } } });
    const use = () => again({ op: "key", model: m.id, key: key.value });
    hint.replaceChildren(h("label", { htmlFor: "readerKey" }, "API key"), h("div", { className: "key" }, key, h("button", { type: "button", onclick: use }, "Use it")),
      bad ? line(bad, true) : line("Stays in the program on this computer until you stop it. It isn’t saved."));
  }
}

function there(h, goal) {
  const a = h("a", { href: "http://127.0.0.1:8787/", onclick: () => { a.href = `http://127.0.0.1:8787/#goal=${encodeURIComponent(goal())}`; } }, "open this page there");
  return a;
}

function hosted(h, goal) {
  return h("details", { className: "plan" }, h("summary", {}, "Use your Claude or ChatGPT plan"),
    h("p", {}, "Your plan works where you are signed in: in Claude Code or Codex on your own computer. Run Bonkbuild there. It needs ", h("a", { href: "https://docs.astral.sh/uv/", target: "_blank", rel: "noopener noreferrer" }, "uv"), "."),
    h("pre", {}, RUN),
    h("p", {}, "Then ", there(h, goal), " and choose who reads your goal. An API key, such as one from DeepSeek, and models in Ollama work there too."));
}

/** The model that can search the web, when there is one here. */
export const searcher = () => models.find((m) => m.web && !m.lacks);

/** For what nobody has drawn yet: who can draw it. */
export function drawers(h, goal, go) {
  const can = models.filter((m) => m.id && !m.lacks), select = document.getElementById("reader");
  if (reader()) return [h("p", {}, "Say more about what it should do, how big it is and what it may cost, and build it again.")];
  if (!select) return [h("p", {}, "Your Claude or ChatGPT plan can draw it, from real parts, and Bonkbuild checks the sums. That runs on your own computer:"), h("pre", {}, RUN), h("p", { className: "quiet" }, "Then ", there(h, goal), ". Your goal comes along.")];
  if (!can.length) return [h("p", {}, "A language model can draw it. Choose one under “Who reads it”.")];
  return [h("p", {}, "A language model can draw it, from real parts, and Bonkbuild checks the sums. That takes 10 to 30 minutes:"),
    ...can.slice(0, 3).map((m) => h("button", { type: "button", onclick: () => { select.value = m.id; select.dispatchEvent(new Event("change")); go(); } }, `Draw it with ${m.label.split(",")[0]}`))];
}

/** The little Markdown a model writes, as elements. Everything else stays text. */
export function prose(h, text) {
  const inline = (t) => t.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((x) => (/^\*\*/.test(x) ? h("b", {}, x.slice(2, -2)) : /^`/.test(x) ? h("code", {}, x.slice(1, -1)) : x));
  const out = [];
  let list = null;
  for (const line of text.split("\n").map((x) => x.trim())) {
    const item = line.match(/^(?:[-*]|\d+[.)])\s+(.*)/), head = line.match(/^#+\s+(.*)/);
    if (!line) continue;
    if (item) { if (!list) out.push(list = h("ul", {})); list.append(h("li", {}, inline(item[1]))); continue; }
    list = null; out.push(h(head ? "h3" : "p", {}, inline(head?.[1] ?? line)));
  }
  return out;
}
