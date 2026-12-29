import { CameraControls, CameraControlsImpl } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";

const { ACTION } = CameraControlsImpl;
export const FOV = 24;
export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
/** Pixels at each side of the view that panels cover. The model is framed in what is left. */
export interface Pad { top: number; right: number; bottom: number; left: number }

/** The closest camera, looking along `dir`, that keeps every corner inside the free area. Exact, so nothing is ever cropped or cramped. */
export function frame(boxes: THREE.Box3[], dir: THREE.Vector3, w: number, h: number, pad: Pad) {
  const c = boxes[0].getCenter(new THREE.Vector3()), fwd = dir.clone().normalize().negate(), right = fwd.clone().cross(new THREE.Vector3(0, 1, 0)).normalize(), up = right.clone().cross(fwd);
  const tb = Math.tan((FOV * Math.PI) / 360), ta = tb * (w / h), L = -1 + (2 * pad.left) / w, R = 1 - (2 * pad.right) / w, B = -1 + (2 * pad.bottom) / h, T = 1 - (2 * pad.top) / h;
  const ax = { lo: -Infinity, hi: Infinity }, ay = { lo: -Infinity, hi: Infinity };
  for (const box of boxes) for (let i = 0; i < 8; i++) {
    const p = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(c), x = p.dot(right), y = p.dot(up), z = p.dot(fwd);
    ax.lo = Math.max(ax.lo, x - R * ta * z); ax.hi = Math.min(ax.hi, x - L * ta * z);
    ay.lo = Math.max(ay.lo, y - T * tb * z); ay.hi = Math.min(ay.hi, y - B * tb * z);
  }
  const d = Math.max((ax.lo - ax.hi) / ((R - L) * ta), (ay.lo - ay.hi) / ((T - B) * tb));
  const cx = (ax.lo - R * ta * d + ax.hi - L * ta * d) / 2, cy = (ay.lo - T * tb * d + ay.hi - B * tb * d) / 2;
  const target = c.addScaledVector(right, cx).addScaledVector(up, cy);
  return { target, eye: target.clone().addScaledVector(fwd, -d), d };
}

export function Rig({ boxes, dir, pad, home, gentle }: { boxes: THREE.Box3[]; dir: THREE.Vector3; pad: Pad; home: number; gentle: boolean }) {
  const ref = useRef<CameraControls>(null), first = useRef(true), dom = useThree((s) => s.gl.domElement), size = useThree((s) => s.size);
  const [stacked, setStacked] = useState(() => matchMedia("(max-width: 1080px)").matches);
  const { top, right, bottom, left } = pad;
  const goal = useMemo(() => {
    const w = Math.max(size.width, 1), h = Math.max(size.height, 1), room = Math.max(80, h - top - bottom), k = Math.min(1, room / (h - top - bottom || 1));
    return frame(boxes, dir, w, h, { top: top * k, right, bottom: bottom * k, left });
  }, [boxes, dir, size.width, size.height, top, right, bottom, left]);
  useEffect(() => {
    const m = matchMedia("(max-width: 1080px)"), f = () => setStacked(m.matches);
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, []);
  // Swiping up and down always scrolls the page on phones. Sideways turns the model.
  useEffect(() => { dom.style.touchAction = gentle || stacked ? "pan-y" : "none"; }, [dom, gentle, stacked]);
  useEffect(() => {
    const cam = ref.current;
    if (!cam) return;
    const { eye, target, d } = goal, to = (k: number, smooth: boolean) => cam.setLookAt(target.x + (eye.x - target.x) * k, target.y + (eye.y - target.y) * k, target.z + (eye.z - target.z) * k, target.x, target.y, target.z, smooth);
    cam.minDistance = d * (gentle ? 1 : 0.35);
    cam.maxDistance = d * 1.3;
    if (first.current && !calm()) void to(1.22, false);
    first.current = false;
    void to(1, !calm());
  }, [goal, home, gentle]);
  // Home always settles back to its best angle after you let go.
  useEffect(() => {
    const cam = ref.current;
    if (!cam || !gentle) return;
    let timer = 0;
    const start = () => clearTimeout(timer), end = () => { timer = window.setTimeout(() => void cam.setLookAt(...goal.eye.toArray(), ...goal.target.toArray(), !calm()), 1600); };
    cam.addEventListener("controlstart", start);
    cam.addEventListener("controlend", end);
    return () => { clearTimeout(timer); cam.removeEventListener("controlstart", start); cam.removeEventListener("controlend", end); };
  }, [goal, gentle]);
  return <CameraControls ref={ref} makeDefault minPolarAngle={0.35} maxPolarAngle={1.32} smoothTime={0.42} draggingSmoothTime={0.12} dollySpeed={0.4} azimuthRotateSpeed={0.6} polarRotateSpeed={gentle ? 0.15 : 0.6}
    mouseButtons={{ left: ACTION.ROTATE, middle: ACTION.NONE, right: ACTION.NONE, wheel: stacked || gentle ? ACTION.NONE : ACTION.DOLLY }}
    touches={{ one: ACTION.TOUCH_ROTATE, two: gentle ? ACTION.TOUCH_ROTATE : ACTION.TOUCH_DOLLY_ROTATE, three: ACTION.NONE }} />;
}
