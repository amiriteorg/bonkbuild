// Draws the same solids the checks used. Millimetres, z up.
import * as THREE from "./vendor/three/three.module.js";
import { OrbitControls } from "./vendor/three/OrbitControls.js";
import { RoomEnvironment } from "./vendor/three/RoomEnvironment.js";

const LOOK = {
  frame: [0x2c303b, 0.62, 0], motor: [0xb9bec9, 0.3, 0.85], prop: [0xffbd2e, 0.4, 0], fc: [0x1d7a52, 0.5, 0.05], battery: [0x3a6fd8, 0.45, 0],
  radio: [0x23262e, 0.5, 0.1], receiver: [0x7b5bd6, 0.5, 0], compass: [0x176a8a, 0.5, 0.05], flow_sensor: [0x15181f, 0.35, 0.2], gnss: [0xd8d2c4, 0.55, 0],
  platform: [0x3a3f4c, 0.5, 0.1], addon: [0x176a8a, 0.5, 0.05], chassis: [0x3a3f4c, 0.55, 0], gearmotor: [0xd9b34a, 0.4, 0.5], driver: [0x1d7a52, 0.5, 0.05],
  mcu: [0x23262e, 0.5, 0.1], regulator: [0x176a8a, 0.5, 0.05], lidar: [0x15181f, 0.3, 0.3], range_sensor: [0x176a8a, 0.5, 0.05],
  arm: [0xf0efe9, 0.6, 0], servo: [0x23262e, 0.45, 0.1], servo_bus: [0x1d7a52, 0.5, 0.05], airframe: [0xe9e7e0, 0.75, 0], payload: [0xff7a59, 0.6, 0],
};

const MASK = { Black: 0x19191c, White: 0xf0f0f0, Green: 0x146432, Blue: 0x193c96, Red: 0xaa191e, Yellow: 0xe1b414, Purple: 0x501e6e }; // solder mask
const boards = new Set(["fc", "radio", "compass", "driver", "mcu", "regulator", "range_sensor", "servo_bus", "addon", "receiver"]);

function slab(l, w, h, r) {
  r = Math.min(r, l / 2.01, w / 2.01, h / 2.01);
  const s = new THREE.Shape(), a = l / 2 - r, b = w / 2 - r, bevel = Math.min(r * 0.6, h * 0.3);
  s.absarc(a, b, r - bevel, 0, Math.PI / 2); s.absarc(-a, b, r - bevel, Math.PI / 2, Math.PI);
  s.absarc(-a, -b, r - bevel, Math.PI, 1.5 * Math.PI); s.absarc(a, -b, r - bevel, 1.5 * Math.PI, 2 * Math.PI);
  const g = new THREE.ExtrudeGeometry(s, { depth: h - 2 * bevel, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 3, curveSegments: 8 });
  g.translate(0, 0, -(h - 2 * bevel) / 2);
  return g;
}
const upright = (g) => g.rotateX(Math.PI / 2);

function blades(d) {
  const g = new THREE.Group(), r = d / 2, s = new THREE.Shape();
  s.moveTo(0, -r * 0.05); s.bezierCurveTo(r * 0.3, -r * 0.2, r * 0.75, -r * 0.2, r, -r * 0.02);
  s.bezierCurveTo(r * 0.8, r * 0.1, r * 0.3, r * 0.08, 0, r * 0.05);
  const blade = new THREE.ExtrudeGeometry(s, { depth: Math.max(0.5, d * 0.012), bevelEnabled: false });
  for (let i = 0; i < 3; i++) { const m = new THREE.Mesh(blade); m.rotation.set(0.16, 0, 0); const p = new THREE.Group(); p.add(m); p.rotation.z = (i * 2 * Math.PI) / 3; g.add(p); }
  g.add(new THREE.Mesh(upright(new THREE.CylinderGeometry(d * 0.07, d * 0.07, d * 0.06, 24))));
  return g;
}

function duct(d, h) {
  const o = d / 2, i = o - 2.2, p = [[i + 1.2, -h / 2], [o, -h / 2], [o, h / 2 - 1.5], [o - 0.6, h / 2], [i - 0.6, h / 2], [i, h / 2 - 2], [i + 1.2, -h / 2]];
  const g = new THREE.Group();
  g.add(new THREE.Mesh(upright(new THREE.LatheGeometry(p.map(([x, y]) => new THREE.Vector2(x, y)), 72))));
  for (let k = 0; k < 3; k++) { const s = new THREE.Mesh(new THREE.BoxGeometry(i, 1.6, 1.8)); s.position.set(Math.cos(k * 2.0944) * i / 2, Math.sin(k * 2.0944) * i / 2, -h / 2 + 0.9); s.rotation.z = k * 2.0944; g.add(s); }
  return g;
}

export class View {
  constructor(canvas, { onHover, onPick }) {
    this.canvas = canvas; this.k = 0; this.spin = !matchMedia("(prefers-reduced-motion: reduce)").matches; this.lit = null;
    const r = (this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }));
    r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFShadowMap;
    this.scene = new THREE.Scene();
    this.scene.environment = new THREE.PMREMGenerator(r).fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.75;
    this.sun = new THREE.DirectionalLight(0xfff1d6, 2.4); this.sun.castShadow = true; this.sun.shadow.mapSize.set(2048, 2048); this.sun.shadow.normalBias = 0.5;
    this.scene.add(this.sun, this.sun.target);
    this.floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: 0.42 })); this.floor.receiveShadow = true; this.scene.add(this.floor);
    this.camera = new THREE.PerspectiveCamera(32, 1, 1, 20000); this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, canvas); this.controls.enableDamping = this.spin; this.controls.enablePan = false; this.controls.maxPolarAngle = 1.75; canvas.style.touchAction = "pan-y";
    this.controls.addEventListener("change", () => this.wake());
    this.root = new THREE.Group(); this.scene.add(this.root); this.items = []; this.props = [];
    const ray = new THREE.Raycaster(), at = new THREE.Vector2();
    const hit = (e) => { const b = canvas.getBoundingClientRect(); at.set(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2); ray.setFromCamera(at, this.camera);
      let o = ray.intersectObject(this.root, true)[0]?.object; while (o && !o.userData.part) o = o.parent; return o?.userData ?? null; };
    canvas.addEventListener("pointermove", (e) => { if (!e.buttons) { const h = hit(e); this.light(h?.part ?? null); onHover(h); } });
    canvas.addEventListener("pointerleave", () => { this.light(null); onHover(null); });
    canvas.addEventListener("click", (e) => { const h = hit(e); if (h) onPick(h); });
    canvas.addEventListener("keydown", (e) => { const d = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[e.key]; if (!d) return; e.preventDefault(); this.orbit(...d); });
    new ResizeObserver(() => this.size()).observe(canvas);
    document.addEventListener("visibilitychange", () => this.wake());
    this.frame = this.frame.bind(this);
  }

  orbit(az, pol) {
    const o = this.camera.position.clone().sub(this.controls.target), q = new THREE.Spherical();
    o.set(o.x, o.z, -o.y); q.setFromVector3(o); q.theta += az; q.phi = Math.min(1.7, Math.max(0.1, q.phi + pol)); o.setFromSpherical(q);
    this.camera.position.set(o.x, -o.z, o.y).add(this.controls.target); this.wake();
  }

  /** `meshes` are parts with a true shape, already in place: {id, color, points, faces}. */
  show(solids, category, meshes = []) {
    this.root.traverse((o) => { o.geometry?.dispose(); o.material?.dispose?.(); }); this.root.clear(); this.items = []; this.props = [];
    const shaped = new Set(meshes.map((m) => m.id));
    for (const s of solids) {
      if (s.part_id === "wiring" || shaped.has(s.part_id)) continue;
      const cat = s.part_id === "payload" ? "payload" : category[s.part_id] ?? "frame", [l, w, h] = s.size;
      const isProp = s.label === "Prop", key = isProp ? "prop" : s.label === "Motor" && cat !== "motor" ? "motor" : /wheel|track$/.test(s.label) ? "radio" : cat;
      const [color, roughness, metalness] = key.startsWith("made ") ? [MASK[key.slice(5)] ?? MASK.Black, 0.5, 0.05] : LOOK[key] ?? LOOK.frame, mat = new THREE.MeshStandardMaterial({ color, roughness, metalness });
      let body = new THREE.Group();
      if (isProp) { body = blades(l); if (this.spin) this.props.push(body); }
      else if (s.shape === "duct") body = duct(l, h);
      else if (s.shape === "cylinder") { body.add(new THREE.Mesh(upright(new THREE.CylinderGeometry(l / 2, l / 2, h, 56)))); if (s.label === "Motor") { const c = new THREE.Mesh(upright(new THREE.CylinderGeometry(l * 0.08, l * 0.08, h * 1.5, 12))); c.position.z = h * 0.25; body.add(c); } }
      else if (/wheel$/.test(s.label)) body.add(new THREE.Mesh(new THREE.CylinderGeometry(l / 2, l / 2, w, 56)));
      else if (/track$/.test(s.label)) { const g = slab(l, h, w, h / 2); g.rotateX(Math.PI / 2); body.add(new THREE.Mesh(g)); }
      else if (s.label === "AA cell") body.add(new THREE.Mesh(new THREE.CylinderGeometry(l / 2, l / 2, w, 28)));
      else if (boards.has(cat) && s.label !== "Payload") {
        const t = Math.min(1.6, h * 0.5), base = new THREE.Mesh(slab(l, w, t, Math.min(l, w) * 0.09)); base.position.z = -h / 2 + t / 2; body.add(base);
        const k = Math.min(1.8, Math.max(0.5, h - t)), chip = new THREE.MeshStandardMaterial({ color: 0x0c0d11, roughness: 0.4, metalness: 0.1 });
        for (const [x, y, a, b] of [[0, 0, 0.34, 0.34], [0.3, 0.28, 0.16, 0.14], [-0.31, -0.27, 0.14, 0.2]]) { const c = new THREE.Mesh(new THREE.BoxGeometry(l * a, w * b, k), chip); c.position.set(l * x, w * y, -h / 2 + t + k / 2); c.userData.own = true; body.add(c); }
      } else body.add(new THREE.Mesh(slab(l, w, h, Math.min(l, w, h) * (cat === "battery" ? 0.24 : cat === "airframe" ? 0.45 : 0.18))));
      body.traverse((o) => { if (o.isMesh) { if (!o.userData.own) o.material = mat; o.castShadow = o.receiveShadow = true; } });
      const g = new THREE.Group(); g.add(body); g.rotation.set(0, (s.pitch_deg * Math.PI) / 180, (s.yaw_deg * Math.PI) / 180, "ZYX");
      g.userData = { part: s.part_id, label: s.label }; this.root.add(g); this.items.push({ g, mat, pos: new THREE.Vector3(...s.pos), part: s.part_id });
    }
    for (const m of meshes) {
      let g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(m.points, 3)); g.setIndex(m.faces);
      g = g.toNonIndexed(); g.computeVertexNormals(); // flat faces: these are CAD solids with real edges
      const box = new THREE.Box3().setFromBufferAttribute(g.getAttribute("position")), pos = solids.find((s) => s.part_id === m.id), at = pos ? new THREE.Vector3(...pos.pos) : box.getCenter(new THREE.Vector3());
      g.translate(-at.x, -at.y, -at.z);
      const mat = new THREE.MeshStandardMaterial({ color: m.color, roughness: 0.62, metalness: 0 }), mesh = new THREE.Mesh(g, mat), group = new THREE.Group(); mesh.castShadow = mesh.receiveShadow = true;
      group.add(mesh); group.userData = { part: m.id, label: m.label ?? m.id }; this.root.add(group); this.items.push({ g: group, mat, pos: at, part: m.id });
    }
    this.fit();
  }

  place() {
    const c = this.mid;
    for (const { g, pos } of this.items) g.position.set(pos.x + (pos.x - c.x) * 0.55 * this.k, pos.y + (pos.y - c.y) * 0.55 * this.k, pos.z + (pos.z - c.z) * 2.6 * this.k);
    this.root.position.z = 0; this.root.updateMatrixWorld(true); const b = new THREE.Box3().setFromObject(this.root); this.root.position.z = -b.min.z; this.box = b; this.wake();
  }

  fit() {
    this.mid = this.items.reduce((v, i) => v.add(i.pos), new THREE.Vector3()).divideScalar(this.items.length || 1); this.place();
    const size = this.box.getSize(new THREE.Vector3()), r = Math.max(size.x, size.y, size.z) / 2, t = new THREE.Vector3((this.box.min.x + this.box.max.x) / 2, (this.box.min.y + this.box.max.y) / 2, size.z / 2);
    this.radius = r; this.controls.target.copy(t); const narrow = Math.min(1, (this.camera.aspect || 1.6) / 1.25), d = (r * 3.7) / narrow;
    this.camera.near = r / 20; this.camera.far = r * 60; this.camera.position.set(t.x + d * 0.62, t.y + d * 0.62, t.z + d * 0.47); this.controls.minDistance = r * 1.5; this.controls.maxDistance = r * 14;
    this.sun.position.set(t.x + r * 1.2, t.y - r * 1.8, r * 5); this.sun.target.position.copy(t); const s = this.sun.shadow.camera; s.left = s.bottom = -r * 2.4; s.right = s.top = r * 2.4; s.near = r * 0.2; s.far = r * 14; s.updateProjectionMatrix();
    this.floor.scale.setScalar(r * 14); this.controls.update(); this.size();
  }

  explode(k) { this.k = k; this.place(); }

  light(part) {
    if (part === this.lit) return; this.lit = part;
    for (const i of this.items) { const on = part && i.part === part; i.mat.emissive.setHex(on ? 0xffbd2e : 0); i.mat.emissiveIntensity = on ? 0.42 : 0; i.mat.transparent = !!part && !on; i.mat.opacity = part && !on ? 0.28 : 1; }
    this.wake();
  }

  size() { const { clientWidth: w, clientHeight: h } = this.canvas; if (!w || !h) return; this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); this.wake(); }
  wake() { this.until = performance.now() + 600; if (!this.running && !document.hidden) { this.running = true; requestAnimationFrame(this.frame); } }

  frame(now) {
    this.controls.update(); const turn = this.k < 0.02 && this.props.length;
    if (turn) this.props.forEach((p, i) => (p.rotation.z += (i === 1 || i === 2 ? 1 : -1) * 0.02));
    this.renderer.render(this.scene, this.camera);
    const seen = this.canvas.getBoundingClientRect(), visible = seen.bottom > 0 && seen.top < innerHeight;
    if (!document.hidden && (now < this.until || (turn && visible))) requestAnimationFrame(this.frame); else { this.running = false; if (turn && !document.hidden) addEventListener("scroll", () => this.wake(), { once: true, passive: true }); }
  }
}
