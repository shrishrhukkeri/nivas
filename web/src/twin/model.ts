import { Kit, type Built, type V3 } from "./kit";

export const FLAT_W = 8, FLAT_D = 7, SPAN = 18, WALL = 1.3, GAP = 5.2;
const C = {
  wall: "#fbfaf8", cap: "#d4d0ca", frame: "#ffffff", oak: "#d8b487", oakDark: "#a97f55", walnut: "#7a5a41", stone: "#e9e7e2", char: "#3b4048", steel: "#c9ced6", white: "#fbfaf8", cream: "#efe7da",
  sofa: "#7c93b0", sofaDark: "#6a819e", mustard: "#dba94a", duvet: "#8fa6c4", linen: "#f5f1ea", rug: "#e7ddcd", rugLine: "#c9b89e", leaf: "#4f8f5f", clay: "#c07a56", lpg: "#d3423a", ceramic: "#ffffff", bath: "#dfe7ea",
};

/** Walls of flat A as [axis, fixed coordinate, from, to, openings]. Flat B is mirrored. */
type Opening = { at: [number, number]; kind: "door" | "window"; moves?: boolean };
const WALLS: { axis: "x" | "z"; at: number; from: number; to: number; open: Opening[] }[] = [
  { axis: "x", at: 0, from: 0, to: 8, open: [{ at: [0.8, 2.2], kind: "window" }, { at: [4, 7], kind: "window", moves: true }] },
  { axis: "x", at: 7, from: 0, to: 8, open: [{ at: [1, 2], kind: "window" }, { at: [4.4, 6.8], kind: "window", moves: true }] },
  { axis: "z", at: 0, from: 0, to: 7, open: [] },
  { axis: "z", at: 8, from: 0, to: 7, open: [{ at: [1.4, 2.5], kind: "door" }] },
  { axis: "z", at: 3, from: 0, to: 7, open: [{ at: [2.5, 3.5], kind: "door" }, { at: [5.7, 6.6], kind: "door" }] },
  { axis: "x", at: 4, from: 0, to: 8, open: [{ at: [3.4, 4.5], kind: "door" }] },
];
/** Panes that slide when the twin says a window is open: x range and z. */
export const PANES = { living: { x: [4, 7], z: 0 }, bedroom: { x: [4.4, 6.8], z: 7 } } as const;
/** Where the sensor node hangs in each room, facing the viewer. */
export const NODES: Record<string, V3> = { living: [7.35, 1.02, 3.9], kitchen: [2.35, 1.02, 3.9], bedroom: [3.75, 1.02, 6.9], bathroom: [2.45, 1.02, 6.9] };
export const LAMPS: V3[] = [[7.5, 1.2, 3.55], [7.62, 0.72, 4.42], [7.62, 0.72, 6.6], [0.5, 1.02, 1.62]];
export const FAN: V3 = [3.62, 0.98, 0.42];

function walls(k: Kit) {
  for (const w of WALLS) {
    const outer = w.at === 0 || w.at === 7 || w.at === 8, t = outer ? 0.16 : 0.11;
    const put = (a: number, b: number, y0: number, h: number, f: (p: V3, s: V3) => void, thick = t) => b - a > 0.005 && f(w.axis === "x" ? [(a + b) / 2, y0 + h / 2, w.at] : [w.at, y0 + h / 2, (a + b) / 2], w.axis === "x" ? [b - a, h, thick] : [thick, h, b - a]);
    const solid = (a: number, b: number) => {
      put(a, b, 0, WALL, (p, s) => k.wall(C.wall, p, s));
      put(a, b, WALL, 0.03, (p, s) => k.box("matte", C.cap, p, s, 0), t + 0.004);
      put(a, b, 0, 0.09, (p, s) => k.box("matte", C.white, p, s, 0), t + 0.03);
    };
    let at = w.from;
    for (const o of w.open) {
      const [a, b] = o.at;
      solid(at, a);
      if (o.kind === "window") {
        put(a, b, 0, 0.46, (p, s) => k.wall(C.wall, p, s));
        put(a - 0.02, b + 0.02, 0.46, 0.05, (p, s) => k.box("satin", C.frame, p, s, 0.012), t + 0.1);
        put(a, b, WALL - 0.05, 0.08, (p, s) => k.box("satin", C.frame, p, s, 0.012), 0.12);
        for (const x of [a, (a + b) / 2 - 0.025, b - 0.05]) put(x, x + 0.05, 0.5, WALL - 0.54, (p, s) => k.box("satin", C.frame, p, s, 0), 0.1);
        if (!o.moves) put(a + 0.04, b - 0.04, 0.5, WALL - 0.55, (p, s) => k.box("glass", "#a9d2f5", p, s, 0), 0.03);
      } else {
        for (const x of [a, b - 0.05]) put(x, x + 0.05, 0, WALL + 0.03, (p, s) => k.box("satin", C.oakDark, p, s, 0), t + 0.05);
      }
      at = b;
    }
    solid(at, w.to);
  }
  /** Door leaf from its hinge, pointing along a direction. */
  const door = (hx: number, hz: number, w: number, dx: number, dz: number, color = C.oak) => {
    const a = Math.atan2(-dz, dx), cx = hx + Math.cos(a) * w / 2, cz = hz - Math.sin(a) * w / 2;
    k.box("satin", color, [cx, WALL / 2 - 0.03, cz], [w, WALL - 0.08, 0.05], 0.012, [0, a, 0]);
    k.ball("metal", C.steel, [hx + Math.cos(a) * (w - 0.1), 0.62, hz - Math.sin(a) * (w - 0.1)], 0.045, [1, 1, 1.7]);
  };
  door(3, 3.46, 0.92, -0.95, -0.3);
  door(4.46, 4, 1, 0.12, 1);
  door(3, 6.56, 0.82, -1, -0.12);
  door(8, 2.46, 1.02, 0, -1, C.walnut);
}

function curtain(k: Kit, x: number, z: number, w: number, color: string) {
  const n = Math.round(w / 0.085);
  for (let i = 0; i < n; i++) k.cyl("matte", color, [x + (i + 0.5) * (w / n), 0.68, z + (i % 2 ? 0.02 : -0.02)], 0.05, 0.055, 1.2);
}

function living(k: Kit) {
  // L-shaped sofa along the back wall, rug and coffee table in front of it
  k.box("matte", C.rug, [5.45, 0.04, 2.05], [3, 0.035, 2], 0.015).box("matte", C.rugLine, [5.45, 0.045, 2.05], [2.76, 0.035, 1.76], 0.01).box("matte", C.rug, [5.45, 0.05, 2.05], [2.68, 0.035, 1.68], 0.01);
  k.box("matte", C.sofaDark, [5.85, 0.2, 3.42], [2.5, 0.24, 0.92], 0.07).box("matte", C.sofaDark, [6.72, 0.2, 2.62], [0.78, 0.24, 0.9], 0.07);
  k.box("matte", C.sofa, [5.0, 0.38, 3.34], [0.78, 0.18, 0.78], 0.08).box("matte", C.sofa, [5.8, 0.38, 3.34], [0.78, 0.18, 0.78], 0.08).box("matte", C.sofa, [6.71, 0.38, 2.96], [0.76, 0.18, 1.58], 0.08);
  k.box("matte", C.sofa, [5.0, 0.62, 3.76], [0.78, 0.42, 0.22], 0.1).box("matte", C.sofa, [5.8, 0.62, 3.76], [0.78, 0.42, 0.22], 0.1).box("matte", C.sofa, [6.68, 0.62, 3.76], [0.8, 0.42, 0.22], 0.1);
  k.box("matte", C.sofaDark, [4.56, 0.4, 3.42], [0.18, 0.42, 0.94], 0.08);
  k.box("matte", C.mustard, [4.86, 0.63, 3.56], [0.36, 0.34, 0.13], 0.06, [-0.35, 0.25, 0.1]).box("matte", C.cream, [6.85, 0.63, 3.55], [0.38, 0.36, 0.13], 0.06, [-0.35, -0.3, 0]).box("matte", C.cream, [6.72, 0.485, 2.42], [0.72, 0.03, 0.42], 0.012);
  k.box("satin", C.oak, [5.35, 0.33, 2.05], [1.15, 0.05, 0.6], 0.025).box("satin", C.oakDark, [5.35, 0.17, 2.05], [0.95, 0.03, 0.44], 0.012);
  for (const [x, z] of [[4.86, 1.82], [5.84, 1.82], [4.86, 2.28], [5.84, 2.28]]) k.cyl("satin", C.oakDark, [x, 0.18, z], 0.024, 0.018, 0.28);
  k.box("satin", "#4c6a8c", [5.1, 0.375, 2.08], [0.28, 0.035, 0.2], 0.008, [0, 0.3, 0]).box("satin", "#e8e2d6", [5.1, 0.41, 2.08], [0.25, 0.03, 0.18], 0.008, [0, 0.1, 0]).cyl("satin", C.clay, [5.62, 0.4, 1.95], 0.05, 0.04, 0.09).cyl("satin", C.white, [5.4, 0.41, 2.2], 0.07, 0.05, 0.1).leaves([5.4, 0.44, 2.2], 7, 0.2, C.leaf, 0.8);
  // TV wall
  k.box("satin", C.oak, [3.3, 0.24, 1.35], [0.38, 0.32, 1.75], 0.025).box("satin", C.white, [3.5, 0.24, 0.93], [0.02, 0.24, 0.8], 0.006).box("satin", C.white, [3.5, 0.24, 1.77], [0.02, 0.24, 0.8], 0.006);
  k.box("satin", "#15181d", [3.15, 0.83, 1.35], [0.05, 0.72, 1.3], 0.012).box("glow", "#3f6fae", [3.18, 0.83, 1.35], [0.006, 0.65, 1.23], 0).box("glow", "#7fb0dc", [3.184, 0.68, 1.35], [0.006, 0.33, 1.23], 0).box("glow", "#f0c987", [3.187, 0.86, 1.62], [0.006, 0.16, 0.16], 0);
  k.cyl("satin", C.clay, [3.32, 0.47, 0.62], 0.06, 0.045, 0.14).leaves([3.32, 0.52, 0.62], 6, 0.22, C.leaf, 0.6);
  // Table by the window
  k.cyl("satin", C.oak, [5.75, 0.5, 0.68], 0.42, 0.42, 0.045).cyl("satin", C.char, [5.75, 0.26, 0.68], 0.035, 0.035, 0.46).cyl("satin", C.char, [5.75, 0.045, 0.68], 0.22, 0.24, 0.03);
  for (const x of [5.05, 6.45]) {
    k.box("matte", C.cream, [x, 0.33, 0.68], [0.36, 0.06, 0.38], 0.028).box("satin", C.oak, [x + (x < 5.7 ? -0.17 : 0.17), 0.55, 0.68], [0.035, 0.26, 0.34], 0.015);
    for (const [a, b] of [[-0.14, -0.14], [0.14, -0.14], [-0.14, 0.14], [0.14, 0.14]]) k.cyl("satin", C.oakDark, [x + a, 0.17, 0.68 + b], 0.017, 0.013, 0.3);
  }
  k.cyl("satin", C.white, [5.75, 0.58, 0.7], 0.045, 0.06, 0.13).leaves([5.75, 0.62, 0.7], 6, 0.2, "#d98c9b", 0.7).cyl("satin", C.ceramic, [5.52, 0.545, 0.52], 0.04, 0.03, 0.06);
  // Corner plant, floor lamp, air conditioner, fan stand
  k.cyl("matte", C.white, [7.52, 0.19, 0.5], 0.21, 0.16, 0.36).cyl("matte", "#5b4636", [7.52, 0.365, 0.5], 0.185, 0.185, 0.02).cyl("matte", "#7b6248", [7.52, 0.5, 0.5], 0.018, 0.025, 0.3).leaves([7.46, 0.42, 0.56], 14, 0.56, C.leaf, 0.62);
  k.cyl("satin", C.char, [7.5, 0.03, 3.55], 0.15, 0.16, 0.03).cyl("satin", C.char, [7.5, 0.6, 3.55], 0.013, 0.013, 1.12).cyl("glow", "#ffe2b0", [7.5, 1.22, 3.55], 0.13, 0.2, 0.24);
  k.box("satin", C.white, [5.9, 1.12, 3.84], [0.98, 0.25, 0.2], 0.07).box("satin", "#d6dbe2", [5.9, 1.015, 3.75], [0.86, 0.02, 0.06], 0.006).box("matte", "#c47f5a", [4.95, 1.02, 3.925], [0.42, 0.34, 0.025], 0.006).box("matte", C.linen, [4.95, 1.02, 3.91], [0.3, 0.22, 0.02], 0.004);
  k.cyl("satin", C.white, [FAN[0], 0.03, FAN[2]], 0.16, 0.18, 0.04).cyl("satin", C.white, [FAN[0], 0.48, FAN[2]], 0.02, 0.026, 0.9);
}

function kitchen(k: Kit) {
  k.box("satin", C.white, [0.4, 0.33, 1.52], [0.58, 0.56, 2.7], 0.012).box("matte", C.char, [0.42, 0.04, 1.52], [0.5, 0.07, 2.7], 0).box("satin", "#4a4f57", [0.41, 0.635, 1.52], [0.63, 0.05, 2.74], 0.012);
  for (let i = 0; i < 4; i++) k.box("satin", i % 2 ? "#e4d3bb" : C.cream, [0.7, 0.34, 0.52 + i * 0.67], [0.025, 0.5, 0.63], 0.01).box("metal", C.steel, [0.722, 0.52, 0.52 + i * 0.67], [0.018, 0.018, 0.26], 0);
  k.box("satin", "#e6ecef", [0.095, 0.93, 1.52], [0.02, 0.52, 2.7], 0);
  // Hob with a pan, hood above, sink and tap by the window
  k.box("satin", "#17191d", [0.42, 0.665, 1.62], [0.46, 0.018, 0.66], 0.008);
  for (const z of [1.47, 1.78]) k.ring("metal", "#8f97a3", [0.42, 0.685, z], 0.095, 0.014).ring("metal", "#6d7580", [0.42, 0.683, z], 0.045, 0.01);
  k.cyl("satin", "#4b5058", [0.42, 0.735, 1.78], 0.13, 0.11, 0.08).box("satin", "#2b2e33", [0.42, 0.75, 1.55], [0.03, 0.02, 0.3], 0.008).cyl("satin", "#e7994d", [0.42, 0.77, 1.78], 0.112, 0.112, 0.012);
  k.box("metal", C.steel, [0.3, 1.16, 1.62], [0.4, 0.06, 0.68], 0.015).box("metal", C.steel, [0.18, 1.25, 1.62], [0.2, 0.16, 0.26], 0.012).box("glow", "#fff0cf", [0.32, 1.125, 1.62], [0.2, 0.01, 0.4], 0);
  k.box("metal", "#aab2bd", [0.42, 0.655, 0.62], [0.36, 0.02, 0.48], 0.008).box("metal", "#7d8692", [0.42, 0.662, 0.62], [0.28, 0.012, 0.4], 0.02).cyl("metal", C.steel, [0.2, 0.76, 0.62], 0.014, 0.018, 0.22).cyl("metal", C.steel, [0.27, 0.865, 0.62], 0.012, 0.012, 0.15, [0, 0, Math.PI / 2]);
  k.box("satin", C.oak, [0.42, 0.672, 2.3], [0.3, 0.025, 0.42], 0.01).ball("satin", "#d8543f", [0.38, 0.72, 2.22], 0.045).ball("satin", "#d8543f", [0.45, 0.72, 2.31], 0.042).ball("satin", "#7fa84f", [0.4, 0.715, 2.4], 0.05).cyl("satin", "#8a9f5a", [0.2, 0.76, 2.05], 0.03, 0.035, 0.18).cyl("satin", C.clay, [0.2, 0.74, 2.64], 0.055, 0.045, 0.13).leaves([0.2, 0.78, 2.64], 8, 0.18, "#5f9d58", 0.7);
  // Fridge, gas cylinder, mat, breakfast table
  k.box("satin", "#dfe3e8", [0.45, 0.66, 3.42], [0.66, 1.26, 0.7], 0.035).box("satin", "#c3c9d1", [0.785, 0.86, 3.42], [0.012, 0.012, 0.68], 0).box("metal", "#8d96a2", [0.8, 1.02, 3.14], [0.025, 0.24, 0.025], 0.008).box("metal", "#8d96a2", [0.8, 0.62, 3.14], [0.025, 0.34, 0.025], 0.008);
  k.cyl("satin", C.lpg, [1.28, 0.34, 3.62], 0.18, 0.18, 0.4).ball("satin", C.lpg, [1.28, 0.54, 3.62], 0.18, [1, 0.6, 1]).cyl("satin", "#9f2f29", [1.28, 0.08, 3.62], 0.17, 0.17, 0.12).ring("metal", "#a8322c", [1.28, 0.72, 3.62], 0.1, 0.014).cyl("metal", "#c9a24b", [1.28, 0.68, 3.62], 0.028, 0.035, 0.1);
  k.box("matte", "#b9c4c9", [1.18, 0.035, 1.5], [0.6, 0.025, 1.3], 0.012);
  k.box("satin", C.oak, [2.35, 0.47, 1.1], [0.62, 0.045, 1], 0.02).cyl("satin", C.char, [2.35, 0.24, 1.1], 0.035, 0.035, 0.44).cyl("satin", C.char, [2.35, 0.035, 1.1], 0.2, 0.22, 0.03);
  for (const z of [0.42, 1.78]) k.cyl("matte", C.mustard, [2.35, 0.33, z], 0.16, 0.16, 0.06).cyl("satin", C.char, [2.35, 0.17, z], 0.02, 0.02, 0.3).cyl("satin", C.char, [2.35, 0.035, z], 0.12, 0.13, 0.02);
  k.cyl("satin", C.white, [2.35, 0.51, 1.1], 0.13, 0.08, 0.06).ball("satin", "#e58a35", [2.31, 0.55, 1.08], 0.05).ball("satin", "#e8b63d", [2.4, 0.55, 1.12], 0.048);
}

function bedroom(k: Kit) {
  k.box("matte", "#dfe3e8", [6.1, 0.035, 5.5], [2.9, 0.03, 2.5], 0.012).box("matte", "#cdd5de", [6.1, 0.042, 5.5], [2.68, 0.03, 2.28], 0.012);
  k.box("satin", C.oak, [6.75, 0.17, 5.5], [2.12, 0.18, 1.74], 0.03).box("matte", C.linen, [6.74, 0.34, 5.5], [2.02, 0.2, 1.64], 0.08).box("matte", C.duvet, [6.4, 0.43, 5.5], [1.38, 0.12, 1.72], 0.055).box("matte", C.linen, [7.12, 0.45, 5.5], [0.2, 0.09, 1.7], 0.04).box("matte", "#dcb8a0", [5.95, 0.5, 5.5], [0.42, 0.035, 1.75], 0.015);
  for (const z of [5.1, 5.9]) k.box("matte", C.white, [7.46, 0.52, z], [0.36, 0.16, 0.62], 0.075, [0, 0, 0.35]);
  k.box("matte", "#b8a48e", [7.83, 0.55, 5.5], [0.12, 0.86, 1.9], 0.05);
  for (const z of [4.42, 6.6]) k.box("satin", C.oak, [7.62, 0.24, z], [0.42, 0.36, 0.38], 0.02).box("satin", C.white, [7.4, 0.26, z], [0.015, 0.24, 0.32], 0.004).cyl("satin", C.clay, [7.62, 0.49, z], 0.05, 0.06, 0.12).cyl("glow", "#ffe2b0", [7.62, 0.64, z], 0.08, 0.13, 0.17);
  k.box("satin", C.cream, [3.4, 0.62, 5.1], [0.56, 1.2, 1.1], 0.015).box("satin", C.white, [3.69, 0.63, 4.83], [0.02, 1.12, 0.52], 0.006).box("satin", C.white, [3.69, 0.63, 5.37], [0.02, 1.12, 0.52], 0.006).box("metal", "#b69b6c", [3.71, 0.66, 5.05], [0.015, 0.24, 0.015], 0).box("metal", "#b69b6c", [3.71, 0.66, 5.15], [0.015, 0.24, 0.015], 0);
  k.box("satin", C.oak, [4.85, 0.5, 6.62], [1.1, 0.04, 0.46], 0.012);
  for (const [x, z] of [[4.36, 6.44], [5.34, 6.44], [4.36, 6.8], [5.34, 6.8]]) k.cyl("satin", C.oakDark, [x, 0.25, z], 0.018, 0.014, 0.48);
  k.box("metal", "#b9c0ca", [4.8, 0.53, 6.56], [0.34, 0.015, 0.23], 0.004).box("metal", "#b9c0ca", [4.8, 0.64, 6.69], [0.34, 0.22, 0.012], 0.004, [0.2, 0, 0]).box("glow", "#6f9fd2", [4.8, 0.64, 6.681], [0.3, 0.18, 0.006], 0, [0.2, 0, 0]);
  k.box("matte", C.sofaDark, [4.85, 0.32, 6.08], [0.4, 0.07, 0.38], 0.03).box("matte", C.sofaDark, [4.85, 0.54, 5.9], [0.36, 0.34, 0.05], 0.022).cyl("metal", C.steel, [4.85, 0.18, 6.08], 0.02, 0.02, 0.24).cyl("satin", C.char, [4.85, 0.04, 6.08], 0.16, 0.18, 0.03);
  curtain(k, 4.12, 6.86, 0.42, "#e9e0d2");
  curtain(k, 6.68, 6.86, 0.42, "#e9e0d2");
}

function bathroom(k: Kit) {
  // Shower corner with glass, basin and mirror, toilet, geyser
  k.box("satin", C.ceramic, [0.62, 0.05, 6.4], [1.06, 0.08, 1.04], 0.03).box("glass", "#bfe0ee", [1.14, 0.66, 6.4], [0.025, 1.16, 1.04], 0).box("glass", "#bfe0ee", [0.86, 0.66, 5.88], [0.56, 1.16, 0.025], 0).box("metal", C.steel, [1.14, 1.25, 6.4], [0.035, 0.03, 1.06], 0).box("metal", C.steel, [0.86, 1.25, 5.88], [0.58, 0.03, 0.035], 0);
  k.cyl("metal", C.steel, [0.16, 0.8, 6.45], 0.012, 0.012, 0.9).cyl("metal", C.steel, [0.26, 1.24, 6.45], 0.012, 0.012, 0.2, [0, 0, Math.PI / 2]).cyl("metal", C.steel, [0.36, 1.22, 6.45], 0.09, 0.07, 0.025).cyl("metal", "#9aa3ae", [0.62, 0.095, 6.4], 0.05, 0.05, 0.01);
  k.box("satin", C.oak, [0.36, 0.34, 4.72], [0.5, 0.34, 0.92], 0.02).box("satin", C.ceramic, [0.38, 0.54, 4.72], [0.56, 0.06, 0.98], 0.022).cyl("satin", "#eef3f5", [0.42, 0.58, 4.72], 0.2, 0.15, 0.05).cyl("satin", "#cfdade", [0.42, 0.6, 4.72], 0.16, 0.14, 0.015).cyl("metal", C.steel, [0.17, 0.66, 4.72], 0.014, 0.016, 0.18).cyl("metal", C.steel, [0.24, 0.745, 4.72], 0.011, 0.011, 0.14, [0, 0, Math.PI / 2]);
  k.box("metal", "#e8f1f6", [0.1, 0.98, 4.72], [0.02, 0.5, 0.72], 0.008).box("satin", "#e9c46a", [0.3, 0.6, 5.08], [0.05, 0.1, 0.05], 0.012).box("satin", "#88b7b5", [0.3, 0.595, 4.36], [0.05, 0.09, 0.05], 0.012);
  k.cyl("satin", C.white, [0.3, 1.02, 5.48], 0.19, 0.19, 0.42).ball("satin", C.white, [0.3, 1.23, 5.48], 0.19, [1, 0.4, 1]).ball("satin", C.white, [0.3, 0.81, 5.48], 0.19, [1, 0.4, 1]).cyl("glow", "#ff8f5a", [0.47, 0.95, 5.42], 0.014, 0.014, 0.02, [0, 0, Math.PI / 2]).cyl("metal", "#b9824d", [0.24, 0.62, 5.42], 0.011, 0.011, 0.34).cyl("metal", "#b9824d", [0.24, 0.62, 5.54], 0.011, 0.011, 0.34);
  k.box("satin", C.ceramic, [1.62, 0.5, 6.78], [0.44, 0.4, 0.19], 0.05).ball("satin", C.ceramic, [1.62, 0.3, 6.42], 0.21, [0.92, 0.55, 1.25]).cyl("satin", C.ceramic, [1.62, 0.13, 6.48], 0.12, 0.15, 0.24).ball("satin", "#f1f4f6", [1.62, 0.4, 6.42], 0.2, [0.95, 0.12, 1.28]);
  k.box("matte", "#a9bfc6", [1.35, 0.036, 5.05], [0.9, 0.03, 0.6], 0.014).box("matte", "#c7d6db", [1.35, 0.045, 5.05], [0.74, 0.025, 0.44], 0.012);
  k.box("metal", C.steel, [2.2, 0.86, 4.075], [0.6, 0.02, 0.05], 0).box("matte", "#e8d3c0", [2.2, 0.66, 4.1], [0.42, 0.42, 0.035], 0.012);
  k.cyl("satin", C.cream, [2.68, 0.2, 4.36], 0.17, 0.14, 0.36).cyl("matte", "#d9cdb8", [2.68, 0.385, 4.36], 0.175, 0.175, 0.02);
}

export function flat(fine: boolean): Built {
  const k = new Kit(fine);
  k.floor("wood", "#ecc596", 3, 0, 5, 7).floor("tile", "#e6e2da", 0, 0, 3, 4).floor("tile", "#cfdce0", 0, 4, 3, 3);
  k.edge(3, 0, 5, 4).edge(0, 0, 3, 4).edge(3, 4, 5, 3).edge(0, 4, 3, 3);
  walls(k); living(k); kitchen(k); bedroom(k); bathroom(k);
  for (const p of Object.values(NODES)) k.box("satin", "#ffffff", p, [0.2, 0.27, 0.05], 0.022).box("satin", "#dfe4ea", [p[0], p[1] - 0.05, p[2] - 0.028], [0.12, 0.07, 0.008], 0.003);
  return k.build();
}

/** One storey's shared space: tiled hall, planter, doormats, railing and a glass lift. */
export function corridor(): Built {
  const k = new Kit(false);
  k.floor("tile", "#e4e1da", 8, 0, 2, 7).edge(8, 0, 2, 7);
  k.wall(C.wall, [9, WALL / 2, 7], [2, WALL, 0.16]).box("matte", C.cap, [9, WALL + 0.015, 7], [2, 0.03, 0.164], 0);
  k.box("glass", "#bcdcf2", [9, 0.42, 0], [1.9, 0.74, 0.03], 0).box("metal", C.steel, [9, 0.81, 0], [2, 0.035, 0.05], 0.01);
  for (const x of [8.35, 9.65]) k.box("matte", "#8b7862", [x, 0.034, 1.95], [0.42, 0.025, 0.8], 0.01);
  k.box("satin", "#cfd4db", [9, 0.62, 6.86], [1.02, 1.22, 0.06], 0.01).box("metal", "#b3bac4", [8.77, 0.6, 6.815], [0.44, 1.12, 0.03], 0.004).box("metal", "#b3bac4", [9.23, 0.6, 6.815], [0.44, 1.12, 0.03], 0.004).box("glow", "#8ff0c0", [9.66, 0.7, 6.9], [0.05, 0.09, 0.02], 0);
  k.box("matte", C.white, [9, 0.17, 0.42], [0.95, 0.32, 0.26], 0.03);
  for (const x of [8.72, 9, 9.28]) k.leaves([x, 0.3, 0.42], 7, 0.36, C.leaf, 0.7);
  return k.build();
}

/** Garden around the ground floor. */
export function garden(): Built {
  const k = new Kit(false);
  k.pad("#a8c08d", 9, 2.7, 22.6, 12.6, 1.8, -0.72, 0.34).pad("#dcd7cd", 9, -1.95, 2.2, 3, 0.3, -0.38, 0.03);
  const tree = (x: number, z: number, s: number) => k.cyl("matte", "#8a6a4d", [x, -0.32 + 0.45 * s, z], 0.07 * s, 0.1 * s, 0.9 * s).ball("matte", "#7fae69", [x, -0.32 + 1.3 * s, z], 0.62 * s).ball("matte", "#8dbb76", [x + 0.32 * s, -0.32 + 1.05 * s, z - 0.22 * s], 0.42 * s).ball("matte", "#74a35f", [x - 0.32 * s, -0.32 + 1.12 * s, z + 0.12 * s], 0.44 * s);
  tree(-1.3, -1.7, 0.95); tree(-1.35, 6.6, 1.1); tree(19.3, -1.6, 1); tree(19.35, 5.6, 1.15); tree(-1.3, 2.6, 0.75); tree(5, -2.3, 0.7); tree(13.6, -2.3, 0.7);
  for (let i = 0; i < 7; i++) k.ball("matte", i % 2 ? "#86b26d" : "#79a663", [1 + i * 0.95, -0.2, -1.05], 0.27, [1.25, 0.8, 0.9]).ball("matte", i % 2 ? "#79a663" : "#86b26d", [11.3 + i * 0.95, -0.2, -1.05], 0.27, [1.25, 0.8, 0.9]);
  return k.build();
}

export function person(seated: boolean, shirt: string, hair: string): Built {
  const k = new Kit(true), skin = "#e2b18c", trousers = "#4a5568";
  if (seated) {
    k.pill("matte", shirt, [0, 0.72, 0.02], 0.15, 0.24, [0.12, 0, 0]).ball("matte", skin, [0, 1.09, 0], 0.125).ball("matte", hair, [0, 1.13, 0.03], 0.135, [1, 0.86, 1]);
    for (const x of [-0.085, 0.085]) k.pill("matte", trousers, [x, 0.53, -0.2], 0.07, 0.3, [Math.PI / 2, 0, 0]).pill("matte", trousers, [x, 0.3, -0.42], 0.058, 0.3).box("matte", "#f4f4f4", [x, 0.08, -0.46], [0.1, 0.07, 0.2], 0.03);
    for (const s of [-1, 1]) k.pill("matte", shirt, [s * 0.185, 0.7, -0.05], 0.048, 0.2, [0.55, 0, s * 0.12]).pill("matte", skin, [s * 0.15, 0.6, -0.2], 0.04, 0.14, [1.35, 0, 0]);
  } else {
    k.pill("matte", shirt, [0, 0.86, 0], 0.15, 0.28).ball("matte", skin, [0, 1.25, 0], 0.125).ball("matte", hair, [0, 1.29, 0.03], 0.135, [1, 0.86, 1]);
    for (const x of [-0.08, 0.08]) k.pill("matte", trousers, [x, 0.36, 0], 0.068, 0.5).box("matte", "#f4f4f4", [x, 0.06, -0.03], [0.1, 0.07, 0.21], 0.03);
    for (const s of [-1, 1]) k.pill("matte", shirt, [s * 0.19, 0.84, 0], 0.046, 0.34, [0, 0, s * 0.1]).ball("matte", skin, [s * 0.215, 0.62, 0], 0.045);
  }
  return k.build();
}
