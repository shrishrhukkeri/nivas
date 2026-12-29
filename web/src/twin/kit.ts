import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

export type V3 = [number, number, number];
export type Mat = "matte" | "satin" | "metal" | "glass" | "glow" | "wood" | "tile" | "shade";
export type Built = Partial<Record<Mat, THREE.BufferGeometry>>;
const TEXTURED = new Set<Mat>(["wood", "tile", "shade"]);

/** Collects many small shapes and merges them into one mesh per material, so a furnished flat costs a handful of draw calls. */
export class Kit {
  private bins = new Map<Mat, THREE.BufferGeometry[]>();
  constructor(private fine = true) {}

  add(mat: Mat, color: string, g: THREE.BufferGeometry, p: V3 = [0, 0, 0], rot: V3 = [0, 0, 0], shaded = false): this {
    const geo = g.index ? g.toNonIndexed() : g, n = geo.attributes.position.count, c = new THREE.Color(color), col = new Float32Array(n * 3);
    geo.applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(...p), new THREE.Quaternion().setFromEuler(new THREE.Euler(...rot)), new THREE.Vector3(1, 1, 1)));
    for (let i = 0; i < n; i++) {
      const k = shaded ? 0.84 + 0.16 * Math.min(1, Math.max(0, geo.attributes.position.getY(i))) : 1;      // walls darken softly towards the floor
      col[i * 3] = c.r * k; col[i * 3 + 1] = c.g * k; col[i * 3 + 2] = c.b * k;
    }
    geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
    if (!TEXTURED.has(mat)) geo.deleteAttribute("uv");
    this.bins.set(mat, [...(this.bins.get(mat) ?? []), geo]);
    return this;
  }
  box(mat: Mat, color: string, p: V3, s: V3, r = 0.03, rot: V3 = [0, 0, 0]) {
    const g = r ? new RoundedBoxGeometry(...s, this.fine ? 3 : 1, Math.min(r, Math.min(...s) / 2.05)) : new THREE.BoxGeometry(...s);
    return this.add(mat, color, g, p, rot);
  }
  /** A lawn or path: a flat shape with generously rounded corners. */
  pad(color: string, x: number, z: number, w: number, d: number, r: number, y: number, h: number) {
    const s = new THREE.Shape(), a = w / 2 - r, b = d / 2 - r;
    s.absarc(a, b, r, 0, Math.PI / 2).absarc(-a, b, r, Math.PI / 2, Math.PI).absarc(-a, -b, r, Math.PI, 1.5 * Math.PI).absarc(a, -b, r, 1.5 * Math.PI, 2 * Math.PI);
    return this.add("matte", color, new THREE.ExtrudeGeometry(s, { depth: h, bevelEnabled: true, bevelSize: 0.05, bevelThickness: 0.05, bevelSegments: 2, curveSegments: 14 }).rotateX(-Math.PI / 2), [x, y, z]);
  }
  wall(color: string, p: V3, s: V3) { return this.add("matte", color, new THREE.BoxGeometry(...s), p, [0, 0, 0], true); }
  cyl(mat: Mat, color: string, p: V3, top: number, bottom: number, h: number, rot: V3 = [0, 0, 0]) {
    return this.add(mat, color, new THREE.CylinderGeometry(top, bottom, h, this.fine ? 28 : 12), p, rot);
  }
  pill(mat: Mat, color: string, p: V3, r: number, len: number, rot: V3 = [0, 0, 0]) {
    return this.add(mat, color, new THREE.CapsuleGeometry(r, len, this.fine ? 6 : 3, this.fine ? 18 : 9), p, rot);
  }
  ball(mat: Mat, color: string, p: V3, r: number, squash: V3 = [1, 1, 1]) {
    const g = new THREE.SphereGeometry(r, this.fine ? 24 : 12, this.fine ? 16 : 8);
    return this.add(mat, color, g.scale(...squash), p);
  }
  ring(mat: Mat, color: string, p: V3, r: number, tube: number, rot: V3 = [Math.PI / 2, 0, 0]) {
    return this.add(mat, color, new THREE.TorusGeometry(r, tube, 8, this.fine ? 32 : 16), p, rot);
  }
  /** A leafy plant: curved leaves fanned around a stem. */
  leaves(p: V3, count: number, len: number, color: string, tilt = 0.7) {
    for (let i = 0; i < count; i++) {
      const g = new THREE.SphereGeometry(1, 10, 6), a = i * 2.399, k = 0.72 + ((i * 7) % 5) / 12, l = len * k;
      g.scale(l * 0.24, l * 0.5, l * 0.05).translate(0, l * 0.5, 0);
      g.rotateX(tilt * (0.45 + ((i * 3) % 7) / 8)).rotateY(a);
      this.add("satin", new THREE.Color(color).offsetHSL(0, 0, (((i * 5) % 7) - 3) / 60).getStyle(), g, p);
    }
    return this;
  }
  /** Flat patch of floor. Texture coordinates are in metres so planks and tiles keep their real size. */
  floor(mat: "wood" | "tile", color: string, x: number, z: number, w: number, d: number, y = 0.02) {
    const g = new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2).translate(x + w / 2, y, z + d / 2), pos = g.attributes.position, uv = g.attributes.uv, size = mat === "wood" ? 2.4 : 1.2;
    for (let i = 0; i < pos.count; i++) uv.setXY(i, pos.getX(i) / size, pos.getZ(i) / size);
    return this.add(mat, color, g);
  }
  /** Soft dark edge where floor meets wall. */
  edge(x: number, z: number, w: number, d: number) { return this.add("shade", "#000000", new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2), [x + w / 2, 0.026, z + d / 2]); }
  build(): Built {
    return Object.fromEntries([...this.bins].map(([m, list]) => [m, mergeGeometries(list)!]));
  }
}

function paint(w: number, h: number, draw: (g: CanvasRenderingContext2D) => void, repeat = false): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  draw(c.getContext("2d")!);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  return t;
}
const seeded = (s: number) => () => ((s = (s * 16807) % 2147483647) / 2147483647);

const planks = () => paint(1024, 1024, (g) => {
  const rnd = seeded(7), rows = 12, h = 1024 / rows;
  for (let r = 0; r < rows; r++) {
    let x = -rnd() * 500;
    while (x < 1024) {
      const len = 380 + rnd() * 260, v = 214 + rnd() * 38;
      for (const at of [x, x - 1024, x + 1024]) {
        g.fillStyle = `rgb(${v},${v - 4},${v - 11})`;
        g.fillRect(at, r * h, len, h);
        g.fillStyle = "rgba(70,40,15,.30)";
        g.fillRect(at, r * h, 2, h);
      }
      for (let i = 0; i < 7; i++) { g.fillStyle = `rgba(100,62,30,${0.02 + rnd() * 0.05})`; g.fillRect(x, r * h + rnd() * h, len, 1 + rnd() * 2); }
      x += len;
    }
    g.fillStyle = "rgba(70,40,15,.26)";
    g.fillRect(0, r * h, 1024, 2);
  }
}, true);

const tiles = () => paint(512, 512, (g) => {
  const rnd = seeded(3);
  g.fillStyle = "#d3d3d0";
  g.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 4; i++) {
    const v = 243 + rnd() * 12;
    g.fillStyle = `rgb(${v},${v},${v})`;
    g.fillRect((i % 2) * 256 + 3, (i >> 1) * 256 + 3, 250, 250);
  }
  for (let i = 0; i < 260; i++) { g.fillStyle = `rgba(110,120,130,${rnd() * 0.10})`; g.beginPath(); g.arc(rnd() * 512, rnd() * 512, 1 + rnd() * 3, 0, 7); g.fill(); }
}, true);

const soft = (inner: string, outer: string) => () => paint(128, 128, (g) => {
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  r.addColorStop(0, inner);
  r.addColorStop(1, outer);
  g.fillStyle = r;
  g.fillRect(0, 0, 128, 128);
});
/** Clear in the middle, stronger along the edges. */
const frame = (mid: number, edge: number) => () => paint(256, 256, (g) => {
  const img = g.createImageData(256, 256);
  for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) {
    const e = Math.min(x, y, 255 - x, 255 - y) / 128, k = Math.pow(1 - Math.min(1, e * 1.5), 2.2), i = (y * 256 + x) * 4;
    img.data[i] = img.data[i + 1] = img.data[i + 2] = 255;
    img.data[i + 3] = 255 * (mid + (edge - mid) * k);
  }
  g.putImageData(img, 0, 0);
});
const ground = () => paint(256, 256, (g) => {
  g.shadowColor = "#000"; g.shadowBlur = 34; g.fillStyle = "#000"; g.shadowOffsetX = 400;
  g.fillRect(56 - 400, 56, 144, 144);
});

const made = new Map<string, THREE.CanvasTexture>();
const once = (k: string, f: () => THREE.CanvasTexture) => () => { if (!made.has(k)) made.set(k, f()); return made.get(k)!; };
export const TEX = {
  planks: once("planks", planks), tiles: once("tiles", tiles), puff: once("puff", soft("rgba(255,255,255,.55)", "rgba(255,255,255,0)")), glow: once("glow", soft("rgba(255,255,255,1)", "rgba(255,255,255,0)")),
  tint: once("tint", frame(0.62, 1)), edge: once("edge", frame(0, 0.42)), ground: once("ground", ground),
};
