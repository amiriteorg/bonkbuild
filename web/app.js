import { design } from "./design.js";
import { call, warm } from "./engine.js";
import { library, usd } from "./library.js";
import { drawers, prose, reader, readers } from "./reader.js";
import { editor } from "./system.js";
import * as thing from "./thing.js";

const $ = (id) => document.getElementById(id);
/** Build DOM from strings as text, never as HTML: part names and quotes come from contributors and shops. */
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list" && k !== "for") e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter((x) => x != null && x !== false));
  return e;
}
const money = (v) => (v == null ? "?" : `$${v < 100 ? v.toFixed(2) : Math.round(v).toLocaleString("en-US")}`);
const web = (u) => (/^https?:\/\//.test(u) ? u : "#");

let state = { goal: "", spec: null, builds: [], at: 0, files: null, out: [], edited: false }, view = null, turn = 0, step = -1, playing = 0;

// ------------------------------------------------------------------ asking the engine

function say(text, bad = false) { $("status").textContent = text; $("status").classList.toggle("bad", bad); }
function busy(on) { document.body.classList.toggle("busy", on); $("go").disabled = on; }

/** `keep` leaves the address alone: when it is the address that asked. */
async function solve(req, keep = false) {
  const mine = ++turn;
  busy(true); view?.think(); say("Working it out");
  try {
    const r = await call({ op: "solve", exclude: state.out, ...req }, say);
    if (mine !== turn) return true;
    Object.assign(state, { spec: r.spec, builds: r.builds, at: 0, files: null });
    const to = keep ? location.hash : await address(); if (mine !== turn) return true;
    if (to !== location.hash) history.pushState(null, "", to);
    render(); shop(r.sold ? req.goal : "", mine); bonk(); say(r.builds[0].searched ? `Compared ${r.builds[0].searched.toLocaleString("en-US")} machine${r.builds[0].searched > 1 ? "s" : ""}` : "");
    busy(false); // the files can follow, the next goal needn't wait for them
    await loadFiles(mine); return true;
  } catch (e) { if (mine === turn) { say(e.message, true); view?.relax(); } return false; } finally { if (mine === turn) busy(false); }
}

async function loadFiles(mine = turn) {
  const b = state.builds[state.at];
  if (!b.key.length) { state.files = {}; return renderFiles(); }
  const r = await call({ op: "files", spec: state.spec, key: b.key });
  if (mine === turn && b === state.builds[state.at]) { state.files = r.files; renderFiles(); }
}

function change(edit) { const s = structuredClone(state.spec); edit(s); s.assumptions_made = state.spec.assumptions_made; state.edited = true; return solve({ spec: s }); }

// The address holds the whole request, so a link opens the same machine and Back undoes a change. It never leaves the browser: servers don't see what follows a #.
/** Through a (de)compressor, up to `most` bytes, so that a small link can't grow without end. */
async function squeeze(bytes, by, most = 3e6) {
  const from = new Blob([bytes]).stream().pipeThrough(by).getReader(), all = []; let n = 0;
  for (let r; !(r = await from.read()).done; all.push(r.value)) if ((n += r.value.length) > most) { from.cancel(); throw new Error("too big"); }
  return new Uint8Array(await new Blob(all).arrayBuffer());
}
const bin = (u) => { let s = ""; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); return s; };
const letters = (u) => btoa(bin(u)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, ""), bytes = (t) => Uint8Array.from(atob(t.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
async function address() {
  if (!state.edited) return `#goal=${encodeURIComponent(state.goal)}`;
  const all = new TextEncoder().encode(JSON.stringify({ g: state.goal, s: state.spec, o: state.out }));
  return all.length < 3000 ? `#m=${letters(all)}` : `#z=${letters(await squeeze(all, new CompressionStream("deflate-raw")))}`; // something drawn new comes with every shape and its program
}
const OURS = /^#(goal|m|z)=(.+)/;
/** Shows what a link asks for. False when it can't. */
async function open(hash) {
  try {
    const [, kind, x] = hash.match(OURS);
    if (kind === "goal") { ask(decodeURIComponent(x).slice(0, 2000), true); return true; }
    const raw = bytes(x.slice(0, 400000)), { g, s, o } = JSON.parse(new TextDecoder().decode(kind === "z" ? await squeeze(raw, new DecompressionStream("deflate-raw")) : raw));
    if (!s) return false;
    Object.assign(state, { goal: String(g).slice(0, 2000), out: [o ?? []].flat().map(String).slice(0, 50), edited: true }); $("goal").value = state.goal;
    return await solve({ spec: s }, true);
  } catch { return false; }
}

// --------------------------------------------------------------------------- the request

const LIMITS = [
  ["max_budget_usd", "Cost up to", "$", null], ["max_footprint_mm", "Size up to", "mm", null], ["max_mass_g", "Weight up to", "g", null], ["min_flight_time_min", "Runs at least", "min", "moves"],
  ["min_thrust_to_weight", "Thrust to weight", "×", "multirotor"], ["payload_mass_g", "Carries", "g", "moves"], ["min_speed_mps", "Drives at least", "m/s", "rover"],
  ["max_slope_deg", "Climbs", "°", "rover"], ["min_reach_mm", "Reaches", "mm", "manipulator"],
];
const SENSES = [["optical_flow", "Optical flow"], ["tof", "Range sensor"], ["gps", "GPS"], ["lidar", "Lidar"], ["mocap", "Motion capture"]];
const RADIOS = [["esp_now", "ESP-NOW"], ["wifi", "Wi-Fi"], ["elrs", "RC remote"], ["mavlink", "MAVLink"], ["ros2_dds", "ROS 2"]];

let words = null, ready = null; // what a system can do and which things are drawn already, asked for once
async function renderSpec() {
  const s = state.spec, c = s.constraints, v = s.vehicle_type, flies = v === "multirotor", free = v === "system", made = v === "object", b = state.builds[state.at];
  if (made && !ready) { try { ready = (await call({ op: "things" }, () => {})).things; } catch (e) { return say(e.message, true); } if (s !== state.spec) return; }
  if (free && !words) { try { words = await call({ op: "functions" }, () => {}); } catch (e) { return say(e.message, true); } if (s !== state.spec) return; }
  const pick = (id, label, value, options, set) => h("div", { className: "field" }, h("label", { htmlFor: id }, label),
    h("select", { id, onchange: (e) => change((x) => set(x, e.target.value)) }, options.map(([k, t]) => h("option", { value: k, selected: k === value }, t))));
  const tick = (label, on, set) => h("label", { className: "tick" }, h("input", { type: "checkbox", checked: on, onchange: (e) => change((x) => set(x, e.target.checked)) }), label);
  const many = (name, list) => h("div", { className: "ticks" }, list.map(([k, t]) => tick(t, c[name].includes(k), (x, on) => { const a = x.constraints[name].filter((y) => y !== k); x.constraints[name] = on ? [...a, k] : a; })));
  const limit = ([k, label, unit, only]) => (!only || only === v || (only === "moves" && !free && !made)) && h("div", { className: "field" }, h("label", { htmlFor: k }, label), h("div", { className: "unit" },
    h("input", { id: k, type: "number", min: k === "min_thrust_to_weight" ? 1 : 0, step: "any", inputMode: "decimal", placeholder: "any", value: c[k] || "",
      onchange: (e) => { const n = e.target.valueAsNumber; if (e.target.validity.valid) change((x) => { x.constraints[k] = n > 0 ? n : k === "payload_mass_g" ? 0 : k === "min_thrust_to_weight" ? 1 : null; }); } }), h("span", {}, unit)));
  const day = (id, label, value, scale, unit, set) => h("div", { className: "field" }, h("label", { htmlFor: id }, label), h("div", { className: "unit" }, h("input", { id, type: "number", min: 0, step: "any", inputMode: "decimal", placeholder: "any", value: value ? +value.toFixed(2) : "",
    onchange: (e) => e.target.validity.valid && change((x) => set(x, e.target.valueAsNumber > 0 ? e.target.valueAsNumber * scale : null)) }), h("span", {}, unit)));
  $("spec").replaceChildren(...[
    h("fieldset", {},
      pick("vehicle", "Kind", v, [["multirotor", "Quadcopter"], ["rover", "Rover"], ["fixed_wing", "Plane"], ["manipulator", "Robot arm"], ["system", "Electronics"], ["object", "Object"]], (x, y) => { x.beyond = null; x.missing = []; if (y === "object") x.object ??= { ready: "box", own: {} }; if (free || made || y === "system" || y === "object") { x.constraints = {}; x.mission_tags = []; } x.vehicle_type = y; }),
      ...(made ? [...thing.editor(h, s, b, change, ready), b?.thing?.saves && pick("best", "What you leave open", s.optimize, [["balanced", "Usual sizes"], ["cost", "Cheapest"], ["light", "Lightest"]], (x, y) => { x.optimize = y; })] : [
      pick("place", "Where", s.environment, [["indoor", "Indoors"], ["outdoor", "Outdoors"], ["mixed", "Both"]], (x, y) => { x.environment = y; }),
      pick("best", "Best means", s.optimize, [["balanced", "Balanced"], ["cost", "Cheapest"], ["endurance", "Runs longest"], ["light", "Lightest"]], (x, y) => { x.optimize = y; })]),
      h("div", { className: "field" }, h("label", { htmlFor: "fleet" }, "How many"), h("input", { id: "fleet", type: "number", min: 1, max: 500, value: s.fleet_size, onchange: (e) => e.target.validity.valid && change((x) => { x.fleet_size = e.target.valueAsNumber || 1; }) }))),
    ...(free ? editor(h, s, change, words, say) : []),
    free && h("fieldset", {}, h("legend", {}, "Power"), pick("power", "Runs on", s.power, [["any", "Either"], ["battery", "A battery"], ["plug", "A plug"], ["solar", "The sun"]], (x, y) => { x.power = y; }),
      day("report", "Reports every", s.report_every_min, 1, "min", (x, n) => { x.report_every_min = n; }), day("lasts", "Lasts at least", c.min_flight_time_min && c.min_flight_time_min / 1440, 1440, "days", (x, n) => { x.constraints.min_flight_time_min = n; })),
    h("fieldset", {}, h("legend", {}, "Limits"), LIMITS.map(limit)),
    v !== "manipulator" && !free && !made && h("fieldset", {}, h("legend", {}, "Must have"),
      flies && tick("Prop guards", c.prop_guards_required, (x, on) => { x.constraints.prop_guards_required = on; }),
      flies && tick("Holds position by itself", c.position_hold, (x, on) => { x.constraints.position_hold = on; }),
      tick("One radio network for the swarm", s.mission_tags.includes("swarm"), (x, on) => { x.mission_tags = x.mission_tags.filter((t) => t !== "swarm").concat(on ? ["swarm"] : []); })),
    flies && h("fieldset", {}, h("legend", {}, "In your workshop"), tick("A 3D printer, to print the frame", c.can_print, (x, on) => { x.constraints.can_print = on; })),
    v !== "manipulator" && !free && !made && h("fieldset", {}, h("legend", {}, "Senses"), many("localization", SENSES)),
    v !== "manipulator" && !free && !made && h("fieldset", {}, h("legend", {}, "Talks over"), many("comms_protocol", RADIOS)),
    s.assumptions_made.length > 0 && h("div", {}, h("h2", {}, "What we assumed"), h("ul", { className: "said" }, s.assumptions_made.map((t) => h("li", {}, t)))),
    s.clarifying_questions.length > 0 && h("div", {}, h("h2", {}, "Worth answering"), h("ul", { className: "said" }, s.clarifying_questions.map((t) => h("li", {}, t)))),
  ].filter(Boolean));
}
$("spec").addEventListener("submit", (e) => e.preventDefault());

// ---------------------------------------------------------------------------- the answer

const WHY = { budget: "it costs too much", time: "it runs too short", footprint: "it is too big", mass: "it is too heavy", twr: "it is too weak", payload: "it can't carry that", torque: "it can't lift that", tow: "it is too heavy",
  speed: "it is too slow", slope: "it can't climb that", reach: "it can't reach that far", guards: "no sure prop guards", position_hold: "it can't hold position", drive: "it has the wrong drive", made_frame: "you would have to print its frame" };
const MARK = { PASS: "OK", WARN: "Check", FAIL: "Fails", UNKNOWN: "Not known" };
const FIRMWARE = { ardupilot: "ArduPilot", px4: "PX4", betaflight: "Betaflight", inav: "INAV", crazyflie: "Crazyflie firmware", stampfly: "StampFly firmware", arduino: "Arduino", micro_ros: "micro-ROS", lerobot: "LeRobot", esphome: "ESPHome" };

const soft = (t) => (/^[A-Z][A-Z0-9]/.test(t) ? t : t[0].toLowerCase() + t.slice(1));
const span = (v) => (v >= 2880 ? `${Math.round(v / 1440)} days` : v > 180 ? `${(v / 60).toFixed(1)} h` : `${Math.round(v)} min`);

function render() {
  const b = state.builds[state.at], p = b.physics;
  renderSpec(); changeable();
  const bad = b.checks.filter((x) => x.requirement && (x.status === "FAIL" || x.status === "UNKNOWN"));
  const watch = b.checks.filter((x) => x.status === "WARN").length;
  const { beyond, unread = [] } = state.spec, t = b.thing, some = b.bom.length || t;
  $("verdict").textContent = t ? thing.headline(b, listed) : beyond ? `Nobody has drawn ${beyond} yet` : b.status === "FEASIBLE" ? `This can be built${state.spec.missing.length ? `, but without ${listed(state.spec.missing.map(soft))}` : ""}` : b.bom.length ? `Not quite: ${listed(bad.map((x) => WHY[x.id] ?? (x.id.startsWith("need_") ? `${soft(x.label)} isn’t enough` : `no ${soft(x.label)}`)))}` : b.summary;
  const look = b.status === "FEASIBLE" && watch ? h("button", { type: "button", className: "link", onclick: () => show("checks") }, `${watch} ${watch > 1 ? "things" : "thing"} to ${t ? "look at" : "check while building"}`) : "";
  $("machine").replaceChildren(...(t ? [h("b", {}, b.name), ". ", ...bad.length || b.status !== "FEASIBLE" ? [thing.wrong(b), " "] : [], t.open.length ? h("button", { type: "button", className: "link", onclick: () => show("checks") }, `${t.open.length} open question${t.open.length > 1 ? "s" : ""}`) : "", look, h("button", { type: "button", className: "link", onclick: (e) => copy(e.target) }, "Copy link")].filter(Boolean) : b.bom.length ? [beyond ? "Only this part of it: " : "", h("b", {}, b.name), b.status === "FEASIBLE" ? ". " : ` comes closest. ${bad.map((x) => x.detail).join(" ")} `,
    look,
    h("button", { type: "button", className: "link", onclick: (e) => copy(e.target) }, "Copy link")].filter(Boolean) : []), ...(unread.length ? [h("span", { className: "unread" }, `Not used from what you wrote: ${unread.join(", ")}.`)] : []));
  $("tab-checks").textContent = b.checks.length && watch + bad.length ? `Checks ${watch + bad.length}` : "Checks"; $("tab-others").hidden = state.builds.length < 2; $("bench").hidden = !b.key.length; $("result").classList.toggle("none", !b.key.length); $("tab-design").hidden = b.vehicle_type === "system" || b.vehicle_type === "object"; $("tab-wiring").textContent = t ? "Drawing" : "Wiring"; $("tab-reasons").hidden = !thing.reasoned(t); $("reasonsBody").replaceChildren(...(thing.reasoned(t) ? thing.reasons(h, b) : [])); $("tab-parts").textContent = t ? "Pieces" : "Parts"; $("tab-build").textContent = t?.plan.length ? "Plan" : "Build";
  if (document.querySelector("[role=tab][aria-selected=true]").hidden) show("parts");
  document.title = some ? `${b.name}. Bonkbuild` : "Bonkbuild"; step = -1; stop();
  $("fixes").replaceChildren(...(b.relaxations.length ? [h("p", {}, "Change one of these and it works:"), ...b.relaxations.map((r) => h("button", { type: "button", title: r.build_name, onclick: () => change((s) => { for (const [k, v] of Object.entries(r.changes)) (k in s.constraints ? s.constraints : s)[k] = v; }) }, r.text))] : t || !(beyond || !some && !state.spec.functions.length) ? [] : lost(beyond)));
  numbers(p, new Set(bad.map((x) => x.requirement)));
  renderParts(b); renderChecks(b); renderOthers(); renderFiles(); address().then((a) => { state.link = a; }); // ready before anybody asks for it
  state.drawn = draw(b);
  design($("designBody"), h, { spec: state.spec, build: b, onDone: (d) => { if (b !== state.builds[state.at]) return; numbers(d?.physics ?? p, new Set()); state.drawn = draw(b, d); } }).catch((e) => $("designBody").replaceChildren(h("p", { className: "quiet" }, e.message)));
}

/** A ball bearing or a water pump is for sale. Then nobody has to make it. */
async function shop(goal, mine) {
  $("sold").replaceChildren();
  const { items = [] } = goal ? await call({ op: "buy", q: goal }, () => {}).catch(() => ({})) : {};
  if (mine !== turn || !items.length) return;
  const made = state.builds[state.at].key.length; if (!made) { $("verdict").textContent = "You can buy this"; $("machine").replaceChildren(); }
  $("sold").replaceChildren(h("p", {}, made ? "You can also buy one:" : "From the parts list:"), ...items.map((x) => h("a", { className: "button", href: x.url, target: "_blank", rel: "noopener noreferrer" }, `${x.name} `, h("span", {}, usd(x.usd)))), h("button", { type: "button", className: "link", onclick: () => browse(goal) }, "See more"));
}
/** Nobody has drawn it: a language model can, and there is something to start from. */
function lost(beyond) {
  const help = drawers(h, () => $("goal").value.trim(), () => $("goalForm").requestSubmit());
  if (beyond) return help;
  const some = ["Bookshelf", "Box with a lid", "Phone", "Pair of gears", "Plant pot with a saucer", "Stool", "Wall hook"];
  call({ op: "things" }, () => {}).then(({ things }) => { ready = things; const row = $("fixes").querySelector("span"); row?.replaceChildren(...things.filter((x) => some.includes(x.name)).map((x) => h("button", { type: "button", onclick: () => { state.edited = true; solve({ spec: { vehicle_type: "object", object: { ready: x.id } } }); } }, x.name))); }).catch(() => {});
  return [...help, h("p", {}, "Or start from something that is drawn already:"), h("span", { className: "row" })];
}

function numbers(p, miss) {
  const c = state.spec.constraints;
  if (state.spec.vehicle_type === "object") return $("numbers").replaceChildren(...(p.auw_g ? thing.numbers(p, state.builds[state.at]?.summary.includes("at least $")) : []).map(([k, v, r]) => h("div", { className: miss.has(r) ? "miss" : "" }, h("dt", {}, k), h("dd", {}, v))));
  const n = [["cost_usd", "Each", (v) => money(v), "max_budget_usd"], ["time_min", { rover: "Driving", system: "On one charge" }[state.spec.vehicle_type] ?? "In the air", span, "min_flight_time_min"],
    ["auw_g", "Weight", (v) => `${Math.round(v)} g`, "max_mass_g"], ["footprint_mm", "Across", (v) => `${Math.round(v)} mm`, "max_footprint_mm"], ["twr", "Thrust to weight", (v) => `${v.toFixed(1)}×`, "min_thrust_to_weight"],
    ["speed_mps", "Speed", (v) => `${v.toFixed(v < 3 ? 2 : 0)} m/s`, "min_speed_mps"], ["max_slope_deg", "Climbs", (v) => `${v}°`, "max_slope_deg"], ["reach_mm", "Reach", (v) => `${v} mm`, "min_reach_mm"],
    ["payload_full_reach_g", "At full stretch", (v) => `${v} g`, "payload_mass_g"], ["payload_half_reach_g", "At half reach", (v) => `${v} g`]];
  $("numbers").replaceChildren(...n.filter(([k]) => p[k]).slice(0, 6).map(([k, t, f, r]) => h("div", { className: miss.has(r) ? "miss" : "" }, h("dt", {}, t + (r && c[r] && r.startsWith("max_b") ? `, limit ${money(c[r])}` : "")), h("dd", {}, f(p[k])))));
}
async function copy(button) { try { await navigator.clipboard.writeText(location.origin + location.pathname + state.link); button.textContent = "Link copied"; } catch { button.textContent = "Copy it from the address bar"; } setTimeout(() => { button.textContent = "Copy link"; }, 2500); }
const listed = (a) => (a.length < 2 ? a[0] ?? "it" : `${a.slice(0, -1).join(", ")} and ${a.at(-1)}`);

/** The 3D view, made the first time it is needed. It keeps clear of the words that lie over it. */
async function studio() {
  if (view) return;
  const { View } = await import("./view3d.js");
  view ??= new View($("view"), { onHover: (x) => { $("hover").hidden = !x; if (x) $("hover").replaceChildren(nameOf(x), x.from ? h("small", {}, x.from) : ""); light(x?.part, false); }, onPick: (x) => { const row = x.part && document.querySelector(`tr[data-part="${CSS.escape(x.part)}"]`); if (!row) return; fold(false); show("parts"); row.scrollIntoView({ block: "center" }); light(x.part); }, labels: [...$("sizes").children] });
  view.measure = $("measure").checked;
  const clear = () => { view.inset = { top: roomy.matches ? $("words").offsetHeight : 0, bottom: $("foot").offsetHeight && $("view").getBoundingClientRect().bottom - $("foot").getBoundingClientRect().top }; if (view.still) view.fit(); else view.size(); };
  clear(); const watch = new ResizeObserver(clear); watch.observe($("words")); watch.observe($("foot")); roomy.addEventListener("change", clear);
}
/** What the dimensions go around: the case of a system, because where its pump lies is up to you, and nothing on an arm, because it moves. Loose wires never count. */
const sized = (b) => (i) => b.vehicle_type !== "manipulator" && i.part !== "wiring" && !b.thing?.pieces.find((p) => p.id === i.part)?.apart && !/\blead\b/.test(i.label) && (b.vehicle_type !== "system" || /^(case|lid)$/.test(i.part));
const size = (mm) => (mm < 1000 ? `${mm} mm` : `${mm / 1000} m`);

/** `made` is a finished design: the same machine with its own board and printed part. */
async function draw(b, made = null) {
  try {
    if (!b.key.length) { await studio(); if (b === state.builds[state.at]) { view.mascot(true); view.clear(); } return; } // nothing to show, so he sits there until there is
    if (!b.model) Object.assign(b, await call({ op: "model", spec: state.spec, key: b.key }));
    const model = made?.model ?? b.model;
    if (b === state.builds[state.at]) renderSteps(b, made);
    await studio();
    if (b === state.builds[state.at] && (await view.show(model, b.status === "FEASIBLE" && !state.spec.beyond, sized(b)))) { $("step").textContent = `Grid ${size(view.step)}`; $("measure").parentNode.hidden = !view.body; view.mascot($("bonk").getAttribute("aria-pressed") === "true"); view.explode($("explode").value / 100); motion(model.moves ?? []); if (step >= 0) go(step); }
  } catch (e) { console.error(e); $("hover").hidden = false; $("hover").textContent = view ? `The 3D model didn’t load: ${e.message}` : "3D needs WebGL, which this browser has turned off."; }
}
/** The row that shows how it moves. Only for things that do. */
function motion(moves) {
  const pick = $("which-move"), way = $("way"), far = $("far"), play = $("go-round"), n = () => +pick.value, stopped = () => { view.play(null); play.textContent = "Play"; };
  $("motion").hidden = !moves.length; if (!moves.length) return;
  pick.replaceChildren(...moves.map((m, i) => h("option", { value: i }, m.label))); pick.hidden = moves.length < 2; $("motion").querySelector("label").textContent = moves.length < 2 ? moves[0].label : "Move"; play.textContent = "Play";
  const told = (x) => { const m = moves[n()], f = x * (m.far.length - 1), a = m.far[Math.floor(f)], v = a + (m.far[Math.ceil(f)] - a) * (f % 1); way.value = x * 1000; far.textContent = `${Math.round(v)}${m.unit}`; }; told(0);
  pick.onchange = () => { stopped(); view.move(null); told(0); };
  way.oninput = () => { stopped(); view.move(n(), way.value / 1000); told(way.value / 1000); };
  view.unmoved = () => { play.textContent = "Play"; told(0); };
  play.onclick = () => { if (view.playing) return stopped(); play.textContent = "Stop"; view.play(n(), told); };
}
const nameOf = (x) => { if (x.bonk) return `Bonk, ${size(x.wide)} wide, for scale`; const p = state.builds[state.at].bom.find((y) => y.part_id === x.part)?.name; return !p || p.toLowerCase().includes(x.label.toLowerCase()) ? p ?? x.label : `${x.label}: ${p}`; };
function light(part, model = true) { document.querySelectorAll("tr[data-part]").forEach((r) => r.classList.toggle("lit", !!part && r.dataset.part === part)); if (model) view?.light(part ?? null); }

function renderParts(b) {
  if (b.thing) return $("partsBody").replaceChildren(...thing.pieces(h, b, light));
  const fleet = state.spec.fleet_size, rows = b.bom.map((x) => {
    const guesses = Object.entries(x.assumed);
    return h("tr", { "data-part": x.part_id, onpointerenter: () => light(x.part_id), onpointerleave: () => light(null), onfocusin: () => light(x.part_id), onfocusout: () => light(null) },
      h("td", {}, h("a", { href: web(x.url), target: "_blank", rel: "noopener noreferrer" }, x.name),
        h("p", { className: "quiet" }, x.shared ? "One for the whole fleet" : [x.qty > 1 && `${x.qty} per machine`, (fleet > 1 || x.pack_qty > 1) && `buy ${x.pack_qty > 1 ? `${x.packs_for_fleet} ${x.packs_for_fleet > 1 ? "packs" : "pack"} of ${x.pack_qty}` : x.packs_for_fleet}`].filter(Boolean).join(", ").replace(/^b/, "B")),
        h("details", {}, h("summary", {}, guesses.length ? `Source, and ${guesses.length} ${guesses.length > 1 ? "numbers" : "number"} we filled in` : "Source"),
          h("p", {}, x.source_method === "yours" ? x.source_quote : x.source_method === "made" ? `${x.source_quote}. The link says how, and what is still untested.` : `“${x.source_quote}”, ${x.source_method === "page" ? "read on the page." : x.source_method === "drawing" ? "read off the maker’s drawing." : "read through a search engine, because the shop blocks automated reading."}`),
          guesses.map(([k, t]) => h("p", {}, `${k.replace("specs.", "").replaceAll("_", " ")}: ${t}`)))),
      h("td", { className: "n" }, money(x.fleet_usd), !x.shared && h("button", { type: "button", className: "link", "aria-label": `Leave out ${x.name}`, onclick: () => { state.out.push(x.part_id); state.edited = true; solve({ spec: state.spec }); } }, "Leave out")));
  });
  $("partsBody").replaceChildren(
    state.out.length ? h("p", { className: "quiet" }, `Left out: ${state.out.join(", ").replaceAll("_", " ")}. `, h("button", { type: "button", className: "leave", onclick: () => { state.out = []; solve({ spec: state.spec }); } }, "Allow all again")) : "",
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Part"), h("th", { className: "n" }, fleet > 1 ? `For all ${fleet}` : "Price"))), h("tbody", {}, rows), h("tfoot", {}, h("tr", {}, h("td", {}, fleet > 1 ? `All ${fleet} machines` : "Total"), h("td", { className: "n" }, money(b.physics.fleet_usd))))),
    h("p", { className: "quiet" }, "Without shipping, tax, a charger or tools. Prices and stock change, so check the shop before you order. Bonkbuild compares every combination of the parts it knows, and it doesn’t know every part there is."));
}

function renderChecks(b) {
  const groups = [["mission", "What you asked for"], ["mechanical", "Fit"], ["electrical", "Electronics"], ["physics", "Physics"]], rank = { FAIL: 0, UNKNOWN: 1, WARN: 2 };
  const row = (x) => h("div", { className: `check ${x.status}` }, h("span", { className: "mark" }, MARK[x.status]), h("b", {}, x.label), h("span", {}, x.detail.split("`").map((t, i) => (i % 2 ? h("code", {}, t) : t))));
  const open = b.checks.filter((x) => x.status !== "PASS").sort((x, y) => rank[x.status] - rank[y.status]), fine = b.checks.filter((x) => x.status === "PASS");
  $("checksBody").replaceChildren(...[explain(b), ...thing.open(h, b), open.length && h("h2", {}, b.status === "FEASIBLE" ? (b.thing ? "Look at these" : "Look at these while building") : "Not solved yet"), ...open.map(row), fine.length && h("h2", {}, `${fine.length} checks passed`),
    ...groups.flatMap(([g, t]) => { const list = fine.filter((x) => x.group === g); return list.length ? [h("h3", {}, t), ...list.map(row)] : []; })].filter(Boolean));
}

/** With a language model at hand: the same facts in plain words. The engine throws the text away if it holds a number the build doesn't. */
function explain(b) {
  const model = reader();
  if (b.words) return h("div", { className: "words" }, prose(h, b.words));
  if (!model || !b.key.length) return null;
  const note = h("p", { className: "status", role: "status" });
  const go = h("button", { type: "button", id: "explain", onclick: async () => {
    go.disabled = true; note.classList.remove("bad"); note.textContent = `${model.label.split(",")[0]} is writing`;
    try { b.words = (await call({ op: "explain", spec: state.spec, key: b.key, model: model.id })).text; if (b === state.builds[state.at]) renderChecks(b); } catch (e) { note.textContent = e.message; note.classList.add("bad"); go.disabled = false; }
  } }, "Explain it in plain words");
  return h("div", { className: "words" }, go, note);
}

let order = [], placed = () => [];
function renderSteps(b, made) {
  const names = Object.fromEntries([...b.bom.map((x) => [x.part_id, x.name]), ...b.made.map((m) => [m.id, m.label]), ...(made?.made ?? []).map((m) => [m.id, m.label])]), name = (id) => names[id] ?? "Drive motors";
  order = made?.steps ?? b.steps;
  // What gets printed or ordered first goes on last, so it counts from the last step that names it.
  const own = new Set([...b.made, ...(made?.made ?? [])].map((m) => m.id)), from = (id) => (own.has(id) ? order.findLastIndex((s) => s.parts.includes(id)) : order.findIndex((s) => s.parts.includes(id))), wired = order.findIndex((s) => s.wires.length);
  const all = [...new Set(order.flatMap((s) => s.parts))]; placed = (i) => [...all.filter((id) => from(id) <= i), ...(wired >= 0 && wired <= i ? ["wiring"] : [])];
  const slot = `built ${b.key.join(" ")}`, done = new Set(recall(slot)), count = h("span", { className: "quiet" });
  const tally = () => { count.textContent = done.size ? `${done.size} of ${order.length} done` : ""; };
  $("buildBody").replaceChildren(...thing.plan(h, b), h("p", { className: "play" }, h("button", { type: "button", id: "play", onclick: () => (playing ? stop() : play()) }, "Play the build"), count),
    h("ol", { className: "steps" }, order.map((s, i) => h("li", { onclick: (e) => { if (!e.target.closest("a, input, label, details")) { stop(); go(i === step ? -1 : i); } } },
      h("button", { type: "button", className: "name", "aria-pressed": "false" }, s.title),
      h("label", { className: "tick" }, h("input", { type: "checkbox", checked: done.has(s.title), onchange: (e) => { done[e.target.checked ? "add" : "delete"](s.title); remember(slot, [...done]); tally(); } }), "Done"),
      h("p", {}, s.text),
      s.wires.length ? h("details", {}, h("summary", {}, s.wires.length > 1 ? `${s.wires.length} wires` : "1 wire"), h("table", {}, h("tbody", {}, s.wires.map((w) => h("tr", {}, h("td", {}, `${name(w.from_part)}, ${w.from_pin}`), h("td", {}, `${name(w.to_part)}, ${w.to_pin}`), h("td", {}, w.note)))))) : ""))));
  tally(); if (step >= order.length) step = -1;
}
function recall(slot) { try { return [JSON.parse(localStorage.getItem(slot) ?? "[]")].flat(); } catch { return []; } }
function remember(slot, x) { try { localStorage.setItem(slot, JSON.stringify(x)); } catch { /* private window */ } }

/** Shows the machine as it is after step `i`. -1: all of it. */
function go(i) {
  step = i; document.querySelectorAll(".steps li").forEach((li, k) => { li.classList.toggle("now", k === i); li.querySelector(".name").setAttribute("aria-pressed", k === i); });
  if (i < 0) return view?.assemble();
  view?.assemble(placed(i), order[i].parts); document.querySelectorAll(".steps li")[i].scrollIntoView({ block: "nearest" });
}
function play() {
  const next = step < 0 || step >= order.length - 1 ? 0 : step + 1; go(next); $("play").textContent = "Stop";
  playing = setInterval(() => { if (step >= order.length - 1) { stop(); go(-1); } else go(step + 1); }, 1700);
}
function stop() { clearInterval(playing); playing = 0; if ($("play")) $("play").textContent = "Play the build"; }

function renderOthers() {
  const now = state.builds[state.at], have = new Set(now.bom.map((x) => x.part_id)), body = new Set(["frame", "platform", "chassis", "airframe", "arm"]);
  const other = (b) => { const n = b.bom.filter((x) => !have.has(x.part_id)); return n.some((x) => body.has(x.category)) ? "A different machine" : n.length ? `With ${listed(n.map((x) => x.name))}` : "Fewer parts"; };
  $("othersBody").replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Machine"), ["Each", "Runs", "Weight"].map((t) => h("th", { className: "n" }, t)))),
    h("tbody", {}, state.builds.map((b, i) => h("tr", { className: i === state.at ? "lit" : "" },
      h("td", {}, h("b", {}, b.name), h("p", { className: "quiet" }, i === state.at ? "In view" : other(b)), i !== state.at && h("button", { type: "button", className: "link", "aria-label": `Show ${b.name}`, onclick: () => { state.at = i; state.files = null; render(); loadFiles().catch((e) => say(e.message, true)); } }, "Show this one")),
      h("td", { className: "n" }, money(b.physics.cost_usd)), h("td", { className: "n" }, b.physics.time_min ? span(b.physics.time_min) : b.vehicle_type === "system" ? "plugged in" : ""), h("td", { className: "n" }, `${Math.round(b.physics.auw_g)} g`))))));
}

const ABOUT = { "report.md": "Everything on this page as text", "bom.csv": "Shopping list for a spreadsheet", "wiring.csv": "Every wire, pin to pin", "wiring.svg": "The wiring drawing", "robot.urdf": "Model for ROS, Gazebo and Bonk", "robot.mjcf.xml": "Model for MuJoCo", "ardupilot.param": "Settings for the flight controller", "pins.h": "Pin numbers for your sketch", "verified_build.json": "All data, for other programs", "firmware.yaml": "The program. Load it with ESPHome, no coding needed", "secrets.example.yaml": "For your Wi-Fi and a password. Save it as secrets.yaml", "case.stl": "The case, for a 3D printer", "lid.stl": "Its lid, already the right way up for printing" };

function save(name, data, type = "text/plain") { const u = URL.createObjectURL(new Blob([data], { type })), a = h("a", { href: u, download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(u), 5000); }

let drawing = null;
function renderFiles() {
  const b = state.builds[state.at], f = state.files;
  if (!f) { $("filesBody").replaceChildren(h("p", { className: "quiet" }, "Writing the files")); $("wiringBody").replaceChildren(h("p", { className: "quiet" }, "Drawing the wiring")); return; }
  $("filesBody").replaceChildren(b.thing && b.status !== "FEASIBLE" ? h("p", { className: "quiet" }, "The files to print, saw or order it come when every check passes.") : "", h("ul", { className: "files" }, Object.keys(f).filter((n) => !n.startsWith("hub_board/") || thing.about(n, true)).map((n) => h("li", {}, h("button", { type: "button", onclick: () => save(n, f[n]) }, n), h("p", {}, (b.thing && thing.about(n)) ?? ABOUT[n] ?? ""))), b.key.length ? h("li", {}, h("button", { type: "button", id: "glb", onclick: async () => { await state.drawn; if (view?.items.length) save("machine.glb", await view.save(), "model/gltf-binary"); } }, "machine.glb"), h("p", {}, "The 3D model, for Blender and most viewers")) : "", b.thing && b.status === "FEASIBLE" && cad(b)), Object.keys(f).length ? h("button", { type: "button", onclick: () => save("bonkbuild.zip", zip(f), "application/zip") }, "Download all") : "");
  if (b.thing) return sheets(f, b);
  if (drawing) URL.revokeObjectURL(drawing);
  drawing = f["wiring.svg"] ? URL.createObjectURL(new Blob([f["wiring.svg"]], { type: "image/svg+xml" })) : null;
  const names = Object.fromEntries(b.bom.map((x) => [x.part_id, x.name])), name = (id) => names[id] ?? "Drive motors";
  $("wiringBody").replaceChildren(b.firmware ? h("p", {}, `Runs ${FIRMWARE[b.firmware] ?? b.firmware}.`) : "", drawing ? h("button", { type: "button", className: "sheet", "aria-label": "Open the wiring drawing in full size", onclick: () => full(drawing, `Wiring of ${b.name}`) }, h("img", { src: drawing, alt: `Wiring of ${b.name}. The table below lists every wire.` }), h("span", {}, "Open full size")) : "",
    b.nets.length ? h("div", { className: "scroll" }, h("h2", {}, `${b.nets.length} connections`), h("table", {}, h("thead", {}, h("tr", {}, ["From", "To"].map((t) => h("th", {}, t)))), h("tbody", {}, b.nets.map((x) => h("tr", {}, h("td", {}, `${name(x.from_part)}, `, h("b", {}, x.from_pin), h("p", { className: "quiet" }, x.net)), h("td", {}, `${name(x.to_part)}, `, h("b", {}, x.to_pin), x.note && h("p", { className: "quiet" }, x.note))))))) : "");
}

/** The STEP file is made when somebody asks for it. The program that makes it doesn't run in a tab. */
function cad(b) {
  const note = h("p", {}, "Every piece with real curves, for CAD programs and workshops"), go = h("button", { type: "button", id: "cad", onclick: async () => {
    go.disabled = true; note.textContent = "Drawing it once more";
    try {
      const r = await call({ op: "step", spec: state.spec, key: b.key }); save("thing.step", r.text, "model/step");
      note.textContent = [r.flat.length && `Flat faces instead of curves: ${r.flat.join("; ")}.`, r.out.length && `Left out, because their shape is too fine: ${r.out.join("; ")}.`].filter(Boolean).join(" ") || "Every piece has real curves.";
    } catch (e) { note.textContent = e.message; } finally { go.disabled = false; }
  } }, "thing.step");
  const row = h("li", {}, go, note); warm().then((mode) => { if (mode !== "native") { go.disabled = true; note.textContent = "For CAD programs and workshops. Only when Bonkbuild runs on your own computer"; } });
  return row;
}

/** The paper drawings of a thing, in place of the wiring. */
let papers = [];
function sheets(f, b) {
  papers.forEach((u) => URL.revokeObjectURL(u)); papers = [];
  $("wiringBody").replaceChildren(...[["drawing.svg", `${b.name} from the front, the side and above, with its sizes`], ["circuit.svg", `The circuit of ${b.name.toLowerCase()}`], ["hub_board/hub_board.svg", `A circuit board that joins the parts of ${b.name.toLowerCase()}`], ["cutting.svg", `How to saw ${b.name.toLowerCase()} out of whole sheets`]].filter(([n]) => f[n]).map(([n, alt]) => { const src = URL.createObjectURL(new Blob([f[n]], { type: "image/svg+xml" })); papers.push(src); return h("button", { type: "button", className: "sheet", "aria-label": `Open in full size: ${alt}`, onclick: () => full(src, alt) }, h("img", { src, alt }), h("span", {}, "Open full size")); }), ...thing.circuit(h, b, f["firmware/src/main.cpp"]));
}

function full(src, alt) {
  const d = h("dialog", { className: "full", "aria-label": alt, onclose: () => d.remove(), onclick: (e) => e.target === d && d.close() }, h("form", { method: "dialog" }, h("button", {}, "Close")), h("div", { className: "scroll", tabIndex: 0 }, h("img", { src, alt })));
  document.body.append(d); d.showModal();
}

/** Uncompressed ZIP, enough for a handful of text files. */
function zip(files) {
  const table = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
  const crc = (d) => { let c = ~0; for (const x of d) c = table[(c ^ x) & 255] ^ (c >>> 8); return ~c >>> 0; }, enc = new TextEncoder(), out = [], dir = []; let at = 0;
  const head = (sig, f) => { const v = new DataView(new ArrayBuffer(f.reduce((a, [s]) => a + s, 4))); v.setUint32(0, sig, true); let o = 4; for (const [s, x] of f) { s === 2 ? v.setUint16(o, x, true) : v.setUint32(o, x, true); o += s; } return new Uint8Array(v.buffer); };
  for (const [n, text] of Object.entries(files)) {
    const name = enc.encode(n), d = enc.encode(text), core = [[2, 20], [2, 0x800], [2, 0], [2, 0], [2, 0x5c21], [4, crc(d)], [4, d.length], [4, d.length], [2, name.length], [2, 0]];
    dir.push(head(0x02014b50, [[2, 20], ...core, [2, 0], [2, 0], [2, 0], [4, 0], [4, at]]), name); const l = head(0x04034b50, core); out.push(l, name, d); at += l.length + name.length + d.length;
  }
  const size = dir.reduce((a, x) => a + x.length, 0), n = dir.length / 2;
  return new Blob([...out, ...dir, head(0x06054b50, [[2, 0], [2, 0], [2, n], [2, n], [4, size], [4, at], [2, 0]])]);
}

// ---------------------------------------------------------------------------------- start

/** Asks a language model for something that takes long, says what it is doing meanwhile, and lets it be stopped. */
async function job(req, mine, patience = "") {
  let done = false;
  const id = crypto.randomUUID(), look = setInterval(() => call({ op: "doing", id }).then((d) => {
    if (mine !== turn || done || !d.text) return;
    const s = d.seconds;
    if (s > 15) { say(`${d.text}. ${s < 90 ? "" : `${Math.round(s / 60)} minutes so far. `}${patience}`.trim()); $("stop").hidden = false; }
  }, () => {}), 3000);
  $("stop").onclick = () => { $("stop").hidden = true; say("Stopping"); call({ op: "stop", id }).catch(() => {}); };
  try { return await call({ ...req, id }); } finally { done = true; clearInterval(look); $("stop").hidden = true; }
}

/** The thing in view, with something different. The rest of it stays. */
async function alter(words) {
  const model = reader(), mine = ++turn;
  busy(true); view?.think(); say(`${model.label.split(",")[0]} is reading what you want changed`);
  try {
    const { spec } = await job({ op: "change", goal: state.goal, words, spec: state.spec, model: model.id }, mine);
    if (mine !== turn) return;
    Object.assign(state, { goal: `${state.goal}\nThen: ${words}`.slice(0, 2000), edited: true }); $("goal").value = state.goal; $("change").value = "";
    await solve({ spec });
  } catch (e) { if (mine === turn) { busy(false); view?.relax(); say(e.message, e.message !== "Stopped."); } }
}
/** Only a language model understands a change, and only a thing can be changed piece by piece. */
function changeable() { $("changeForm").hidden = !(reader() && state.builds[state.at]?.thing); }

/** A link (`keep`) is always read by the built-in reader: opening one shouldn't use up anybody's plan. */
async function ask(goal, keep = false) {
  Object.assign(state, { goal, out: [], edited: false }); $("goal").value = goal;
  const model = keep ? null : reader(), mine = ++turn;
  if (!model) return solve({ goal }, keep);
  let spec, trouble;
  busy(true); view?.think(); say(`${model.label.split(",")[0]} is reading your goal`);
  try { ({ spec } = await job({ op: "read", goal, model: model.id }, mine, "Something new can take 10 to 30 minutes.")); } catch (e) { trouble = e.message; }
  if (mine !== turn) return true;
  if (trouble === "Stopped.") { busy(false); view?.relax(); $("go").focus(); say(trouble); return false; }
  state.edited = !!spec; // the address then holds what the model understood, so the link shows the same machine without asking it again
  const ok = await solve(spec ? { spec } : { goal });
  if (trouble) say(`${trouble.replace(/[.\s]*$/, "")}. So Bonkbuild’s own reader read it.`, true);
  return ok;
}
readers($("readers"), h, () => $("goal").value.trim(), () => { changeable(); if (state.builds.length) renderChecks(state.builds[state.at]); }).catch((e) => console.error(e));
$("goalForm").addEventListener("submit", (e) => { e.preventDefault(); const g = $("goal").value.trim(); if (g) ask(g).then(() => { if (innerWidth < 861) $("result").scrollIntoView(); }); });
$("changeForm").addEventListener("submit", (e) => { e.preventDefault(); const w = $("change").value.trim(); if (w && !$("go").disabled) alter(w); });
$("goal").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) $("goalForm").requestSubmit(); });
$("explode").addEventListener("input", (e) => view?.explode(e.target.value / 100));
$("measure").addEventListener("change", (e) => { if (!view) return; view.measure = e.target.checked; if (view.still) view.fit(); else view.wake(); });
$("home").addEventListener("click", () => { $("explode").value = 0; if (view) { view.k = 0; if (view.way) { view.play(null); view.move(null); view.unmoved(); } view.fit(); } });

const roomy = matchMedia("(min-width: 1181px) and (min-height: 600px)"), tabs = [...document.querySelectorAll("[role=tab]")];
function show(id, focus = false) {
  for (const t of tabs) { const on = t.id === `tab-${id}`; t.setAttribute("aria-selected", on); t.tabIndex = on ? 0 : -1; $(t.getAttribute("aria-controls")).hidden = !on; if (on) { if (focus) t.focus(); t.scrollIntoView({ block: "nearest", inline: "nearest" }); } }
  if (id !== "build") { stop(); if (step >= 0) go(-1); }
  if (!roomy.matches && $("status").textContent) $("bench").scrollIntoView(); // stacked: machine on top, the new tab under it
}
tabs.forEach((t) => t.addEventListener("click", () => show(t.id.slice(4))));

let parts = null;
function browse(q) {
  parts ??= library(h, (x) => { $("goal").value = `${$("goal").value.trim().replace(/[.,]?$/, "")}, with the ${x.name}`.replace(/^, with/, "Something with"); $("goal").focus(); });
  parts.open(q);
}
$("library").addEventListener("click", () => browse());

/** With the details away the machine has the whole window. */
function fold(away) { $("result").classList.toggle("alone", away); $("fold").textContent = away ? "Show details" : "Hide details"; $("fold").setAttribute("aria-expanded", !away); }
$("fold").addEventListener("click", () => fold(!$("result").classList.contains("alone")));

// Bonk, for those who poke the logo.
$("bonk").addEventListener("click", async () => { const on = $("bonk").getAttribute("aria-pressed") !== "true"; $("bonk").setAttribute("aria-pressed", on); bonk(); await studio(); view.mascot(on); });
/** The logo takes a hit: when it is poked, and when a build lands. */
function bonk() { if (!matchMedia("(prefers-reduced-motion: reduce)").matches) $("bonk").firstChild.animate([{ transform: "none" }, { transform: "scale(1.08, .8)", offset: 0.3 }, { transform: "none" }], { duration: 260, easing: "ease-out" }); }
document.querySelector("[role=tablist]").addEventListener("keydown", (e) => {
  const on = tabs.filter((t) => !t.hidden), i = on.indexOf(document.activeElement), to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: on.length - 1 }[e.key];
  if (to !== undefined) { e.preventDefault(); show(on[(to + on.length) % on.length].id.slice(4), true); }
});
addEventListener("popstate", async () => { // other links on the page, such as "Skip to the result", also land here
  if (location.hash && !OURS.test(location.hash)) return;
  if (!location.hash || !(await open(location.hash))) example(location.hash && BROKEN);
});

const wide = matchMedia("(min-width: 861px)"), unfold = () => ($("understood").open = wide.matches);
unfold(); wide.addEventListener("change", unfold);

const examples = await (await fetch("examples.json")).json();
$("examples").append(...examples.map((x) => h("button", { type: "button", onclick: () => ask(x.goal) }, h("img", { src: `examples/${x.label.toLowerCase().replaceAll(" ", "-")}.webp`, width: 96, height: 84, alt: "" }), x.label)));
const BROKEN = "That link doesn’t work here, so this is an example.";
async function example(note) {
  Object.assign(state, { goal: examples[0].goal, out: [], edited: false }); $("goal").value = state.goal;
  const mine = ++turn, saved = await fetch("example.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (mine !== turn) return;
  if (saved?.goal !== state.goal) { await solve({ goal: state.goal }, true); if (note) say(note, true); return; }
  // Worked out ahead of time, so there is something to look at while Python loads.
  Object.assign(state, { spec: saved.result.spec, builds: saved.result.builds, at: 0, files: saved.files }); Object.assign(state.builds[0], { model: saved.model, steps: saved.steps }); busy(false); render();
  warm(say).then(() => { if (mine === turn) say(note || "Ready", !!note); }, (e) => say(e.message, true));
}
if (!OURS.test(location.hash)) example(); else if (!(await open(location.hash))) example(BROKEN);
