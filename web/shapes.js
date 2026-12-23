// Turns the shapes of bonkbuild/looks/kit.py into triangles. Millimetres, z up. Shapes of one material end up in one mesh.
import * as THREE from "./vendor/three/three.module.js";
import { toCreasedNormals } from "./vendor/three/BufferGeometryUtils.js";

const RAD = Math.PI / 180, V2 = (p) => new THREE.Vector2(p[0], p[1]);

function path(o, P = THREE.Path) {
  const s = new P();
  if (o.c) s.absarc(o.c[0], o.c[1], o.c[2], 0, Math.PI * 2, false);
  else s.setFromPoints(o.map(V2));
  return s;
}
const fine = (o) => (o.c ? Math.min(64, Math.max(10, Math.round(10 + o.c[2] * 2.2))) : 12);

function lathe(profile, n) {
  const g = new THREE.LatheGeometry(profile.map(V2), n);
  g.rotateX(Math.PI / 2); // about y becomes about z
  return crease(g, 38);
}
const crease = (g, deg) => { const c = toCreasedNormals(g, deg * RAD); if (c !== g) g.dispose(); return c; };

function ext(s) {
  const { o, h = [], t, b = 0, wrap } = s;
  if (o.c && h.length < 2 && !wrap && (!h[0] || (h[0].c && Math.hypot(h[0].c[0] - o.c[0], h[0].c[1] - o.c[1]) < 1e-6))) {
    const r = o.c[2], i = h[0]?.c[2] ?? 0, k = Math.min(b, t / 2.01, r - i);
    const p = i ? [[i, 0], [r - k, 0], [r, k], [r, t - k], [r - k, t], [i, t], [i, 0]] : [[0, 0], [r - k, 0], [r, k], [r, t - k], [r - k, t], [0, t]];
    const g = lathe(p.filter((q, j) => !j || q[0] !== p[j - 1][0] || q[1] !== p[j - 1][1]), fine(o)); g.translate(o.c[0], o.c[1], 0); return g;
  }
  const shape = path(o, THREE.Shape); shape.holes = h.map((x) => path(x));
  const k = Math.min(b, t / 2.01), many = h.length > 30;
  let g = new THREE.ExtrudeGeometry(shape, { depth: t - 2 * k, bevelEnabled: k > 0, bevelThickness: k, bevelSize: k, bevelOffset: -k, bevelSegments: k > 0.4 ? 3 : 1, curveSegments: many ? 5 : Math.min(24, fine(o.c ? o : h.find((x) => x.c) ?? o)) });
  if (k) g.translate(0, 0, k);
  if (wrap) { const p = g.attributes.position; for (let i = 0; i < p.count; i++) { const a = p.getX(i) / wrap, r = wrap + p.getZ(i), z = p.getY(i); p.setXYZ(i, r * Math.cos(a), r * Math.sin(a), z); } g.deleteAttribute("normal"); }
  return o.c || o.length > 8 || h.length || wrap ? crease(g, 32) : (g.computeVertexNormals(), g);
}

function loft(s) {
  const r = s.r, n = r[0].length, pts = [], idx = [];
  for (const one of r) for (const p of one) pts.push(...p);
  for (let i = 0; i + 1 < r.length; i++) for (let j = 0; j < n; j++) { const a = i * n + j, b = i * n + ((j + 1) % n); idx.push(a, b, a + n, b, b + n, a + n); }
  for (const [one, at, flip] of [[r[0], 0, true], [r.at(-1), (r.length - 1) * n, false]]) {
    // flatten the end onto the plane it lies in
    const v = one.map((p) => new THREE.Vector3(...p)), m = new THREE.Vector3(); let k = -1, c = new THREE.Vector3();
    for (let i = 0; i < n; i++) { const a = v[i], b = v[(i + 1) % n]; m.x += (a.y - b.y) * (a.z + b.z); m.y += (a.z - b.z) * (a.x + b.x); m.z += (a.x - b.x) * (a.y + b.y); }
    if (m.length() < 1e-9) continue;
    c = [Math.abs(m.x), Math.abs(m.y), Math.abs(m.z)]; k = c.indexOf(Math.max(...c));
    const flat = v.map((p) => (k === 0 ? new THREE.Vector2(p.y, p.z) : k === 1 ? new THREE.Vector2(p.z, p.x) : new THREE.Vector2(p.x, p.y)));
    const out = [m.x, m.y, m.z][k] > 0;
    for (const f of THREE.ShapeUtils.triangulateShape(flat, [])) { const t = THREE.ShapeUtils.isClockWise(flat) === out ? [f[0], f[2], f[1]] : f; idx.push(...(flip ? [t[0], t[2], t[1]] : t).map((i) => i + at)); }
  }
  let vol = 0; const p = (i) => new THREE.Vector3(pts[3 * i], pts[3 * i + 1], pts[3 * i + 2]);
  for (let i = 0; i < (r.length - 1) * n * 6; i += 3) vol += p(idx[i]).dot(p(idx[i + 1]).cross(p(idx[i + 2])));
  if (vol < 0) for (let i = 0; i < idx.length; i += 3) [idx[i + 1], idx[i + 2]] = [idx[i + 2], idx[i + 1]];
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3)); g.setIndex(idx);
  return crease(g, 45);
}

function tube(s) {
  const v = s.p.map((p) => new THREE.Vector3(...p)), thin = s.d < 1.3;
  const c = s.sharp || v.length < 3 ? new THREE.CurvePath() : new THREE.CatmullRomCurve3(v, false, "centripetal");
  if (c instanceof THREE.CurvePath) for (let i = 1; i < v.length; i++) c.add(new THREE.LineCurve3(v[i - 1], v[i]));
  return new THREE.TubeGeometry(c, s.sharp || v.length < 3 ? v.length - 1 : Math.min(v.length * 2, 160), s.d / 2, thin ? 6 : 10).toNonIndexed();
}

// ---------------------------------------------------------------- open models, loaded when a machine needs them
let index; const packs = {};
async function load(shapes) {
  const names = new Set(); (function walk(a) { for (const s of a) s.k === "set" ? walk(s.s) : s.k === "mesh" && names.add(s.n.split("/")[0]); })(shapes);
  if (!names.size) return;
  const get = async (u, how) => { const r = await fetch(new URL(u, import.meta.url)); if (!r.ok) throw new Error(`${u}: ${r.status}`); return r[how](); };
  index ??= await get("./models/index.json", "json");
  await Promise.all([...names].map(async (n) => { packs[n] ??= await get(`./models/${n}.bin`, "arrayBuffer"); }));
}
function mesh(s) {
  const [pack, name] = s.n.split("/"), e = index[pack].meshes[name], buf = packs[pack], q = new Uint16Array(buf, e.at, e.v * 3), pts = new Float32Array(e.v * 3);
  for (let i = 0; i < pts.length; i++) pts[i] = (q[i] * e.step + e.min[i % 3]) * (s.size || 1);
  const at = e.at + Math.ceil((e.v * 6) / 4) * 4, g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pts, 3)); g.setIndex(new THREE.BufferAttribute(e.wide ? new Uint32Array(buf, at, e.f * 3) : new Uint16Array(buf, at, e.f * 3), 1));
  return crease(g, 35);
}
function tri(s) { const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(s.v, 3)); g.setIndex(s.f); return crease(g, 28); }
const MAKE = { ext, tri, rev: (s) => lathe([...s.p, s.p[0]], Math.min(96, Math.max(20, Math.round(16 + Math.max(...s.p.map((p) => p[0])) * 2)))), loft, tube, mesh };

const matrix = (a) => new THREE.Matrix4().compose(new THREE.Vector3(a[0], a[1], a[2]), new THREE.Quaternion().setFromEuler(new THREE.Euler((a[3] ?? 0) * RAD, (a[4] ?? 0) * RAD, (a[5] ?? 0) * RAD)), new THREE.Vector3(1, 1, 1));

/** All shapes of one drawing as [{m, g}], one per material, and the words on it as one more with a picture. */
export async function build(shapes, table) {
  await load(shapes);
  const by = new Map(), words = [];
  (function walk(list, base) {
    for (const s of list) {
      const at = (s.at ?? [[0, 0, 0]]).map((a) => base.clone().multiply(matrix(a)));
      if (s.k === "set") { for (const m of at) walk(s.s, m); continue; }
      if (s.k === "text") { for (const m of at) words.push([s, m]); continue; }
      const g = MAKE[s.k](s), pos = g.attributes.position, nor = g.attributes.normal, out = by.get(s.m) ?? by.set(s.m, []).get(s.m), v = new THREE.Vector3();
      for (const m of at) {
        const p = new Float32Array(pos.count * 3), n = new Float32Array(pos.count * 3), nm = new THREE.Matrix3().getNormalMatrix(m);
        for (let i = 0; i < pos.count; i++) { v.fromBufferAttribute(pos, i).applyMatrix4(m).toArray(p, i * 3); v.fromBufferAttribute(nor, i).applyMatrix3(nm).normalize().toArray(n, i * 3); }
        out.push([p, n]);
      }
      g.dispose();
    }
  })(shapes, new THREE.Matrix4());
  const parts = [...by].map(([m, list]) => {
    const size = list.reduce((a, [p]) => a + p.length, 0), p = new Float32Array(size), n = new Float32Array(size); let k = 0;
    for (const [a, b] of list) { p.set(a, k); n.set(b, k); k += a.length; }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(p, 3)); g.setAttribute("normal", new THREE.BufferAttribute(n, 3));
    if (typeof table[m]?.[3] === "string") g.setAttribute("uv", new THREE.BufferAttribute(boxed(p, n), 2));
    return { m, g };
  });
  if (words.length) parts.push(print(words, table));
  return parts;
}

/** Pattern coordinates in mm, taken from whichever axis a face looks along. */
function boxed(p, n) {
  const uv = new Float32Array((p.length / 3) * 2);
  for (let i = 0; i < p.length / 3; i++) { const [x, y, z] = [0, 1, 2].map((k) => Math.abs(n[3 * i + k])), a = x > y && x > z ? 1 : 0, b = z >= x && z >= y ? 1 : 2; uv[2 * i] = p[3 * i + a]; uv[2 * i + 1] = p[3 * i + b]; }
  return uv;
}

/** Everything printed on a part, on one picture. */
function print(words, table) {
  const c = document.createElement("canvas"), x = c.getContext("2d"), H = 56, W = 1024, font = `600 ${H * 0.72}px ui-sans-serif, system-ui, "Helvetica Neue", Arial, sans-serif`;
  const seen = new Map(); let cx = 0, cy = 0; x.font = font;
  for (const [s] of words) { const key = s.m + s.s; if (seen.has(key)) continue; const w = Math.min(W, Math.ceil(x.measureText(s.s).width) + 8); if (cx + w > W) { cx = 0; cy += H; } seen.set(key, [cx, cy, w, s]); cx += w; }
  c.width = W; c.height = THREE.MathUtils.ceilPowerOfTwo(cy + H); x.font = font; x.textBaseline = "middle";
  for (const [px, py, , s] of seen.values()) { x.fillStyle = `#${new THREE.Color((table[s.m] ?? [0xffffff])[0]).getHexString()}`; x.fillText(s.s, px + 4, py + H / 2 + 2); }
  const p = [], n = [], uv = [], v = new THREE.Vector3();
  for (const [s, m] of words) {
    const [px, py, w] = seen.get(s.m + s.s), h = (s.z / 0.72) * 1.0, l = (h * w) / H, nm = new THREE.Matrix3().getNormalMatrix(m), up = new THREE.Vector3(0, 0, 1).applyMatrix3(nm).normalize();
    const R = s.wrap, cut = R ? Math.max(2, Math.ceil(l / R / 0.2)) : 1; // on a round surface the word bends with it
    for (let k = 0; k < cut; k++) for (const [i, b] of [[0, -1], [1, -1], [1, 1], [0, -1], [1, 1], [0, 1]]) {
      const a = (k + i) / cut, x = (a - 0.5) * l, q = R ? x / R : 0;
      p.push(...v.set(R ? R * Math.sin(q) : x, (b * h) / 2, R ? R * (Math.cos(q) - 1) : 0).applyMatrix4(m).toArray()); n.push(...(R ? new THREE.Vector3(Math.sin(q), 0, Math.cos(q)).applyMatrix3(nm).normalize() : up).toArray()); uv.push((px + a * w) / W, 1 - (py + ((1 - b) / 2) * H) / c.height);
    }
  }
  const g = new THREE.BufferGeometry(), t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  g.setAttribute("position", new THREE.Float32BufferAttribute(p, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(n, 3)); g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  return { m: "", g, picture: t };
}

// ---------------------------------------------------------------- patterns
const patterns = {};
function pattern(kind) {
  if (patterns[kind]) return patterns[kind];
  const c = document.createElement("canvas"), x = c.getContext("2d"); let mm;
  if (kind === "carbon") { // 2/2 twill, 2 mm tows
    c.width = c.height = 128; mm = 8; const u = 32;
    for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { const over = (i + j) % 4 < 2, g = over ? x.createLinearGradient(0, j * u, 0, j * u + u) : x.createLinearGradient(i * u, 0, i * u + u, 0), [a, b] = over ? ["#8d9096", "#e9ebee"] : ["#4f5257", "#8b8e94"]; g.addColorStop(0, a); g.addColorStop(0.5, b); g.addColorStop(1, a); x.fillStyle = g; x.fillRect(i * u, j * u, u, u); }
  } else if (kind === "wood") { // grain along x, so along the board
    c.width = c.height = 512; mm = 260; x.fillStyle = "#f1ece4"; x.fillRect(0, 0, 512, 512); let s = 11; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 190; i++) { const y = r() * 512, bend = r() * 9, at = r() * 6.28, dark = r(); x.strokeStyle = `rgba(${dark > 0.8 ? "118,82,44" : "156,120,78"},${0.1 + r() * 0.2})`; x.lineWidth = 0.6 + r() * (dark > 0.8 ? 1.4 : 3.4);
      for (const dy of [-512, 0, 512]) { x.beginPath(); for (let q = 0; q <= 512; q += 16) x.lineTo(q, y + dy + Math.sin(at + (q / 512) * 6.2832) * bend); x.stroke(); } }
  } else { // foam beads
    c.width = c.height = 256; mm = 26; x.fillStyle = "#c4c4c4"; x.fillRect(0, 0, 256, 256); let s = 7; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 900; i++) { const px = r() * 256, py = r() * 256, q = 3 + r() * 6, l = Math.round(150 + r() * 105); for (const dx of [-256, 0, 256]) for (const dy of [-256, 0, 256]) { x.fillStyle = `rgb(${l},${l},${l})`; x.beginPath(); x.arc(px + dx, py + dy, q, 0, 7); x.fill(); } }
  }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.setScalar(1 / mm); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return (patterns[kind] = t);
}

export function material([color, roughness, metalness, more] = [0x888888, 0.6, 0]) {
  const m = new THREE.MeshStandardMaterial({ color, roughness, metalness, side: THREE.DoubleSide });
  if (typeof more === "number") { m.transparent = true; m.opacity = more; m.depthWrite = false; }
  if (typeof more === "string") { m.map = pattern(more); if (more === "foam") { m.bumpMap = m.map; m.bumpScale = 0.6; } }
  return m;
}
