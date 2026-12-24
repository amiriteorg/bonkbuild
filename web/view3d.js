// Draws the machine that bonkbuild/looks describes, on a grid in millimetres with its size next to it. Millimetres, z up.
import * as THREE from "./vendor/three/three.module.js";
import { OrbitControls } from "./vendor/three/OrbitControls.js";
import { RoomEnvironment } from "./vendor/three/RoomEnvironment.js";
import { build, material } from "./shapes.js";

const LAP = 4000; // how long a move takes, there and back or once around
const SETTLE = 480, APART = 0.16; // how long a new machine takes to close up, and from how far apart
const STEPS = [1, 2, 5, 10], INK = 0x24313f;
/** The biggest round number up to `x`, like the scale bar on a map. */
const roundTo = (x) => { const p = 10 ** Math.floor(Math.log10(x)); return STEPS.findLast((s) => s * p <= x) * p; };
/** Lines on the floor every `step`, a heavier one every five, gone before they reach the horizon. */
const grid = () => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { step: { value: 10 }, far: { value: 100 }, ink: { value: new THREE.Color(INK) } },
  vertexShader: "varying vec2 at; void main() { vec4 p = modelMatrix * vec4(position, 1.0); at = p.xy; gl_Position = projectionMatrix * viewMatrix * p; }",
  fragmentShader: "varying vec2 at; uniform float step, far; uniform vec3 ink; float line(float s) { vec2 g = at / s, d = abs(fract(g - 0.5) - 0.5) / fwidth(g); return 1.0 - min(min(d.x, d.y), 1.0); } void main() { float fade = 1.0 - smoothstep(0.35, 1.0, length(at) / far); gl_FragColor = vec4(ink, max(line(step) * 0.1, line(step * 5.0) * 0.22) * fade); }" });

export class View {
  constructor(canvas, { onHover = () => {}, onPick = () => {}, labels = [], plain = false } = {}) {
    this.canvas = canvas; this.k = 0; this.spin = !matchMedia("(prefers-reduced-motion: reduce)").matches; this.base = () => ""; this.still = true;
    const r = (this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }));
    r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.toneMapping = THREE.NeutralToneMapping; r.toneMappingExposure = 1; // keeps wire and label colours true
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap;
    this.scene = new THREE.Scene();
    this.scene.environment = new THREE.PMREMGenerator(r).fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.7;
    this.sun = new THREE.DirectionalLight(0xfff4e2, 2.1); this.sun.castShadow = true; this.sun.shadow.mapSize.set(2048, 2048); this.sun.shadow.normalBias = 0.5;
    this.rim = new THREE.DirectionalLight(0xe6f3ff, 1.5); // from behind, so black parts keep their edges
    this.scene.add(this.sun, this.sun.target, this.rim, this.rim.target);
    this.floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ color: 0x1b2a3a, opacity: 0.3 })); this.floor.receiveShadow = true; this.scene.add(this.floor);
    this.grid = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), grid()); this.grid.renderOrder = -1; this.grid.visible = !plain; this.scene.add(this.grid); this.step = 0;
    this.lines = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: INK })); this.lines.frustumCulled = false; this.lines.visible = false; this.scene.add(this.lines);
    this.labels = labels; this.measure = true; this.body = null; // `labels` are three elements over the canvas: width, depth, height
    this.camera = new THREE.PerspectiveCamera(32, 1, 1, 20000); this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, canvas); this.controls.enableDamping = this.spin; this.controls.enablePan = false; this.controls.maxPolarAngle = 1.75; canvas.style.touchAction = "pan-y";
    this.controls.addEventListener("change", () => this.wake()); this.controls.addEventListener("start", () => { this.still = false; }); // from here on the visitor holds the camera
    this.root = new THREE.Group(); this.scene.add(this.root); this.inset = { top: 0, bottom: 0 }; this.settling = 0;
    this.bonk = null; this.spot = new THREE.Group(); this.scene.add(this.spot); this.wide = 0; this.items = []; this.props = [];
    const ray = new THREE.Raycaster(), at = new THREE.Vector2();
    const hit = (e) => { const b = canvas.getBoundingClientRect(); at.set(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2); ray.setFromCamera(at, this.camera);
      const dog = this.bonk && ray.intersectObject(this.bonk.head, false)[0], first = ray.intersectObject(this.root, true)[0]; if (dog && !(first?.distance < dog.distance)) return { bonk: true, wide: this.wide };
      let o = first?.object; while (o && !o.userData.part) o = o.parent; return o?.userData ?? null; };
    addEventListener("pointermove", (e) => { if (!this.bonk || !this.spin || e.pointerType === "touch") return; const b = canvas.getBoundingClientRect(), p = this.spot.position.clone(); p.z += this.wide * 0.4; p.project(this.camera); const lim = (v) => Math.max(-1, Math.min(1, v)); this.bonk.look = { x: lim((e.clientX - b.left - ((p.x + 1) / 2) * b.width) / 420), y: lim((b.top + ((1 - p.y) / 2) * b.height - e.clientY) / 320) }; this.wake(); }, { passive: true });
    canvas.addEventListener("pointermove", (e) => { if (!e.buttons) { const h = hit(e); this.light(h?.part ?? null); onHover(h); } });
    canvas.addEventListener("pointerleave", () => { this.light(null); onHover(null); });
    canvas.addEventListener("click", (e) => { const h = hit(e); if (h?.bonk) this.bonk.feel("hit", this.bonk.after); if (h) { onPick(h); this.wake(); } });
    canvas.addEventListener("keydown", (e) => { const d = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[e.key]; if (!d) return; e.preventDefault(); this.orbit(...d); });
    new ResizeObserver(() => { if (this.still && (this.items.length || this.bonk)) this.fit(); else this.size(); }).observe(canvas);
    document.addEventListener("visibilitychange", () => this.wake());
    this.frame = this.frame.bind(this);
  }

  orbit(az, pol) {
    const o = this.camera.position.clone().sub(this.controls.target), q = new THREE.Spherical();
    o.set(o.x, o.z, -o.y); q.setFromVector3(o); q.theta += az; q.phi = Math.min(1.7, Math.max(0.1, q.phi + pol)); o.setFromSpherical(q);
    this.camera.position.set(o.x, -o.z, o.y).add(this.controls.target); this.wake();
  }

  /** `model` is what the engine's "model" call returns: items that share drawings, and the materials they use. `sized` says which items count for the size. */
  async show(model, works = true, sized = () => true) {
    const turn = (this.turn = {}), looks = await Promise.all(model.looks.map((l) => build(l, model.materials)));
    if (turn !== this.turn) { looks.flat().forEach((x) => { x.g.dispose(); x.picture?.dispose(); }); return false; } // another machine was asked for meanwhile
    this.root.traverse((o) => { o.geometry?.dispose(); if (o.material) { if (o.userData.picture) o.material.map.dispose(); o.material.dispose(); } }); this.root.clear(); this.items = []; this.props = [];
    for (const i of model.items) {
      const body = new THREE.Group(), g = new THREE.Group(), mats = [];
      for (const { m, g: shape, picture } of looks[i.look]) {
        const mat = picture ? new THREE.MeshStandardMaterial({ map: picture, transparent: true, roughness: 0.6, polygonOffset: true, polygonOffsetFactor: -2, depthWrite: false }) : material(model.materials[m]);
        const o = new THREE.Mesh(shape, mat); o.castShadow = !picture && !(mat.opacity < 1); o.receiveShadow = !picture; o.userData.picture = !!picture; o.userData.shadow = o.castShadow; mat.userData = { opacity: mat.opacity, transparent: mat.transparent, depthWrite: mat.depthWrite }; mats.push(mat); body.add(o);
      }
      if (i.spin && this.spin) this.props.push([body, i.spin]);
      g.add(body); g.rotation.set(...(i.turn ?? [0, 0, 0]).map((d) => (d * Math.PI) / 180)); g.userData = { part: i.part, label: i.label, from: model.shape_from[i.src] };
      this.root.add(g); const pos = new THREE.Vector3(...i.pos); this.items.push({ g, mats, look: "", pos, rest: g.quaternion.clone(), mid: pos.clone().add(new THREE.Vector3(0, 0, i.mid ?? 0)), part: i.part, label: i.label, lift: i.lift });
    }
    this.base = () => ""; this.view = model.view; this.k = 0; this.wide = 0; this.sized = sized; this.moves = model.moves ?? []; this.way = this.playing = null; this.fit(); this.react(works); return true;
  }

  /** Bonk comes to stand next to the machine for scale, or leaves. He is only loaded when somebody asks for him. */
  async mascot(on) {
    this.wanted = on;
    if (on && !this.dog) { const { Bonk } = await import("./bonk.js"); this.dog ??= new Bonk(); this.dog.group.rotation.x = Math.PI / 2; }
    if (this.wanted !== on || !!this.bonk === on) return;
    this.bonk = on ? this.dog : null; this.spot.clear(); if (on) { this.spot.add(this.dog.group); this.dog.feel(this.spin ? "hit" : this.mood ?? "ok", this.mood ?? "ok"); this.dog.after = this.mood ?? "ok"; }
    this.wide = 0; if (this.still) this.fit(); else { this.stand(); this.wake(); }
  }
  /** While the engine works he waits under the mallet. */
  think() { this.bonk?.feel("think"); this.wake(); }
  /** Nothing came of it: he goes back to how he was. */
  relax() { if (this.bonk?.mood === "think") this.bonk.feel(this.bonk.after); this.wake(); }
  /** A new machine closes up from slightly apart. The mallet lands, and when it can't be built Bonk stays as in the logo. */
  react(works) {
    const mood = (this.mood = works ? "ok" : "no");
    if (this.bonk) { this.bonk.feel(this.spin ? "hit" : mood, mood); this.bonk.after = mood; }
    if (this.spin && this.items.length) { this.settling = performance.now(); this.settle(this.settling); }
    this.wake();
  }
  /** An empty bench, for when nothing on the list comes close. Bonk minds it. */
  clear(works = false) { this.turn = {}; this.root.clear(); this.items = []; this.props = []; this.wide = 0; this.mood = works ? "ok" : "no"; this.fit(); this.react(works); }

  settle(now) { const x = Math.min(1, (now - this.settling) / SETTLE); this.k = x < 1 ? APART * (1 - x) ** 3 : 0; this.place(); if (x === 1) this.settling = 0; return x < 1; }

  /** Shows the nth move, `x` of the way from 0 to 1. Without arguments everything goes back to where it is drawn. */
  move(n, x) { this.way = n == null ? null : [n, x]; const off = this.way && x > 0 ? this.moves[n].off ?? [] : []; this.items.forEach((i, k) => { i.now = null; i.g.visible = !off.includes(k); }); if (this.way) this.pose(n, x); this.settling = 0; this.place(); if (this.k < 0.001 && !this.way) this.gauge(); }
  /** Starts the nth move, or stops it where it is. `told` hears how far it is. */
  play(n, told) { this.playing = n == null ? null : { n, told, from: performance.now(), at: this.way?.[0] === n ? this.way[1] : 0 }; this.wake(); }
  /** Puts the pieces between two of the places that code worked out. */
  pose(n, x) {
    const m = this.moves[n]; for (const [i, places] of Object.entries(m.items)) {
      const f = Math.min(1, Math.max(0, x)) * (places.length - 1), a = places[Math.floor(f)], b = places[Math.ceil(f)], t = f % 1, q = (v) => new THREE.Quaternion(...v.slice(3));
      this.items[i].now = { pos: new THREE.Vector3(...a).lerp(new THREE.Vector3(...b), t), turn: q(a).slerp(q(b), t) };
    }
  }
  lap(now) { const p = this.playing, loop = this.moves[p.n].loop, t = (now - p.from) / LAP; const x = loop ? (p.at + t) % 1 : 0.5 - 0.5 * Math.cos(2 * Math.PI * t + Math.acos(1 - 2 * p.at)); this.move(p.n, x); p.told(x); return true; }

  place() {
    const c = this.mid;
    for (const { g, pos: rest, rest: turn, now, mid, lift } of this.items) { const pos = now?.pos ?? rest; g.quaternion.copy(now?.turn ?? turn); if (lift !== undefined) g.position.set(pos.x, pos.y, pos.z + lift * this.k); else g.position.set(pos.x + (mid.x - c.x) * 0.55 * this.k, pos.y + (mid.y - c.y) * 0.55 * this.k, pos.z + (mid.z - c.z) * 2.6 * this.k); }
    if (this.way) { this.root.updateMatrixWorld(true); this.wake(); return; } // the floor stays where it is
    this.root.position.z = 0; this.root.updateMatrixWorld(true); const b = new THREE.Box3().setFromObject(this.root); this.root.position.z = -b.min.z; this.root.updateMatrixWorld(true); this.box = this.items.length ? b.translate(this.root.position) : new THREE.Box3(new THREE.Vector3(-60, -60, 0), new THREE.Vector3(60, 60, 60)); this.stand(); this.wake();
  }

  /** The size of what counts, with the machine closed up. */
  gauge() {
    const b = new THREE.Box3(); if (this.k < 0.001) { for (const i of this.items) if (this.sized(i)) b.union(new THREE.Box3().setFromObject(i.g, true)); this.body = b.isEmpty() ? null : b;
      this.around = this.body ? this.items.filter((i) => !this.sized(i) && i.part !== "wiring").map((i) => new THREE.Box3().setFromObject(i.g)) : []; }
    this.drawn = "";
  }

  /** Dimension lines along the two lower edges nearest to you and up the corner on the right. They move over as you turn the machine. */
  rule() {
    const on = !!(this.measure && this.body && this.k < 0.001 && !this.way && !this.ghosts && this.labels.length); this.lines.visible = on; this.labels.forEach((l) => { l.hidden = !on; }); if (!on) return;
    const { min, max } = this.body, eye = this.camera.position, X = eye.x > (min.x + max.x) / 2 ? 1 : -1, Y = eye.y > (min.y + max.y) / 2 ? 1 : -1, off = this.radius * 0.16, tick = off * 0.22, x = X > 0 ? max.x : min.x, y = Y > 0 ? max.y : min.y;
    const flip = X * Y > 0, cx = flip ? (X > 0 ? min.x : max.x) : x, cy = flip ? y : Y > 0 ? min.y : max.y, ox = flip ? -X : X, oy = flip ? Y : -Y; // the corner on the right as seen from here
    const fx = x + X * off, fy = y + Y * off, hx = cx + ox * off * 0.75, hy = cy + oy * off * 0.75, z = 0.2, key = `${X}${Y}`;
    if (key !== this.drawn) {
      const free = (x0, y0, x1, y1) => { const b = new THREE.Box3(new THREE.Vector3(Math.min(x0, x1), Math.min(y0, y1), -1e4), new THREE.Vector3(Math.max(x0, x1), Math.max(y0, y1), 1e4)); return !this.around.some((o) => o.intersectsBox(b)); };
      this.open = [free(min.x, y + Y * off * 0.1, max.x, fy + Y * off), free(x + X * off * 0.1, min.y, fx + X * off, max.y), free(cx + ox * off * 0.1, cy + oy * off * 0.1, hx, hy)]; // no line where another part is in the way
      this.drawn = key; const p = [], seg = (...v) => p.push(...v);
      if (this.open[0]) { seg(min.x, fy, z, max.x, fy, z); for (const e of [min.x, max.x]) seg(e, y + Y * off * 0.25, z, e, fy + Y * tick, z, e - tick, fy - tick, z, e + tick, fy + tick, z); }
      if (this.open[1]) { seg(fx, min.y, z, fx, max.y, z); for (const e of [min.y, max.y]) seg(x + X * off * 0.25, e, z, fx + X * tick, e, z, fx - tick, e - tick, z, fx + tick, e + tick, z); }
      if (this.open[2]) { seg(hx, hy, min.z, hx, hy, max.z); for (const e of [min.z, max.z]) seg(cx + ox * off * 0.2, cy + oy * off * 0.2, e, hx + ox * tick, hy + oy * tick, e); }
      this.lines.geometry.dispose(); this.lines.geometry = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(p, 3));
    }
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight, mid = [[(min.x + max.x) / 2, fy + Y * off * 0.95, 0, max.x - min.x], [fx + X * off * 0.95, (min.y + max.y) / 2, 0, max.y - min.y], [hx + ox * off, hy + oy * off, (min.z + max.z) / 2, max.z - min.z]];
    mid.forEach(([a, b, c, long], i) => { const q = new THREE.Vector3(a, b, c).project(this.camera), l = this.labels[i], t = `${Math.round(long)} mm`; if (l.textContent !== t) l.textContent = t; l.hidden = !this.open[i]; l.style.transform = `translate(-50%, -50%) translate(${((q.x + 1) / 2) * w}px, ${((1 - q.y) / 2) * h}px)`; });
  }

  /** Puts Bonk near the left corner, clear of the dimension line, in a round size. He faces where the camera starts. */
  stand() {
    if (!this.bonk) return;
    const none = !this.items.length, { min, max } = this.body ?? this.box, size = this.box.getSize(new THREE.Vector3()), v = this.view ?? [0.62, 0.62, 0.47], X = v[0] > 0 ? 1 : -1, Y = v[1] > 0 ? 1 : -1;
    if (!this.wide) this.wide = none ? 100 : roundTo(Math.max(size.x, size.y, size.z) * 0.26); const w = this.wide, out = Math.max(size.x, size.y, size.z) * 0.08 + w * 0.75, x = X > 0 ? max.x : min.x, y = Y > 0 ? max.y : min.y;
    if (none) this.spot.position.set(0, 0, 0); // on the left lies the side facing X or the one facing Y, depending on the quarter you look from
    else if (X * Y > 0) this.spot.position.set(x + X * out, y + (Y > 0 ? -1 : 1) * (max.y - min.y) * 0.84, 0); else this.spot.position.set(x + (X > 0 ? -1 : 1) * (max.x - min.x) * 0.84, y + Y * out, 0);
    this.spot.scale.setScalar(w); this.spot.rotation.z = Math.atan2(v[1], v[0]) + Math.PI / 2 + (none ? 0 : 0.18);
  }

  /** Stands back just far enough that every corner of every part is in the picture. */
  fit() {
    this.size(); this.still = true;
    this.mid = this.items.reduce((v, i) => v.add(i.mid), new THREE.Vector3()).divideScalar(this.items.length || 1); this.place(); this.gauge();
    const size = this.box.getSize(new THREE.Vector3()), r = Math.max(size.x, size.y, size.z) / 2, t = new THREE.Vector3((this.box.min.x + this.box.max.x) / 2, (this.box.min.y + this.box.max.y) / 2, size.z / 2);
    const back = new THREE.Vector3(...(this.view ?? [0.62, 0.62, 0.47])).normalize(), side = new THREE.Vector3(0, 0, 1).cross(back).normalize(), up = back.clone().cross(side), tan = Math.tan((this.camera.fov * Math.PI) / 360), tall = this.canvas.clientHeight || 1, high = tan * 0.94 * Math.max(0.3, 1 - (this.inset.top + this.inset.bottom) / tall), ruled = !!(this.body && this.measure && this.labels.length), wide = tan * (ruled ? Math.max(0.6, 0.94 - 70 / (this.canvas.clientWidth || 1)) : 0.92) * (this.camera.aspect || 1.6);
    const seen = []; for (const { g } of this.items) { const b = new THREE.Box3().setFromObject(g); for (let i = 0; i < 8; i++) seen.push(new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z)); }
    if (this.bonk) { const p = this.spot.position, w = this.wide; for (const x of [-0.52, 0.52]) for (const z of [0, this.items.length ? 0.85 : 1.35]) seen.push(new THREE.Vector3(p.x + side.x * x * w, p.y + side.y * x * w, z * w), new THREE.Vector3(p.x + back.x * w * 0.4, p.y + back.y * w * 0.4, 0)); }
    if (ruled) { const { min, max } = this.body, o = r * 0.32, X = back.x > 0, Y = back.y > 0; for (const x of [min.x - o, max.x + o]) for (const y of [min.y - o, max.y + o]) { const near = (x > min.x) === X, side = (y > min.y) === Y; if (near || side) seen.push(new THREE.Vector3(x, y, 0)); if (near !== side) seen.push(new THREE.Vector3(x, y, max.z)); } }
    if (!this.items.length) seen.push(new THREE.Vector3(150, -150, 0), new THREE.Vector3(-150, 150, 0), new THREE.Vector3(0, 0, 170));
    let d = 0, sx = [Infinity, -Infinity], sy = [Infinity, -Infinity];
    for (const p of seen) { const q = p.clone().sub(t); sx = [Math.min(sx[0], q.dot(side)), Math.max(sx[1], q.dot(side))]; sy = [Math.min(sy[0], q.dot(up)), Math.max(sy[1], q.dot(up))]; }
    if (seen.length) t.addScaledVector(side, (sx[0] + sx[1]) / 2).addScaledVector(up, (sy[0] + sy[1]) / 2);
    for (const p of seen) { const q = p.clone().sub(t); d = Math.max(d, q.dot(back) + Math.max(Math.abs(q.dot(side)) / wide, Math.abs(q.dot(up)) / high)); }
    d ||= r * 4; this.radius = r; this.controls.target.copy(t);
    this.camera.near = d / 60; this.camera.far = d * 25; this.camera.position.copy(t).addScaledVector(back, d); this.controls.minDistance = d * 0.12; this.controls.maxDistance = d * 4;
    this.sun.position.set(t.x + r * 1.2, t.y - r * 1.8, r * 5); this.sun.target.position.copy(t); this.rim.position.set(t.x - r * 3, t.y - r * 1.2, t.z + r * 1.6); this.rim.target.position.copy(t);
    this.sun.shadow.normalBias = Math.max(0.5, r * 0.004); // or big boards get stripes
    const s = this.sun.shadow.camera; s.left = s.bottom = -r * 2.4; s.right = s.top = r * 2.4; s.near = r * 0.2; s.far = r * 14; s.updateProjectionMatrix();
    this.floor.scale.setScalar(r * 14); this.grid.position.z = -r * 0.004; this.grid.scale.setScalar(r * 7); this.step = roundTo(r * 0.24); this.grid.material.uniforms.step.value = this.step; this.grid.material.uniforms.far.value = r * 5; this.controls.update(); this.size();
  }

  /** The machine as a .glb file: metres and y up, as that format wants. */
  async save() {
    const { GLTFExporter } = await import("./vendor/three/GLTFExporter.js"), out = new THREE.Group();
    this.paint(() => ""); const body = this.root.clone(true); // the copy has materials of its own, because the format has no bump maps
    body.traverse((o) => { if (o.material) { o.material = o.material.clone(); o.material.bumpMap = null; o.material.userData = {}; } if (o.userData.label) o.name = o.userData.label; o.userData = {}; });
    this.light(null); out.name = "machine"; out.rotation.x = -Math.PI / 2; out.scale.setScalar(0.001); out.add(body);
    return new GLTFExporter().parseAsync(out, { binary: true });
  }

  explode(k) { this.settling = 0; this.k = k; if (this.still) this.fit(); else this.place(); }

  /** `look` says for a part: "on" stands out, "new" glows a little, "dim" fades, "ghost" isn't there yet, "" is as it is. */
  paint(look) {
    for (const i of this.items) {
      const s = look(i.part); if (s === i.look) continue; i.look = s;
      const glow = { on: 0.35, new: 0.16 }[s] ?? 0, see = { dim: 0.22, ghost: 0.05 }[s] ?? 1;
      for (const m of i.mats) { const u = m.userData; m.emissive.setHex(glow ? 0xffbd2e : 0); m.emissiveIntensity = glow; m.transparent = see < 1 || u.transparent; m.opacity = u.opacity * see; m.depthWrite = see === 1 && u.depthWrite; }
      i.g.traverse((o) => { if (o.isMesh) o.castShadow = o.userData.shadow && s !== "ghost"; });
    }
    this.wake();
  }

  /** One part or several stand out. Nothing: back to how it was. */
  light(part) { const lit = [part ?? []].flat(); this.paint(lit.length ? (p) => (lit.includes(p) ? "on" : "dim") : this.base); }

  /** Only what is on the machine by now, with what goes on next glowing. Without arguments: the whole machine. */
  assemble(there, now) { this.ghosts = !!there; this.base = there ? (p) => (now.includes(p) ? "new" : there.includes(p) ? "" : "ghost") : () => ""; this.light(null); }

  size() { const { clientWidth: w, clientHeight: h } = this.canvas; if (!w || !h) return; this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.setViewOffset(w, h, 0, (this.inset.bottom - this.inset.top) / 2, w, h); this.wake(); }
  wake() { this.until = performance.now() + 600; if (!this.running && !document.hidden) { this.running = true; requestAnimationFrame(this.frame); } }

  frame(now) {
    this.controls.update(); const turn = this.k < 0.02 && this.props.length && !this.settling, moves = (this.settling && this.settle(now)) | (this.playing && this.lap(now)) | !!this.bonk?.update(now, !this.spin);
    if (turn) this.props.forEach(([p, way]) => (p.rotation.z += way * 0.02));
    this.rule(); this.renderer.render(this.scene, this.camera);
    const seen = this.canvas.getBoundingClientRect(), visible = seen.bottom > 0 && seen.top < innerHeight;
    if (!document.hidden && (now < this.until || moves || (turn && visible))) requestAnimationFrame(this.frame); else { this.running = false; if (turn && !document.hidden) addEventListener("scroll", () => this.wake(), { once: true, passive: true }); }
  }
}
