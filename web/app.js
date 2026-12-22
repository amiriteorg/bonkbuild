import { design } from "./design.js";
import { call, warm } from "./engine.js";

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

let state = { goal: "", spec: null, builds: [], at: 0, files: null, out: [] }, view = null, turn = 0;

// ------------------------------------------------------------------ asking the engine

function say(text, bad = false) { $("status").textContent = text; $("status").classList.toggle("bad", bad); }
function busy(on) { document.body.classList.toggle("busy", on); $("go").disabled = on; }

async function solve(req) {
  const mine = ++turn;
  busy(true); say("Comparing every combination");
  try {
    const r = await call({ op: "solve", exclude: state.out, ...req }, say);
    if (mine !== turn) return;
    Object.assign(state, { spec: r.spec, builds: r.builds, at: 0, files: null });
    render(); say(r.builds[0].searched ? `Compared ${r.builds[0].searched.toLocaleString("en-US")} machine${r.builds[0].searched > 1 ? "s" : ""}` : "");
    await loadFiles(mine);
  } catch (e) { if (mine === turn) say(e.message, true); } finally { if (mine === turn) busy(false); }
}

async function loadFiles(mine = turn) {
  const b = state.builds[state.at];
  if (!b.key.length) { state.files = {}; return renderFiles(); }
  const r = await call({ op: "files", spec: state.spec, key: b.key });
  if (mine === turn && b === state.builds[state.at]) { state.files = r.files; renderFiles(); }
}

function change(edit) { const s = structuredClone(state.spec); edit(s); s.assumptions_made = state.spec.assumptions_made; return solve({ spec: s }); }

// --------------------------------------------------------------------------- the request

const LIMITS = [
  ["max_budget_usd", "Cost up to", "$", null], ["max_footprint_mm", "Size up to", "mm", null], ["min_flight_time_min", "Runs at least", "min", null],
  ["min_thrust_to_weight", "Thrust to weight", "×", "multirotor"], ["payload_mass_g", "Carries", "g", null], ["min_speed_mps", "Drives at least", "m/s", "rover"],
  ["max_slope_deg", "Climbs", "°", "rover"], ["min_reach_mm", "Reaches", "mm", "manipulator"],
];
const SENSES = [["optical_flow", "Optical flow"], ["tof", "Range sensor"], ["gps", "GPS"], ["lidar", "Lidar"], ["mocap", "Motion capture"]];
const RADIOS = [["esp_now", "ESP-NOW"], ["wifi", "Wi-Fi"], ["elrs", "RC remote"], ["mavlink", "MAVLink"], ["ros2_dds", "ROS 2"]];

function renderSpec() {
  const s = state.spec, c = s.constraints, v = s.vehicle_type, flies = v === "multirotor";
  const pick = (id, label, value, options, set) => h("div", { className: "field" }, h("label", { htmlFor: id }, label),
    h("select", { id, onchange: (e) => change((x) => set(x, e.target.value)) }, options.map(([k, t]) => h("option", { value: k, selected: k === value }, t))));
  const tick = (label, on, set) => h("label", { className: "tick" }, h("input", { type: "checkbox", checked: on, onchange: (e) => change((x) => set(x, e.target.checked)) }), label);
  const many = (name, list) => h("div", { className: "ticks" }, list.map(([k, t]) => tick(t, c[name].includes(k), (x, on) => { const a = x.constraints[name].filter((y) => y !== k); x.constraints[name] = on ? [...a, k] : a; })));
  const limit = ([k, label, unit, only]) => (!only || only === v) && h("div", { className: "field" }, h("label", { htmlFor: k }, label), h("div", { className: "unit" },
    h("input", { id: k, type: "number", min: k === "min_thrust_to_weight" ? 1 : 0, step: "any", inputMode: "decimal", placeholder: "any", value: c[k] || "",
      onchange: (e) => { const n = e.target.valueAsNumber; if (e.target.validity.valid) change((x) => { x.constraints[k] = n > 0 ? n : k === "payload_mass_g" ? 0 : k === "min_thrust_to_weight" ? 1 : null; }); } }), h("span", {}, unit)));
  $("spec").replaceChildren(...[
    h("fieldset", {},
      pick("vehicle", "Machine", v, [["multirotor", "Quadcopter"], ["rover", "Rover"], ["fixed_wing", "Plane"], ["manipulator", "Robot arm"]], (x, y) => { x.vehicle_type = y; }),
      pick("place", "Where", s.environment, [["indoor", "Indoors"], ["outdoor", "Outdoors"], ["mixed", "Both"]], (x, y) => { x.environment = y; }),
      pick("best", "Best means", s.optimize, [["balanced", "Balanced"], ["cost", "Cheapest"], ["endurance", "Runs longest"], ["light", "Lightest"]], (x, y) => { x.optimize = y; }),
      h("div", { className: "field" }, h("label", { htmlFor: "fleet" }, "How many"), h("input", { id: "fleet", type: "number", min: 1, max: 500, value: s.fleet_size, onchange: (e) => e.target.validity.valid && change((x) => { x.fleet_size = e.target.valueAsNumber || 1; }) }))),
    h("fieldset", {}, h("legend", {}, "Limits"), LIMITS.map(limit)),
    v !== "manipulator" && h("fieldset", {}, h("legend", {}, "Must have"),
      flies && tick("Prop guards", c.prop_guards_required, (x, on) => { x.constraints.prop_guards_required = on; }),
      flies && tick("Holds position by itself", c.position_hold, (x, on) => { x.constraints.position_hold = on; }),
      tick("One radio network for the swarm", s.mission_tags.includes("swarm"), (x, on) => { x.mission_tags = x.mission_tags.filter((t) => t !== "swarm").concat(on ? ["swarm"] : []); })),
    flies && h("fieldset", {}, h("legend", {}, "In your workshop"), tick("A 3D printer, to print the frame", c.can_print, (x, on) => { x.constraints.can_print = on; })),
    v !== "manipulator" && h("fieldset", {}, h("legend", {}, "Senses"), many("localization", SENSES)),
    v !== "manipulator" && h("fieldset", {}, h("legend", {}, "Talks over"), many("comms_protocol", RADIOS)),
    s.assumptions_made.length > 0 && h("div", {}, h("h2", {}, "What we assumed"), h("ul", { className: "said" }, s.assumptions_made.map((t) => h("li", {}, t)))),
    s.clarifying_questions.length > 0 && h("div", {}, h("h2", {}, "Worth answering"), h("ul", { className: "said" }, s.clarifying_questions.map((t) => h("li", {}, t)))),
  ].filter(Boolean));
}
$("spec").addEventListener("submit", (e) => e.preventDefault());

// ---------------------------------------------------------------------------- the answer

const WHY = { budget: "it costs too much", time: "it runs too short", footprint: "it is too big", twr: "it is too weak", payload: "it can't carry that", torque: "it can't lift that", tow: "it is too heavy",
  speed: "it is too slow", slope: "it can't climb that", reach: "it can't reach that far", guards: "no sure prop guards", position_hold: "it can't hold position", drive: "it has the wrong drive", made_frame: "you would have to print its frame" };
const MARK = { PASS: "OK", WARN: "Check", FAIL: "Fails", UNKNOWN: "Not known" };
const FIRMWARE = { ardupilot: "ArduPilot", px4: "PX4", betaflight: "Betaflight", inav: "INAV", crazyflie: "Crazyflie firmware", stampfly: "StampFly firmware", arduino: "Arduino", micro_ros: "micro-ROS", lerobot: "LeRobot" };

function render() {
  const b = state.builds[state.at], p = b.physics;
  renderSpec();
  const bad = b.checks.filter((x) => x.requirement && (x.status === "FAIL" || x.status === "UNKNOWN"));
  const watch = b.checks.filter((x) => x.status === "WARN").length;
  $("verdict").textContent = b.status === "FEASIBLE" ? "This can be built" : b.bom.length ? `Not quite: ${listed(bad.map((x) => WHY[x.id] ?? `no ${x.label.toLowerCase()}`))}` : b.summary;
  $("machine").replaceChildren(...(b.bom.length ? [h("b", {}, b.name), b.status === "FEASIBLE" ? (watch ? `. ${watch} ${watch > 1 ? "things" : "thing"} to check while building.` : ".") : ` comes closest. ${bad.map((x) => x.detail).join(" ")}`] : []));
  $("fixes").replaceChildren(...(b.relaxations.length ? [h("p", {}, "Change one of these and it works:"), ...b.relaxations.map((r) => h("button", { type: "button", title: r.build_name, onclick: () => change((s) => { for (const [k, v] of Object.entries(r.changes)) (k === "mission_tags" ? s : s.constraints)[k] = v; }) }, r.text))] : []));
  numbers(p, new Set(bad.map((x) => x.requirement)));
  renderParts(b); renderChecks(b); renderOthers(); renderFiles();
  draw(b);
  design($("designBody"), h, { spec: state.spec, build: b, onDone: (d) => { if (b !== state.builds[state.at]) return; numbers(d?.physics ?? p, new Set()); draw(b, d); } }).catch((e) => $("designBody").replaceChildren(h("p", { className: "quiet" }, e.message)));
}

function numbers(p, miss) {
  const c = state.spec.constraints;
  const n = [["cost_usd", "Each", (v) => money(v), "max_budget_usd"], ["time_min", state.spec.vehicle_type === "rover" ? "Driving" : "In the air", (v) => (v > 180 ? `${(v / 60).toFixed(1)} h` : `${Math.round(v)} min`), "min_flight_time_min"],
    ["auw_g", "Weight", (v) => `${Math.round(v)} g`], ["footprint_mm", "Across", (v) => `${Math.round(v)} mm`, "max_footprint_mm"], ["twr", "Thrust to weight", (v) => `${v.toFixed(1)}×`, "min_thrust_to_weight"],
    ["speed_mps", "Speed", (v) => `${v.toFixed(v < 3 ? 2 : 0)} m/s`, "min_speed_mps"], ["max_slope_deg", "Climbs", (v) => `${v}°`, "max_slope_deg"], ["reach_mm", "Reach", (v) => `${v} mm`, "min_reach_mm"],
    ["payload_full_reach_g", "At full stretch", (v) => `${v} g`, "payload_mass_g"], ["payload_half_reach_g", "At half reach", (v) => `${v} g`]];
  $("numbers").replaceChildren(...n.filter(([k]) => p[k]).slice(0, 6).map(([k, t, f, r]) => h("div", { className: miss.has(r) ? "miss" : "" }, h("dt", {}, t + (r && c[r] && r.startsWith("max_b") ? `, limit ${money(c[r])}` : "")), h("dd", {}, f(p[k])))));
}
const listed = (a) => (a.length < 2 ? a[0] ?? "it" : `${a.slice(0, -1).join(", ")} and ${a.at(-1)}`);

/** `made` is a finished design: the same machine with its own board and printed part. */
async function draw(b, made = null) {
  if (!b.key.length) return;
  try {
    if (!b.model) Object.assign(b, await call({ op: "model", spec: state.spec, key: b.key }));
    const model = made?.model ?? b.model;
    if (b === state.builds[state.at]) renderSteps(b, made);
    if (!view) {
      const { View } = await import("./view3d.js");
      view ??= new View($("view"), { onHover: (x) => { $("hover").hidden = !x; if (x) $("hover").replaceChildren(nameOf(x), x.from ? h("small", {}, x.from) : ""); light(x?.part, false); }, onPick: (x) => document.querySelector(`tr[data-part="${CSS.escape(x.part)}"]`)?.scrollIntoView({ block: "center" }) });
    }
    if (b === state.builds[state.at] && (await view.show(model))) view.explode($("explode").value / 100);
  } catch (e) { console.error(e); $("hover").hidden = false; $("hover").textContent = view ? `The 3D model didn’t load: ${e.message}` : "3D needs WebGL, which this browser has turned off."; }
}
const nameOf = (x) => { const p = state.builds[state.at].bom.find((y) => y.part_id === x.part)?.name; return !p || p.toLowerCase().includes(x.label.toLowerCase()) ? p ?? x.label : `${x.label}: ${p}`; };
function light(part, model = true) { document.querySelectorAll("tr[data-part]").forEach((r) => r.classList.toggle("lit", !!part && r.dataset.part === part)); if (model) view?.light(part ?? null); }

function renderParts(b) {
  const fleet = state.spec.fleet_size, rows = b.bom.map((x) => {
    const guesses = Object.entries(x.assumed);
    return h("tr", { "data-part": x.part_id, onpointerenter: () => light(x.part_id), onpointerleave: () => light(null) },
      h("td", {}, h("a", { href: web(x.url), target: "_blank", rel: "noopener noreferrer" }, x.name),
        h("details", {}, h("summary", {}, guesses.length ? `Source, and ${guesses.length} ${guesses.length > 1 ? "numbers" : "number"} we filled in` : "Source"),
          h("p", {}, x.source_method === "made" ? `${x.source_quote}. The link says how, and what is still untested.` : `“${x.source_quote}”, ${x.source_method === "page" ? "read on the page." : x.source_method === "drawing" ? "read off the maker’s drawing." : "read through a search engine, because the shop blocks automated reading."}`),
          guesses.map(([k, t]) => h("p", {}, `${k.replace("specs.", "").replaceAll("_", " ")}: ${t}`)))),
      h("td", { className: "n" }, x.shared ? "1 for all" : `${x.qty}`),
      h("td", { className: "n wide" }, x.pack_qty > 1 ? `${x.packs_for_fleet} × ${x.pack_qty}-pack` : `${x.packs_for_fleet}`),
      h("td", { className: "n" }, money(x.fleet_usd)),
      h("td", { className: "n" }, !x.shared && h("button", { type: "button", className: "leave", "aria-label": `Leave out ${x.name}`, onclick: () => { state.out.push(x.part_id); solve({ spec: state.spec }); } }, "Leave out")));
  });
  $("partsBody").replaceChildren(
    state.out.length ? h("p", { className: "quiet" }, `Left out: ${state.out.join(", ").replaceAll("_", " ")}. `, h("button", { type: "button", className: "leave", onclick: () => { state.out = []; solve({ spec: state.spec }); } }, "Allow all again")) : "",
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Part"), h("th", { className: "n" }, "Per machine"), h("th", { className: "n" }, "To buy"), h("th", { className: "n" }, "Cost"), h("th", {}))),
      h("tbody", {}, rows), h("tfoot", {}, h("tr", {}, h("td", {}, fleet > 1 ? `All ${fleet} machines` : "Total", h("p", { className: "quiet" }, "Without shipping, tax, charger or tools")), h("td"), h("td", { className: "wide" }), h("td", { className: "n" }, money(b.physics.fleet_usd)), h("td")))));
}

function renderChecks(b) {
  const rank = { FAIL: 0, UNKNOWN: 1, WARN: 2, PASS: 3 }, groups = [["mission", "What you asked for"], ["mechanical", "Fit"], ["electrical", "Electronics"], ["physics", "Physics"]];
  $("checksBody").replaceChildren(...groups.flatMap(([g, t]) => {
    const list = b.checks.filter((x) => x.group === g).sort((x, y) => rank[x.status] - rank[y.status]);
    return list.length ? [h("h3", {}, t), ...list.map((x) => h("div", { className: `check ${x.status}` }, h("span", { className: "mark" }, MARK[x.status]), h("b", {}, x.label), h("span", {}, x.detail)))] : [];
  }));
}

function renderSteps(b, made) {
  const parts = [...b.bom.map((x) => [x.part_id, x.name]), ...(made?.made ?? []).map((m) => [m.id, m.label])], name = (id) => Object.fromEntries(parts)[id] ?? "Drive motors";
  $("buildBody").replaceChildren(h("ol", { className: "steps" }, (made?.steps ?? b.steps).map((s) => h("li", {}, h("b", {}, s.title),
    h("button", { type: "button", className: "leave", "aria-label": `Show in 3D: ${s.title}`, onclick: () => { $("view").scrollIntoView({ block: "center" }); $("view").focus({ preventScroll: true }); view?.light(s.parts); } }, "Show in 3D"), h("p", {}, s.text),
    s.wires.length ? h("details", {}, h("summary", {}, s.wires.length > 1 ? `${s.wires.length} wires` : "1 wire"), h("table", {}, h("tbody", {}, s.wires.map((w) => h("tr", {}, h("td", {}, `${name(w.from_part)}, ${w.from_pin}`), h("td", {}, `${name(w.to_part)}, ${w.to_pin}`), h("td", {}, w.note)))))) : ""))));
}

function renderOthers() {
  if (state.builds.length < 2) return $("othersBody").replaceChildren(h("p", { className: "quiet" }, state.builds[0].status === "FEASIBLE" ? "Nothing else we know meets this request." : "None. Try one of the changes at the top."));
  $("othersBody").replaceChildren(h("div", { className: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["Machine", "Each", "Runs", "Weight", "Across"].map((t, i) => h("th", { className: i ? (i > 2 ? "n wide" : "n") : "" }, t)), h("th", {}))),
    h("tbody", {}, state.builds.map((b, i) => h("tr", {}, h("td", {}, b.name), h("td", { className: "n" }, money(b.physics.cost_usd)), h("td", { className: "n" }, b.physics.time_min ? `${Math.round(b.physics.time_min)} min` : ""), h("td", { className: "n wide" }, `${Math.round(b.physics.auw_g)} g`), h("td", { className: "n wide" }, `${Math.round(b.physics.footprint_mm)} mm`),
      h("td", { className: "n" }, i === state.at ? h("span", { className: "quiet" }, "Shown above") : h("button", { type: "button", className: "leave", onclick: () => { state.at = i; state.files = null; render(); $("result").scrollIntoView(); $("result").focus({ preventScroll: true }); loadFiles().catch((e) => say(e.message, true)); } }, "Show"))))))));
}

const ABOUT = { "report.md": "Everything on this page as text", "bom.csv": "Shopping list for a spreadsheet", "wiring.csv": "Every wire, pin to pin", "wiring.svg": "The wiring drawing", "robot.urdf": "Model for ROS, Gazebo and Bonk", "robot.mjcf.xml": "Model for MuJoCo", "ardupilot.param": "Settings for the flight controller", "pins.h": "Pin numbers for your sketch", "verified_build.json": "All data, for other programs" };

function save(name, data, type = "text/plain") { const u = URL.createObjectURL(new Blob([data], { type })), a = h("a", { href: u, download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(u), 5000); }

let drawing = null;
function renderFiles() {
  const b = state.builds[state.at], f = state.files;
  if (!f) { $("filesBody").replaceChildren(h("p", { className: "quiet" }, "Writing the files")); $("wiringBody").replaceChildren(h("p", { className: "quiet" }, "Drawing the wiring")); return; }
  $("filesBody").replaceChildren(h("ul", { className: "files" }, Object.keys(f).map((n) => h("li", {}, h("button", { type: "button", onclick: () => save(n, f[n]) }, n), h("p", {}, ABOUT[n] ?? ""))), b.key.length ? h("li", {}, h("button", { type: "button", id: "glb", onclick: async () => { if (view?.items.length) save("machine.glb", await view.save(), "model/gltf-binary"); } }, "machine.glb"), h("p", {}, "The 3D model above, for Blender and most viewers")) : ""), Object.keys(f).length ? h("button", { type: "button", onclick: () => save("bonkbuild.zip", zip(f), "application/zip") }, "Download all") : "");
  if (drawing) URL.revokeObjectURL(drawing);
  drawing = f["wiring.svg"] ? URL.createObjectURL(new Blob([f["wiring.svg"]], { type: "image/svg+xml" })) : null;
  const names = Object.fromEntries(b.bom.map((x) => [x.part_id, x.name])), name = (id) => names[id] ?? "Drive motors";
  $("wiringBody").replaceChildren(b.firmware ? h("p", {}, `Runs ${FIRMWARE[b.firmware] ?? b.firmware}.`) : "", drawing ? h("div", { className: "sheet", tabIndex: 0, role: "region", "aria-label": "Wiring drawing" }, h("img", { src: drawing, alt: `Wiring of ${b.name}. The table below lists every wire.` })) : "",
    b.nets.length ? h("details", { className: "scroll" }, h("summary", {}, `All ${b.nets.length} connections`), h("table", {}, h("thead", {}, h("tr", {}, ["Net", "From", "To", "Note"].map((t) => h("th", {}, t)))), h("tbody", {}, b.nets.map((x) => h("tr", {}, h("td", {}, x.net), h("td", {}, `${name(x.from_part)}, ${x.from_pin}`), h("td", {}, `${name(x.to_part)}, ${x.to_pin}`), h("td", {}, x.note)))))) : "");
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

function ask(goal) { state.goal = goal; state.out = []; $("goal").value = goal; history.replaceState(null, "", `#goal=${encodeURIComponent(goal)}`); return solve({ goal }); }
$("goalForm").addEventListener("submit", (e) => { e.preventDefault(); const g = $("goal").value.trim(); if (g) ask(g).then(() => { if (innerWidth < 860) $("result").scrollIntoView(); }); });
$("goal").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) $("goalForm").requestSubmit(); });
$("explode").addEventListener("input", (e) => view?.explode(e.target.value / 100));
$("home").addEventListener("click", () => { $("explode").value = 0; if (view) { view.k = 0; view.fit(); } });

const wide = matchMedia("(min-width: 861px)"), unfold = () => ($("understood").open = wide.matches);
unfold(); wide.addEventListener("change", unfold);

const examples = await (await fetch("examples.json")).json();
$("examples").append(...examples.map((x) => h("button", { type: "button", onclick: () => ask(x.goal) }, x.label)));
let linked = "";
try { linked = decodeURIComponent(location.hash.match(/^#goal=(.+)/)?.[1] ?? "").slice(0, 2000); } catch { /* broken link */ }
if (linked) ask(linked);
else {
  $("goal").value = state.goal = examples[0].goal;
  const saved = await fetch("example.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (saved && saved.goal === state.goal) { // worked out ahead of time, so there is something to look at while Python loads
    Object.assign(state, { spec: saved.result.spec, builds: saved.result.builds, files: saved.files }); Object.assign(state.builds[0], { model: saved.model, steps: saved.steps }); render();
    warm(say).then(() => { if (!turn) say("Ready"); }, (e) => say(e.message, true));
  } else solve({ goal: state.goal });
}
