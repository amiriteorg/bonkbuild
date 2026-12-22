// The design stage: how it should look goes in, a board, printed parts, checks and a bench list come out.
// It needs KiCad, a CAD kernel and a compiler, so it only runs behind `bonkbuild serve`.
import { call, warm } from "./engine.js";
import { reader } from "./reader.js";

const RESULT = { pass: ["PASS", "OK"], fail: ["FAIL", "Fails"], "not run": ["UNKNOWN", "Not run"] };
const FOLDERS = [["", "The machine"], ["board", "Circuit board"], ["print", "Printed parts"], ["model", "3D model"], ["firmware", "Firmware"]];
const ABOUT = { "QA.md": "The quality record, to read", "qa.json": "The quality record, for programs", "machine.step": "Every part in its place, for Fusion, FreeCAD and other CAD programs", "schematic.pdf": "The circuit on paper", "placement.csv": "Where a factory puts each board part",
  "board_parts.csv": "What goes on the board", "platformio.ini": "Open this folder in PlatformIO", "report.md": "The whole machine as text", "ardupilot.param": "Settings for the flight controller" };
const about = (f) => ABOUT[f.split("/").pop()] ?? (/gerbers\.zip$/.test(f) ? "Send this to a board factory" : /\.kicad_pro$/.test(f) ? "Open this in KiCad" : /\.step$/.test(f) ? "Solid, for CAD programs" : /\.3mf$/.test(f) ? "For the slicer, with colors" : /\.stl$/.test(f) ? "For any slicer" : null);
const MAX = 12e6;

const jobs = new Map(); // machine -> its last design, so switching machines and back keeps it
let who = "", draft = { look: "", llm: false };

const load = (file) => new Promise((ok, no) => {
  if (!file) return ok(null);
  if (file.size > MAX) return no(new Error(`${file.name} is over 12 MB.`));
  const r = new FileReader(); r.onerror = () => no(new Error(`${file.name} could not be read.`));
  r.onload = () => ok({ name: file.name, data: r.result.slice(r.result.indexOf(",") + 1) }); r.readAsDataURL(file);
});

/** Fill `root` for one machine. `onDone(design)` gets the machine with its made parts, or null while there is none. */
export async function design(root, h, { spec, build, onDone }) {
  const id = JSON.stringify([spec.vehicle_type, build.key]), mine = (root.dataset.shows = `${id}${Math.random()}`), here = () => root.dataset.shows === mine;
  const quiet = (t) => h("p", { className: "quiet" }, t);
  const out = h("div", { className: "design" });
  root.replaceChildren(quiet("Looking at what can be designed"));
  if (build.status !== "FEASIBLE") return root.replaceChildren(quiet("First the parts have to meet the request. Try one of the changes at the top."));
  if ((await warm()) !== "native") {
    const done = await fetch("finished/design.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!here()) return;
    const same = done && spec.vehicle_type === done.vehicle_type && String(build.key) === String(done.key);
    const show = same && h("button", { type: "button", id: "finished", "aria-pressed": "false", onclick: () => {
      const on = show.getAttribute("aria-pressed") !== "true"; show.setAttribute("aria-pressed", on); show.textContent = on ? "Show it without them" : "Show it finished";
      if (on) result("", done, true); else out.replaceChildren();
      onDone(on ? done : null);
    } }, "Show it finished");
    return root.replaceChildren(...[same && h("p", {}, "Nobody sells the board that joins these parts or the canopy that covers them. We already had Bonkbuild design both for this drone."), same && h("p", { className: "play" }, show), out, same && h("h3", {}, "Design your own"),
      h("p", {}, "This step draws the circuit board and the printed parts for a drone or rover, checks them and writes the firmware. It uses KiCad and other programs, so it runs on your own computer:"),
      h("pre", {}, `pip install "bonkbuild[design] @ git+https://github.com/amiriteorg/bonkbuild"\nbonkbuild serve`), quiet("Then open the address it prints and come back to this tab.")].filter(Boolean));
  }
  const w = await call({ op: "workshop", spec, key: build.key, model: reader()?.id });
  if (!here()) return;
  if (!w.installed) return root.replaceChildren(h("p", {}, "The design step isn't installed yet. Run this, then start the server again:"), h("pre", {}, `pip install "bonkbuild[design]"`));
  if (!w.covers) return root.replaceChildren(quiet("There is nothing to design for this machine yet. This step covers drones built around a MicoAir743 V2 board with a radio and a compass, and the Romi rover with a TB6612 driver and a lidar."));

  const flies = spec.vehicle_type === "multirotor", frame = build.bom.some((x) => x.source_method === "made"), status = h("p", { className: "status", role: "status" });
  const file = (id, label, hint) => h("div", {}, h("label", { htmlFor: id }, label), h("input", { id, type: "file", accept: "image/png,image/jpeg,image/webp,image/gif" }), quiet(hint));
  const words = h("input", { id: "look", type: "text", maxLength: 2000, value: draft.look, placeholder: "Faceted, black with orange accents, hex vents", oninput: (e) => { draft.look = e.target.value; } });
  const go = h("button", { type: "submit", className: "go" }, jobs.has(id) ? "Design it again" : "Design it");
  const form = h("form", { className: "looks", onsubmit: start },
    h("p", {}, `Nobody sells the board that joins these parts or the ${flies ? "canopy that covers them" : "bracket that holds the lidar"}${frame ? ", and the frame has to be printed" : ""}. Say how it should look. Bonkbuild draws ${frame ? "all three" : "both"}, checks them, and lists what you still have to test by hand.`),
    h("div", { className: "across" }, h("label", { htmlFor: "look" }, "Look"), words),
    file("image", "Picture to go by", w.model ? "Sets the colors." : "Sets the colors. Describe shapes in words."), flies && file("mark", "Logo", "Sunk into the top of the canopy."),
    w.model && h("label", { className: "tick across" }, h("input", { type: "checkbox", id: "llm", checked: draft.llm, onchange: (e) => { draft.llm = e.target.checked; } }), `Read shapes from the picture too. Sends it to ${w.model}.`),
    w.missing.length > 0 && h("p", { className: "quiet across" }, `Not on this computer: ${w.missing.join(", ")}. ${w.missing.length > 1 ? "Their" : "Its"} checks will be marked “Not run”.`),
    go, status);
  root.replaceChildren(form, out);
  if (jobs.has(id)) follow(jobs.get(id));

  function say(t, bad = false) { status.textContent = t; status.classList.toggle("bad", bad); }

  async function start(e) {
    e.preventDefault(); go.disabled = true; say("Reading the look"); out.replaceChildren(); onDone(null);
    try {
      const [image, mark] = await Promise.all(["image", "mark"].map((x) => load(form.querySelector(`#${x}`)?.files[0])));
      const { job } = await call({ op: "design", spec, key: build.key, look: draft.look, image, mark, llm: draft.llm, model: reader()?.id });
      jobs.set(id, job); await follow(job);
    } catch (x) { go.disabled = false; say(x.message, true); }
  }

  async function follow(job) {
    go.disabled = true;
    const list = h("ol", { className: "log" }); out.replaceChildren(list);
    try {
      for (;;) {
        const r = await call({ op: "progress", job });
        if (!here()) return;
        list.append(...r.lines.slice(list.childElementCount).map((t) => h("li", {}, t)));
        if (r.failed) throw new Error(r.failed);
        if (r.done) { say(""); go.disabled = false; go.textContent = "Design it again"; result(job, r); return onDone(r); }
        say("Drawing and checking. This takes a minute or two, longer the first time firmware is compiled.");
        await new Promise((ok) => setTimeout(ok, 400));
      }
    } catch (x) { jobs.delete(id); go.disabled = false; say(x.message, true); }
  }

  /** `shown`: a finished example on the hosted page. There is nothing to fill in and nothing to download. */
  function result(job, r, shown = false) {
    const url = (f) => shown ? `finished/${f.split("/").pop()}` : `designs/${encodeURIComponent(job)}/${f.split("/").map(encodeURIComponent).join("/")}`, name = h("input", { id: "who", type: "text", autocomplete: "name", value: who, oninput: (e) => { who = e.target.value; } });
    const oops = h("p", { className: "status bad", role: "alert" });
    const send = async (req) => { try { const n = await call({ ...req, job, by: who }); result(job, n); return true; } catch (x) { oops.textContent = x.message.replace("say who: --by NAME", "Write your name first."); return false; } };
    const pics = [["board/top.png", "Board from above"], ["board/bottom.png", "Board from below"]].filter(([f]) => r.files.includes(f));
    const waived = Object.fromEntries(r.waivers.map((x) => [x.check, x]));
    const check = (c) => { const [cls, word] = RESULT[c.result], v = waived[c.id]; return h("div", { className: `check ${cls}` }, h("span", { className: "mark" }, word), h("b", {}, c.label), h("span", {}, `${c.detail}${v ? ` Waived by ${v.by}: ${v.why}` : ""} `, h("i", {}, c.tool))); };
    const test = (t) => {
      const field = t.unit ? h("input", { id: `bench-${t.id}`, type: "number", step: "any", "aria-label": `${t.label}, ${t.unit}`, value: t.value ?? "" }) : h("select", { id: `bench-${t.id}`, "aria-label": t.label }, [["", ""], ["yes", "Yes"], ["no", "No"]].map(([k, l]) => h("option", { value: k, selected: k === (t.value == null ? "" : t.value ? "yes" : "no") }, l)));
      field.addEventListener("change", async () => { if (field.value !== "" && !(await send({ op: "measure", test: t.id, value: field.value }))) field.value = t.value ?? ""; });
      return h("tr", {}, h("td", {}, h("b", {}, t.label), h("p", { className: "quiet" }, t.how), h("p", { className: "quiet" }, `Wanted: ${t.wanted}`)), h("td", { className: `measured ${t.result === "fail" ? "miss" : t.result === "pass" ? "met" : ""}` }, field, h("span", {}, t.result === "to do" ? t.unit : `${t.unit} ${t.result === "pass" ? "OK" : "Fails"}`)));
    };
    const left = r.bench.filter((t) => t.result !== "pass").length, groups = [...new Set(r.checks.map((c) => c.group))];
    const at = document.activeElement?.id;
    out.replaceChildren(...[
      h("h3", { className: `state ${r.state === "failed" || r.state === "changed" ? "bad" : ""}` }, r.state[0].toUpperCase() + r.state.slice(1)),
      h("p", {}, r.means, r.signed_by ? ` Signed by ${r.signed_by}, ${r.signed_at}.` : ""),
      pics.length > 0 && h("div", { className: "pics" }, pics.map(([f, t]) => h("figure", {}, h("img", { src: url(f), alt: `${t}, drawn by KiCad` }), h("figcaption", {}, t)))),
      h("h3", {}, "What was designed"), quiet("Not in the price above. Ask a board factory and a print shop, or print it yourself."), ...r.made.map((m) => h("div", { className: "made" }, h("p", {}, h("b", {}, m.label), `. ${m.material}, ${m.mass_g.toFixed(1)} g.`), m.how.length > 0 && h("details", {}, h("summary", {}, "How to make it"), m.how.map((t) => h("p", {}, t))))),
      r.because.length > 0 && h("p", { className: "quiet" }, `The look comes from: ${r.because.join(". ").replace(/\.*$/, ".")}`),
      ...groups.flatMap((g) => [h("h3", {}, g), ...r.checks.filter((c) => c.group === g).map(check)]),
      h("h3", {}, "On the bench"), h("p", {}, left ? "Build one, then do these in order. Stop at the first one that fails." : "All done."),
      ...(shown ? [h("table", {}, h("tbody", {}, r.bench.map((t) => h("tr", {}, h("td", {}, h("b", {}, t.label), h("p", { className: "quiet" }, t.how), h("p", { className: "quiet" }, `Wanted: ${t.wanted}`))))))] : [
      h("div", { className: "field name" }, h("label", { htmlFor: "who" }, "Your name"), name), oops,
      h("div", { className: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Test"), h("th", {}, "Measured"))), h("tbody", {}, r.bench.map(test)))),
      h("p", { className: "sign" }, h("button", { type: "button", disabled: r.state !== "bench-tested", onclick: () => send({ op: "sign" }) }, "Approve and sign"), h("span", { className: "quiet" }, r.state === "bench-tested" ? "Your name goes into the record." : r.state === "approved" ? "Signed." : "Opens when every check and every bench test has passed.")),
      h("h3", {}, "Design files"), h("p", {}, "Saved in ", h("code", {}, r.folder)),
      ...FOLDERS.map(([dir, title]) => { const fs = r.files.filter((f) => (dir ? f.startsWith(`${dir}/`) : !f.includes("/")) && about(f)); return fs.length > 0 && h("div", { className: "group" }, h("h4", {}, title), h("ul", { className: "files" }, fs.map((f) => h("li", {}, h("a", { href: url(f), download: f.split("/").pop() }, f.split("/").pop()), h("p", {}, about(f)))))); }),
      h("a", { className: "button", href: `designs/${encodeURIComponent(job)}.zip`, download: `${job}.zip` }, "Download all")]),
    ].filter(Boolean));
    if (at && out.querySelector(`#${CSS.escape(at)}`)) document.getElementById(at).focus({ preventScroll: true }); // drawing it again must not lose your place
  }
}
