// Bonk, the dog from the logo, in 3D. He stands next to the machine as its scale figure and shows how the build went.
// He is worked out here from a few soft shapes, so there is no model to download. One unit is his width; x right, y up, z to the front.
import * as THREE from "./vendor/three/three.module.js";

const { PI, hypot, min, max, abs, exp, sin, cos } = Math, clamp = (x) => min(1, max(0, x)), soft = (x) => x * x * (3 - 2 * x);
const blend = (a, b, k) => { const h = clamp(0.5 + (0.5 * (b - a)) / k); return b * (1 - h) + a * h - k * h * (1 - h); };
const egg = (x, y, z, cx, cy, cz, rx, ry, rz) => { const a = (x - cx) / rx, b = (y - cy) / ry, c = (z - cz) / rz, k = hypot(a, b, c), l = hypot(a / rx, b / ry, c / rz); return l ? (k * (k - 1)) / l : -ry; };
function stick(x, y, z, ax, ay, az, bx, by, bz, r, s) { const dx = bx - ax, dy = by - ay, dz = bz - az, t = clamp(((x - ax) * dx + (y - ay) * dy + (z - az) * dz) / (dx * dx + dy * dy + dz * dz)); return hypot(x - ax - dx * t, y - ay - dy * t, z - az - dz * t) - (r + (s - r) * t); }

function head(x, y, z) {
  const s = abs(x);
  let d = blend(egg(x, y, z, 0, 0.215, 0, 0.5, 0.235, 0.4), egg(x, y, z, 0, 0.355, -0.01, 0.43, 0.285, 0.35), 0.13);
  d = blend(d, egg(x, y, z, 0, 0.27, 0.2, 0.25, 0.14, 0.2), 0.12); // the muzzle
  return blend(d, stick(s, y, z * 1.5, 0.28, 0.44, -0.02, 0.345, 0.655, -0.03, 0.135, 0.058), 0.06);
}
const MID = [0, 0.3, 0];
/** How far the skin is from the middle, looking that way. */
function skin(f, u) { let r = 1.1; for (let i = 0; i < 48; i++) { const d = f(MID[0] + u[0] * r, MID[1] + u[1] * r, MID[2] + u[2] * r); r -= d * 0.75; if (abs(d) < 0.0004) break; } return r; }

function body() {
  const W = 168, H = 120, p = new Float32Array((W + 1) * (H + 1) * 3), n = p.slice(), uv = new Float32Array((W + 1) * (H + 1) * 2), dent = p.slice(), idx = [], e = 0.002;
  for (let j = 0, i = 0; j <= H; j++) for (let k = 0; k <= W; k++, i++) {
    const t = (j / H) * PI, a = (k / W) * 2 * PI, u = [-sin(t) * sin(a), cos(t), -sin(t) * cos(a)], r = skin(head, u), x = MID[0] + u[0] * r, y = MID[1] + u[1] * r, z = MID[2] + u[2] * r;
    p.set([x, y, z], i * 3);
    const g = [head(x + e, y, z) - head(x - e, y, z), head(x, y + e, z) - head(x, y - e, z), head(x, y, z + e) - head(x, y, z - e)], l = hypot(...g) || 1; n.set(g.map((v) => v / l), i * 3);
    uv.set([x / 1.1 + 0.5, (y + 0.05) / 0.85], i * 2);
    const deep = -0.12 * exp(-((x - 0.02) ** 2 + (z * 0.9) ** 2) / 0.032) * soft(clamp((y - 0.34) / 0.24)), bulge = 0.02 * exp(-((hypot(x - 0.02, z) - 0.27) ** 2) / 0.006) * clamp((y - 0.4) / 0.15);
    dent.set([x * 0.045, deep + bulge - y * 0.05, z * 0.045], i * 3); // what the mallet does to him, as offsets
    if (j < H && k < W) { const q = i + W + 1; idx.push(i, q, i + 1, i + 1, q, q + 1); }
  }
  const g = new THREE.BufferGeometry(); g.setIndex(idx); g.setAttribute("position", new THREE.BufferAttribute(p, 3)); g.setAttribute("normal", new THREE.BufferAttribute(n, 3)); g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  g.morphAttributes.position = [new THREE.BufferAttribute(dent, 3)]; g.morphTargetsRelative = true;
  // normals of the dented shape, so that the light follows the dent
  const c = new THREE.BufferGeometry(); c.setIndex(idx); c.setAttribute("position", new THREE.BufferAttribute(p.map((v, i) => v + dent[i]), 3)); c.computeVertexNormals(); const m = c.attributes.normal.array, base = new THREE.BufferGeometry(); base.setIndex(idx); base.setAttribute("position", new THREE.BufferAttribute(p.slice(), 3)); base.computeVertexNormals();
  g.morphAttributes.normal = [new THREE.BufferAttribute(m.map((v, i) => v - base.attributes.normal.array[i]), 3)]; c.dispose(); base.dispose();
  return g;
}

/** Paint on a canvas in the dog's own measures: x -0.55 to 0.55, y -0.05 to 0.8. */
function paint(draw) {
  const c = document.createElement("canvas"); c.width = 1408; c.height = 1088; const g = c.getContext("2d"); g.setTransform(1280, 0, 0, -1280, 704, 1024); draw(g);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
const FUR = "#fb9806", CREAM = "#f7dcc0";
const face = (front) => (g) => {
  g.fillStyle = FUR; g.fillRect(-1, -1, 2, 2); g.fillStyle = CREAM; g.shadowColor = CREAM; g.shadowBlur = 3;
  g.beginPath(); g.moveTo(-0.7, -0.2); g.lineTo(-0.7, 0.2);
  if (front) { g.bezierCurveTo(-0.5, 0.2, -0.45, 0.37, -0.31, 0.36); g.bezierCurveTo(-0.23, 0.355, -0.2, 0.3, -0.16, 0.315); g.bezierCurveTo(-0.1, 0.335, -0.07, 0.395, 0.015, 0.395); g.bezierCurveTo(0.1, 0.395, 0.12, 0.31, 0.19, 0.31); g.bezierCurveTo(0.24, 0.31, 0.25, 0.36, 0.33, 0.355); g.bezierCurveTo(0.45, 0.35, 0.5, 0.2, 0.7, 0.2); } else { g.lineTo(-0.5, 0.17); g.bezierCurveTo(-0.3, 0.12, 0.3, 0.12, 0.5, 0.17); g.lineTo(0.7, 0.2); }
  g.lineTo(0.7, -0.2); g.fill();
  if (!front) return;
  for (const [x, a] of [[-0.155, 0.08], [0.175, 0.12]]) { g.beginPath(); g.ellipse(x, 0.5, 0.055, 0.032, a, 0, 7); g.fill(); }
  g.lineJoin = "round"; g.lineWidth = 0.03; g.strokeStyle = CREAM;
  for (const s of [-1, 1]) { g.beginPath(); g.moveTo(s * 0.335, 0.645); g.lineTo(s * 0.268, 0.59); g.lineTo(s * 0.352, 0.52); g.closePath(); g.fill(); g.stroke(); }
};
const wood = () => paint((g) => {
  g.fillStyle = "#b9733a"; g.fillRect(-1, -1, 2, 2); let s = 7; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 420; i++) { const x = r() * 1.2 - 0.6, y = r() * 0.9 - 0.1; g.strokeStyle = r() < 0.5 ? `rgba(120,62,22,${0.05 + r() * 0.13})` : `rgba(255,206,150,${0.04 + r() * 0.1})`; g.lineWidth = 0.001 + r() * 0.004; g.beginPath(); g.moveTo(x, y); g.bezierCurveTo(x + r() * 0.012, y + 0.1, x - r() * 0.012, y + 0.2, x + r() * 0.01 - 0.005, y + 0.12 + r() * 0.3); g.stroke(); }
});

const skinny = (color, more) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.46, clearcoat: 0.55, clearcoatRoughness: 0.28, ...more });
const turned = (pts, n = 56) => new THREE.LatheGeometry(pts.map(([x, y]) => new THREE.Vector2(x, y)), n);
function round(r, h, k, belly = 0) { const p = [[0, -h]]; for (let i = 0; i <= 8; i++) p.push([r - k + k * sin((i / 16) * PI), -h + k - k * cos((i / 16) * PI)]); for (let i = 1; i < 8; i++) p.push([r + belly * sin((i / 8) * PI), -h + k + (2 * (h - k) * i) / 8]); for (let i = 0; i <= 8; i++) p.push([r - k + k * cos((i / 16) * PI), h - k + k * sin((i / 16) * PI)]); p.push([0, h]); return turned(p); }

const spring = (t, f = 5, d = 5) => exp(-d * t) * cos(f * 2 * PI * t);

export class Bonk {
  constructor() {
    this.group = new THREE.Group(); this.tilt = new THREE.Group(); this.group.add(this.tilt); this.look = { x: 0, y: 0 }; this.seen = { x: 0, y: 0 }; this.mood = "ok"; this.t0 = -1e9; this.dent = 0; this.after = "ok"; this.stuck = [];
    const mesh = (g, m, to = this.tilt) => { const o = new THREE.Mesh(g, m); o.castShadow = o.receiveShadow = true; to.add(o); return o; };
    const g = body(), front = [], back = [], q = g.index.array, at = g.attributes.position.array;
    for (let i = 0; i < q.length; i += 3) (at[q[i] * 3 + 2] + at[q[i + 1] * 3 + 2] + at[q[i + 2] * 3 + 2] > 0.02 ? front : back).push(q[i], q[i + 1], q[i + 2]);
    g.setIndex([...front, ...back]); g.addGroup(0, front.length, 0); g.addGroup(front.length, back.length, 1);
    this.head = mesh(g, [skinny(0xffffff, { map: paint(face(true)) }), skinny(0xffffff, { map: paint(face(false)) })]); this.head.morphTargetInfluences = [0];
    const black = skinny(0x17120f, { roughness: 0.5, clearcoat: 0.25 }), on = (x, y) => { let z = 0.7; for (let i = 0; i < 60; i++) z -= head(x, y, z) * 0.7; return z; };
    /** Something that sits on his face, turned to follow the skin. */
    const stuck = (x, y) => { const o = new THREE.Group(), e = 0.01, z = on(x, y) + 0.005; o.position.set(x, y, z); this.stuck.push([o, y, z]); o.lookAt(o.position.clone().add(new THREE.Vector3(-(on(x + e, y) - on(x - e, y)) / (2 * e), -(on(x, y + e) - on(x, y - e)) / (2 * e), 1))); this.tilt.add(o); return o; };
    const dot = new THREE.SphereGeometry(0.034, 28, 20);
    this.eyes = [stuck(-0.165, 0.405), stuck(0.175, 0.405)]; this.dots = this.eyes.map((e) => { const o = mesh(dot, black, e); o.scale.z = 0.62; return o; });
    this.cross = new THREE.Group(); this.eyes[0].add(this.cross); for (const s of [-1, 1]) { const o = mesh(new THREE.CapsuleGeometry(0.023, 0.13, 8, 18), black, this.cross); o.rotation.z = (s * PI) / 4; o.scale.z = 0.8; o.position.z = 0.006 * s; }
    mesh(new THREE.SphereGeometry(0.046, 32, 24), black, stuck(0.01, 0.35)).scale.set(1.08, 0.7, 0.75);
    const mouth = stuck(0.01, 0.2); this.oh = mesh(new THREE.TorusGeometry(0.036, 0.0155, 18, 44), black, mouth); this.oh.scale.y = 1.4;
    this.smile = new THREE.Group(); this.tilt.add(this.smile);
    for (const s of [-1, 1]) { const c = []; for (let i = 0; i <= 10; i++) { const a = (i / 10) * PI, x = 0.01 + s * 0.05 * (1 - cos(a)) * 0.5 * 1.5, y = 0.262 - 0.045 * sin(a); c.push(new THREE.Vector3(x, y, on(x, y) + 0.002)); } const o = mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(c), 24, 0.0115, 12), black, this.smile); for (const e of [c[0], c[10]]) { const b = mesh(new THREE.SphereGeometry(0.0115, 12, 10), black, this.smile); b.position.copy(e); } o.receiveShadow = false; }
    const grain = skinny(0xffffff, { map: wood(), roughness: 0.5, clearcoat: 0.3 });
    this.mallet = new THREE.Group(); this.group.add(this.mallet); mesh(round(0.175, 0.175, 0.062, 0.012), grain, this.mallet);
    const h = mesh(turned([[0, -0.29], [0.05, -0.285], [0.056, -0.25], [0.078, 0.18], [0.077, 0.22], [0.062, 0.265], [0.034, 0.29], [0, 0.297]], 36), grain, this.mallet); h.rotation.z = -PI / 2; h.position.x = 0.42;
    const star = new THREE.Shape(); for (let i = 0; i < 10; i++) { const a = PI / 2 + (i * PI) / 5, r = i % 2 ? 0.036 : 0.066; star[i ? "lineTo" : "moveTo"](cos(a) * r, sin(a) * r); } star.closePath();
    const gold = skinny(0xffcb1c), sg = new THREE.ExtrudeGeometry(star, { depth: 0.012, bevelThickness: 0.02, bevelSize: 0.018, bevelSegments: 6, curveSegments: 4 }); sg.center();
    this.stars = [[-0.33, 0.86, 1.05, 0.2], [0.3, 0.98, 0.6, -0.3], [-0.12, 1.06, 0.5, 0.5]].map(([x, y, s, a]) => { const o = mesh(sg, gold, this.group); o.userData.to = [x, y, s, a]; return o; });
    this.dashes = [[-0.235, 0.775, 0.75], [-0.27, 0.71, 1.35]].map(([x, y, a]) => { const o = mesh(new THREE.CapsuleGeometry(0.013, 0.05, 6, 12), gold, this.group); o.position.set(x, y, 0.05); o.rotation.z = a; return o; });
    this.group.traverse((o) => { o.frustumCulled = false; }); this.update(0);
  }

  /** ok: all well. think: he sees the mallet coming. hit: bonk! and then `after`: ok shakes it off, no stays as in the logo. */
  feel(mood, after = "ok", now = performance.now()) { this.mood = mood; this.after = after; this.t0 = now; }

  /** Poses him for this moment. True while he still moves. */
  update(now, calm = false) {
    let t = max(0, (now - this.t0) / 1000), { mood, after } = this; const DROP = 0.13;
    if (calm) t = 99;
    const hit = mood === "hit" ? t - DROP : -1, struck = hit >= 0, no = mood === "hit" && after === "no" || mood === "no", woozy = no || (mood === "hit" && hit < 0.75 && !calm);
    // the mallet: x and y of its head, its turn, its size
    const up = { x: 0.2, y: 1.34, r: 1.25, s: 1 }, down = { x: 0.015, y: 0.705, r: 0.47, s: 1 }, go = (a, b, k) => ({ x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, r: a.r + (b.r - a.r) * k, s: a.s + (b.s - a.s) * k });
    let m = { ...down, s: 0 };
    if (mood === "think") { m = { ...up, s: clamp(t * 5) }; m.y += 0.035 * sin(t * 5.2); m.r += 0.1 * sin(t * 5.2 + 0.6); }
    if (mood === "hit") m = hit < 0 ? go(up, down, clamp(t / DROP) ** 2) : no ? { ...down, y: down.y + 0.05 * abs(sin(hit * 14)) * exp(-7 * hit) } : go(down, { x: 0.42, y: 1.15, r: 1.5, s: 0 }, soft(clamp((hit - 0.28) / 0.4)));
    if (mood === "no") m = down;
    this.mallet.visible = m.s > 0.01; this.mallet.position.set(m.x, m.y, 0.0); this.mallet.rotation.set(0, -0.12, m.r); this.mallet.scale.setScalar(max(0.01, m.s));
    this.dent = no ? 1 + (struck ? 0.7 * spring(hit) : 0) : struck ? (hit < 0.28 ? 1 + 0.5 * spring(hit) : spring(hit - 0.28, 3.2, 5)) : 0; if (calm && !no) this.dent = 0;
    this.head.morphTargetInfluences[0] = this.dent; const d = this.dent; for (const [o, y, z] of this.stuck) { o.position.z = z * (1 + 0.045 * d) + 0.004 * d; o.position.y = y * (1 - 0.05 * d); } this.tilt.scale.set(1 + 0.04 * d, 1 - 0.05 * d, 1 + 0.04 * d);
    for (let i = 0; i < this.stars.length; i++) { const o = this.stars[i], [x, y, s, a] = o.userData.to, keep = i === 0 && no, k = struck ? clamp(hit / 0.16) : 0, out = keep ? 1 : 1 - clamp((hit - 0.35 - i * 0.08) / 0.3), size = mood === "no" ? (i ? 0 : 1) : k * out; o.visible = size > 0.01; o.scale.setScalar(max(0.01, s * size * (keep && struck ? 1 + 0.4 * spring(hit) : 1))); const f = mood === "no" ? 1 : 0.55 + 0.45 * (1 - (1 - k) ** 3); o.position.set(x * f, 0.6 + (y - 0.6) * f, 0.06); o.rotation.set(0, 0.25, a + (keep ? 0 : hit * 3)); }
    for (const o of this.dashes) { o.visible = woozy && (struck || mood === "no"); o.scale.setScalar(struck ? clamp(hit / 0.12) || 0.01 : 1); }
    this.cross.visible = woozy && mood !== "think" && (struck || mood === "no"); this.dots[0].visible = !this.cross.visible; this.oh.visible = mood === "think" || no || woozy; this.smile.visible = !this.oh.visible;
    const big = mood === "think" ? 1.18 : 1;
    const to = mood === "think" ? { x: 0.25, y: 1 } : no ? { x: 0, y: 0 } : this.look; let moves = false;
    for (const k of ["x", "y"]) { const v = to[k] - this.seen[k]; if (abs(v) > 0.004) { this.seen[k] += v * (calm ? 1 : 0.16); moves = true; } }
    this.dots.forEach((o) => { o.position.set(this.seen.x * 0.02, this.seen.y * 0.02, 0); o.scale.set(big, big, 0.62); });
    this.tilt.rotation.set(-this.seen.y * 0.1, this.seen.x * 0.3, mood === "think" ? 0.03 * sin(t * 9) : 0);
    return !calm && (moves || mood === "think" || (mood === "hit" && t < 2.4));
  }
}
