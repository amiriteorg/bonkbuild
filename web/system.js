/** The form for a system: what it must do, what happens by itself, and parts of your own. It only edits the request, the engine judges it. */

const CONNECTS = [["on_off", "Gets switched on and off"], ["motor", "A motor that turns both ways"], ["power", "Only needs power, always on"], ["output", "Listens to an on/off signal"], ["input", "Gives an on/off signal"],
  ["pwm", "Listens to a dimming signal"], ["analog", "Gives a voltage from 0 to 3.3 V"], ["i2c", "I2C"], ["uart", "Serial"], ["spi", "SPI"]];
const slug = (n) => n.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40).replace(/_+$/, "") || "part";
const clock = (v) => `${String(Math.floor(v ?? 8)).padStart(2, "0")}:${String(Math.round(((v ?? 8) % 1) * 60)).padStart(2, "0")}`;

export function editor(h, s, change, cat, say) {
  const all = Object.fromEntries([...cat.does, ...cat.timers].map((d) => [d.id, d])), own = Object.fromEntries(s.own_parts.map((o) => [`own:${slug(o.name)}`, o]));
  let wanted = null; // what the part of your own stands in for
  const name = (k) => own[k]?.name ?? all[k]?.label ?? k, have = s.functions.map((f) => f.does);
  const hears = (k) => (own[k] ? ["input", "analog"].includes(own[k].connects) : all[k] && (all[k].on_off || all[k].usual != null)), acts = (k) => (own[k] ? ["on_off", "motor", "output", "pwm"].includes(own[k].connects) : all[k]?.can_do);
  const numeric = (k) => (own[k] ? own[k].connects === "analog" : !all[k]?.on_off), opt = (list, now) => list.map(([k, t]) => h("option", { value: k, selected: k === now }, t));
  const number = (props, set) => h("input", { type: "number", step: "any", inputMode: "decimal", ...props, onchange: (e) => e.target.validity.valid && set(Number.isNaN(e.target.valueAsNumber) ? null : e.target.valueAsNumber) });
  const withUnit = (unit, input) => h("div", { className: "unit" }, input, h("span", {}, unit));

  const forget = (x, k) => { x.functions = x.functions.filter((f) => f.does !== k); x.rules = x.rules.filter((r) => r.when !== k && r.then !== k); for (const r of x.rules) r.also = (r.also ?? []).filter((a) => a.when !== k); x.own_parts = x.own_parts.filter((o) => `own:${slug(o.name)}` !== k); };
  const row = (f, i) => h("li", {},
    h("div", { className: "does" }, h("span", {}, name(f.does)),
      number({ min: 1, max: 64, step: 1, value: f.qty, "aria-label": `How many: ${name(f.does)}` }, (n) => change((x) => { x.functions[i].qty = n || 1; })),
      h("button", { type: "button", className: "link", "aria-label": `Remove ${name(f.does)}`, onclick: () => change((x) => forget(x, f.does)) }, "Remove")),
    (all[f.does]?.needs ?? []).map((n) => h("div", { className: "field need" }, h("label", { htmlFor: `need-${i}-${n.id}` }, n.label),
      withUnit(n.unit, number({ id: `need-${i}-${n.id}`, min: 0, value: f.needs[n.id] ?? "", placeholder: "any" }, (v) => change((x) => { if (v > 0) x.functions[i].needs[n.id] = v; else delete x.functions[i].needs[n.id]; }))))));
  const lack = (n) => h("li", { className: "lack" }, h("p", {}, n, h("span", {}, "Not in our parts list")),
    h("button", { type: "button", className: "link", "aria-label": `Add your own part: ${n}`, onclick: () => { wanted = n; form.open = true; mine.name.value = n.replace(/^an? /i, "").replace(/^./, (a) => a.toUpperCase()); mine.name.focus(); } }, "Add your own"),
    h("button", { type: "button", className: "link", "aria-label": `Do without: ${n}`, onclick: () => change((x) => { x.missing = x.missing.filter((m) => m !== n); }) }, "Remove"));
  const free = Object.entries(cat.groups).map(([g, t]) => [t, cat.does.filter((d) => d.group === g && !have.includes(d.id))]).filter(([, l]) => l.length);
  const add = h("select", { id: "add-does", "aria-label": "Add something it must do", onchange: (e) => { const k = e.target.value; if (k) change((x) => { x.functions.push({ does: k, qty: 1, needs: {} }); }); } },
    h("option", { value: "" }, "Add something it must do"), free.map(([t, l]) => h("optgroup", { label: t }, l.map((d) => h("option", { value: d.id }, d.label)))));

  const sources = [...have.filter(hears).map((k) => [k, name(k)]), ...cat.timers.map((t) => [t.id, t.label])], targets = have.filter(acts).map((k) => [k, name(k)]);
  const start = (when, then) => ({ when, then, is: all[when]?.on_off || own[when]?.connects === "input" || when === "clock" || when === "every" ? "on" : all[when]?.dial && all[then]?.follows ? "sets" : ["soil", "light", "distance"].includes(when) ? "below" : "above",
    value: when === "clock" ? 8 : numeric(when) ? all[when]?.usual ?? 1.5 : null, seconds: when === "clock" || when === "every" || !numeric(when) || then === "pump" ? 5 : null });
  const facts = [...have.filter(hears).map((k) => [k, name(k)]), ["clock", "Time of day"]];
  const fact = (k) => (k === "clock" ? { when: k, is: "on", value: 22, until: 6 } : numeric(k) ? { when: k, is: ["soil", "light", "distance"].includes(k) ? "below" : "above", value: all[k]?.usual ?? 1.5, until: null } : { when: k, is: "on", value: null, until: null });
  const time = (value, label, set) => h("input", { type: "time", value: clock(value % 24), "aria-label": label, onchange: (e) => { const [a, b] = e.target.value.split(":").map(Number); if (Number.isFinite(a)) set(a + b / 60); } });
  const also = (a, i, n) => {
    const set = (edit) => change((x) => edit(x.rules[i].also[n]));
    return [h("span", {}, "if"), h("select", { className: "all", "aria-label": `Rule ${i + 1}: only if`, onchange: (e) => change((x) => { x.rules[i].also[n] = fact(e.target.value); }) }, opt(facts, a.when)),
      h("span", {}, a.when === "clock" ? "from" : ""),
      a.when === "clock" ? [time(a.value ?? 22, "From", (v) => set((y) => { y.value = v; })), time(a.until ?? 6, "Until", (v) => set((y) => { y.until = v; }))]
        : numeric(a.when) ? [h("select", { "aria-label": "Compare", onchange: (e) => set((y) => { y.is = e.target.value; }) }, opt([["above", "is above"], ["below", "is below"]], a.is)),
          withUnit(own[a.when] ? "V" : all[a.when]?.unit ?? "", number({ value: a.value ?? "", required: true, "aria-label": "Limit" }, (v) => v != null && set((y) => { y.value = v; })))]
          : h("select", { className: "all", "aria-label": "Yes or no", onchange: (e) => set((y) => { y.is = e.target.value; }) }, opt([["on", "yes"], ["off", "no"]], a.is)),
      h("button", { type: "button", className: "link", "aria-label": `Rule ${i + 1}: remove this condition`, onclick: () => change((x) => { x.rules[i].also.splice(n, 1); }) }, "Remove this condition")];
  };
  const rule = (r, i) => {
    const set = (edit) => change((x) => edit(x.rules[i])), dial = all[r.when]?.dial && all[r.then]?.follows, timer = r.when === "clock" || r.when === "every";
    const words = r.when === "clock" ? h("input", { type: "time", value: clock(r.value), "aria-label": "At", onchange: (e) => { const [a, b] = e.target.value.split(":").map(Number); if (Number.isFinite(a)) set((y) => { y.value = a + b / 60; }); } })
      : r.when === "every" ? withUnit("min", number({ min: 1, value: r.value ?? 60, "aria-label": "Every how many minutes" }, (v) => set((y) => { y.value = v || 60; })))
      : numeric(r.when) && [h("select", { "aria-label": "Compare", onchange: (e) => set((y) => { y.is = e.target.value; y.value = e.target.value === "sets" ? null : y.value ?? all[y.when]?.usual ?? 1; if (e.target.value === "sets") { y.seconds = null; y.also = []; } }) }, opt([["above", "is above"], ["below", "is below"], ...(dial ? [["sets", "turns up and down"]] : [])], r.is)),
        r.is !== "sets" && withUnit(own[r.when] ? "V" : all[r.when]?.unit ?? "", number({ value: r.value ?? "", required: true, "aria-label": "Limit" }, (v) => v != null && set((y) => { y.value = v; })))];
    return h("li", { className: "rule" }, h("span", {}, "When"), h("select", { className: "all", "aria-label": "When", onchange: (e) => change((x) => { x.rules[i] = { ...start(e.target.value, r.then), also: r.also ?? [] }; if (x.rules[i].is === "sets") x.rules[i].also = []; }) }, opt(sources, r.when)), words && h("span", {}, r.when === "clock" ? "at" : r.when === "every" ? "each" : ""), words,
      h("span", {}, "then"), h("select", { className: r.is === "sets" ? "all" : "", "aria-label": "Then", onchange: (e) => set((y) => { Object.assign(y, start(y.when, e.target.value), { value: y.value }); }) }, opt(targets, r.then)),
      r.is !== "sets" && withUnit("s", number({ min: 1, value: r.seconds ?? "", placeholder: timer ? "3" : numeric(r.when) ? "while so" : "3", "aria-label": "For how many seconds. Empty means as long as it stays that way" }, (v) => set((y) => { y.seconds = v || null; }))),
      (r.also ?? []).flatMap((a, n) => also(a, i, n).flat()),
      h("div", { className: "ends" }, r.is !== "sets" && (r.also ?? []).length < 3 && h("button", { type: "button", className: "link", onclick: () => change((x) => { const y = x.rules[i], used = [y.when, ...(y.also ?? []).map((a) => a.when)]; y.also = [...(y.also ?? []), fact((facts.find(([k]) => !used.includes(k)) ?? facts.at(-1))[0])]; }) }, "Add a condition"),
        h("button", { type: "button", className: "link", "aria-label": `Remove rule ${i + 1}`, onclick: () => change((x) => { x.rules.splice(i, 1); }) }, "Remove rule")));
  };

  const mine = {}, own1 = (id, label, props, unit) => { mine[id] = h("input", { id: `own-${id}`, ...props }); return h("div", { className: "field" }, h("label", { htmlFor: `own-${id}` }, label), unit ? withUnit(unit, mine[id]) : mine[id]); };
  const num = (value, max, min = 0) => ({ type: "number", step: "any", min, max, value, required: true, inputMode: "decimal" });
  const way = h("select", { id: "own-connects", onchange: () => { at.hidden = way.value !== "i2c"; } }, opt(CONNECTS, "on_off"));
  const wide = [own1("name", "Name", { type: "text", maxLength: 80, required: true, placeholder: "24 V pump" }), h("div", { className: "field wide" }, h("label", { htmlFor: "own-connects" }, "How it connects"), way)];
  const at = own1("address", "I2C address", { type: "text", pattern: "(0x)?[0-7]?[0-9a-fA-F]", placeholder: "0x3C" }); at.hidden = true;
  const form = h("details", { className: "own" }, h("summary", {}, "Add a part of your own"),
    h("p", { className: "quiet" }, "For anything our list lacks. Copy the numbers from its data sheet: we check the circuit with exactly those."), wide, at,
    own1("v_min", "Works from", num(5, 60, 0.1), "V"), own1("v_max", "up to", num(5, 60, 0.1), "V"), own1("ma", "Draws at most", num(100, 50000), "mA"),
    own1("l", "Long", num(30, 2000, 1), "mm"), own1("w", "Wide", num(20, 2000, 1), "mm"), own1("hh", "High", num(10, 2000, 1), "mm"),
    own1("price", "Price", num(0, 100000), "$"), own1("url", "Link", { type: "url", placeholder: "optional" }), h("label", { className: "tick" }, mine.outside = h("input", { type: "checkbox" }), "Sits outside the case"),
    h("button", { type: "button", onclick: () => {
      const v = (k) => mine[k].valueAsNumber;
      for (const e of Object.values(mine)) if (!e.closest("[hidden]") && !e.reportValidity()) return;
      const o = { name: mine.name.value.trim(), url: mine.url.value || null, price_usd: v("price"), mass_g: 0, size_mm: [v("l"), v("w"), v("hh")], v_min: v("v_min"), v_max: v("v_max"), ma: v("ma"), connects: way.value,
        address: way.value === "i2c" && mine.address.value ? parseInt(mine.address.value, 16) : null, outside: mine.outside.checked };
      if (!o.name) return mine.name.focus();
      if (o.v_max < o.v_min) return say("The highest voltage is below the lowest.", true);
      const k = `own:${slug(o.name)}`;
      if (own[k]) return say("You already have a part with that name.", true);
      change((x) => { x.missing = x.missing.filter((m) => m !== wanted); x.own_parts.push(o); x.functions.push({ does: k, qty: 1, needs: {} }); });
    } }, "Add it"));

  return [
    h("fieldset", {}, h("legend", {}, "What it does"), h("ul", { className: "list" }, s.functions.map(row), s.missing.map(lack)), s.functions.length < 64 && add),
    h("fieldset", {}, h("legend", {}, "What happens by itself"), h("ul", { className: "list" }, s.rules.map(rule)),
      targets.length ? h("button", { type: "button", onclick: () => change((x) => { x.rules.push(start(sources[0][0], targets[0][0])); }) }, "Add a rule") : h("p", { className: "quiet" }, "Rules need something that can act: a pump, a light, a motor, a sound.")),
    h("fieldset", {}, form),
  ];
}
