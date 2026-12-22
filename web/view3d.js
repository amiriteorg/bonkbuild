// Draws the machine that bonkbuild/looks describes. Millimetres, z up.
import * as THREE from "./vendor/three/three.module.js";
import { OrbitControls } from "./vendor/three/OrbitControls.js";
import { RoomEnvironment } from "./vendor/three/RoomEnvironment.js";
import { build, material } from "./shapes.js";

export class View {
  constructor(canvas, { onHover, onPick }) {
    this.canvas = canvas; this.k = 0; this.spin = !matchMedia("(prefers-reduced-motion: reduce)").matches; this.base = () => ""; this.still = true;
    const r = (this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }));
    r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.toneMapping = THREE.NeutralToneMapping; r.toneMappingExposure = 1; // keeps wire and label colours true
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap;
    this.scene = new THREE.Scene();
    this.scene.environment = new THREE.PMREMGenerator(r).fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.62;
    this.sun = new THREE.DirectionalLight(0xfff4e2, 2.1); this.sun.castShadow = true; this.sun.shadow.mapSize.set(2048, 2048); this.sun.shadow.normalBias = 0.5;
    this.rim = new THREE.DirectionalLight(0xcfe0ff, 1.7); // from behind, so black parts stand out from a dark page
    this.scene.add(this.sun, this.sun.target, this.rim, this.rim.target);
    this.floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: 0.42 })); this.floor.receiveShadow = true; this.scene.add(this.floor);
    this.camera = new THREE.PerspectiveCamera(32, 1, 1, 20000); this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, canvas); this.controls.enableDamping = this.spin; this.controls.enablePan = false; this.controls.maxPolarAngle = 1.75; canvas.style.touchAction = "pan-y";
    this.controls.addEventListener("change", () => this.wake()); this.controls.addEventListener("start", () => { this.still = false; }); // from here on the visitor holds the camera
    this.root = new THREE.Group(); this.scene.add(this.root); this.items = []; this.props = [];
    const ray = new THREE.Raycaster(), at = new THREE.Vector2();
    const hit = (e) => { const b = canvas.getBoundingClientRect(); at.set(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2); ray.setFromCamera(at, this.camera);
      let o = ray.intersectObject(this.root, true)[0]?.object; while (o && !o.userData.part) o = o.parent; return o?.userData ?? null; };
    canvas.addEventListener("pointermove", (e) => { if (!e.buttons) { const h = hit(e); this.light(h?.part ?? null); onHover(h); } });
    canvas.addEventListener("pointerleave", () => { this.light(null); onHover(null); });
    canvas.addEventListener("click", (e) => { const h = hit(e); if (h) onPick(h); });
    canvas.addEventListener("keydown", (e) => { const d = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[e.key]; if (!d) return; e.preventDefault(); this.orbit(...d); });
    new ResizeObserver(() => { if (this.still && this.items.length) this.fit(); else this.size(); }).observe(canvas);
    document.addEventListener("visibilitychange", () => this.wake());
    this.frame = this.frame.bind(this);
  }

  orbit(az, pol) {
    const o = this.camera.position.clone().sub(this.controls.target), q = new THREE.Spherical();
    o.set(o.x, o.z, -o.y); q.setFromVector3(o); q.theta += az; q.phi = Math.min(1.7, Math.max(0.1, q.phi + pol)); o.setFromSpherical(q);
    this.camera.position.set(o.x, -o.z, o.y).add(this.controls.target); this.wake();
  }

  /** `model` is what the engine's "model" call returns: items that share drawings, and the materials they use. */
  async show(model) {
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
      this.root.add(g); const pos = new THREE.Vector3(...i.pos); this.items.push({ g, mats, look: "", pos, mid: pos.clone().add(new THREE.Vector3(0, 0, i.mid ?? 0)), part: i.part });
    }
    this.base = () => ""; this.view = model.view; this.fit(); return true;
  }

  place() {
    const c = this.mid;
    for (const { g, pos, mid } of this.items) g.position.set(pos.x + (mid.x - c.x) * 0.55 * this.k, pos.y + (mid.y - c.y) * 0.55 * this.k, pos.z + (mid.z - c.z) * 2.6 * this.k);
    this.root.position.z = 0; this.root.updateMatrixWorld(true); const b = new THREE.Box3().setFromObject(this.root); this.root.position.z = -b.min.z; this.root.updateMatrixWorld(true); this.box = b.translate(this.root.position); this.wake();
  }

  /** Stands back just far enough that every corner of every part is in the picture. */
  fit() {
    this.size(); this.still = true;
    this.mid = this.items.reduce((v, i) => v.add(i.mid), new THREE.Vector3()).divideScalar(this.items.length || 1); this.place();
    const size = this.box.getSize(new THREE.Vector3()), r = Math.max(size.x, size.y, size.z) / 2, t = new THREE.Vector3((this.box.min.x + this.box.max.x) / 2, (this.box.min.y + this.box.max.y) / 2, size.z / 2);
    const back = new THREE.Vector3(...(this.view ?? [0.62, 0.62, 0.47])).normalize(), side = new THREE.Vector3(0, 0, 1).cross(back).normalize(), up = back.clone().cross(side), high = Math.tan((this.camera.fov * Math.PI) / 360) * 0.86, wide = high * (this.camera.aspect || 1.6);
    const seen = []; for (const { g } of this.items) { const b = new THREE.Box3().setFromObject(g); for (let i = 0; i < 8; i++) seen.push(new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z)); }
    let d = 0, sx = [Infinity, -Infinity], sy = [Infinity, -Infinity];
    for (const p of seen) { const q = p.clone().sub(t); sx = [Math.min(sx[0], q.dot(side)), Math.max(sx[1], q.dot(side))]; sy = [Math.min(sy[0], q.dot(up)), Math.max(sy[1], q.dot(up))]; }
    if (seen.length) t.addScaledVector(side, (sx[0] + sx[1]) / 2).addScaledVector(up, (sy[0] + sy[1]) / 2);
    for (const p of seen) { const q = p.clone().sub(t); d = Math.max(d, q.dot(back) + Math.max(Math.abs(q.dot(side)) / wide, Math.abs(q.dot(up)) / high)); }
    d ||= r * 4; this.radius = r; this.controls.target.copy(t);
    this.camera.near = d / 60; this.camera.far = d * 25; this.camera.position.copy(t).addScaledVector(back, d); this.controls.minDistance = d * 0.12; this.controls.maxDistance = d * 4;
    this.sun.position.set(t.x + r * 1.2, t.y - r * 1.8, r * 5); this.sun.target.position.copy(t); this.rim.position.set(t.x - r * 3, t.y - r * 1.2, t.z + r * 1.6); this.rim.target.position.copy(t);
    const s = this.sun.shadow.camera; s.left = s.bottom = -r * 2.4; s.right = s.top = r * 2.4; s.near = r * 0.2; s.far = r * 14; s.updateProjectionMatrix();
    this.floor.scale.setScalar(r * 14); this.controls.update(); this.size();
  }

  /** The machine as a .glb file: metres and y up, as that format wants. */
  async save() {
    const { GLTFExporter } = await import("./vendor/three/GLTFExporter.js"), out = new THREE.Group();
    this.paint(() => ""); const body = this.root.clone(true); // the copy has materials of its own, because the format has no bump maps
    body.traverse((o) => { if (o.material) { o.material = o.material.clone(); o.material.bumpMap = null; o.material.userData = {}; } if (o.userData.label) o.name = o.userData.label; o.userData = {}; });
    this.light(null); out.name = "machine"; out.rotation.x = -Math.PI / 2; out.scale.setScalar(0.001); out.add(body);
    return new GLTFExporter().parseAsync(out, { binary: true });
  }

  explode(k) { this.k = k; if (this.still) this.fit(); else this.place(); }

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
  assemble(there, now) { this.base = there ? (p) => (now.includes(p) ? "new" : there.includes(p) ? "" : "ghost") : () => ""; this.light(null); }

  size() { const { clientWidth: w, clientHeight: h } = this.canvas; if (!w || !h) return; this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); this.wake(); }
  wake() { this.until = performance.now() + 600; if (!this.running && !document.hidden) { this.running = true; requestAnimationFrame(this.frame); } }

  frame(now) {
    this.controls.update(); const turn = this.k < 0.02 && this.props.length;
    if (turn) this.props.forEach(([p, way]) => (p.rotation.z += way * 0.02));
    this.renderer.render(this.scene, this.camera);
    const seen = this.canvas.getBoundingClientRect(), visible = seen.bottom > 0 && seen.top < innerHeight;
    if (!document.hidden && (now < this.until || (turn && visible))) requestAnimationFrame(this.frame); else { this.running = false; if (turn && !document.hidden) addEventListener("scroll", () => this.wake(), { once: true, passive: true }); }
  }
}
