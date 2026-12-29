import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Component, memo, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { createRoot } from "react-dom/client";
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { create } from "zustand";
import { useStore } from "./store";
import { TEX, type Built, type Mat, type V3 } from "./twin/kit";
import { corridor, FAN, FLAT_D, FLAT_W, flat, GAP, garden, LAMPS, NODES, PANES, person, SPAN, WALL } from "./twin/model";
import { calm, FOV, Rig, type Pad } from "./twin/rig";
import type { Zone } from "./types";

export interface ZoneLook {
  color: string; tint?: number; alarm?: "co" | "lpg" | "noise"; windowOpen?: boolean; people?: number; fan?: boolean; ac?: boolean;
  node?: "ok" | "warn" | "bad" | "off";
}
export interface Tag { text: string; tone: string; icon?: ReactNode; label?: string }
interface Props {
  zones: Zone[]; look: (id: string) => ZoneLook; focus?: string | null; home?: number; single?: boolean; onPick?: (unit: string, room: string) => void;
  /** Label for a flat, or for a room ("101/living") in the single flat view. */
  tag?: (id: string) => Tag | null; pad?: Partial<Pad>;
}

/* ---- Shared geometry and materials: built once, drawn many times ---------------------------------- */
const cache = new Map<string, Built>();
const model = (k: string, f: () => Built) => { if (!cache.has(k)) cache.set(k, f()); return cache.get(k)!; };
let mats: Record<Mat, THREE.Material> | null = null;
function materials() {
  if (mats) return mats;
  const std = (p: THREE.MeshStandardMaterialParameters) => new THREE.MeshStandardMaterial({ vertexColors: true, ...p });
  return (mats = {
    matte: std({ roughness: 0.92 }), satin: std({ roughness: 0.42 }), metal: std({ roughness: 0.28, metalness: 0.75 }), glass: std({ roughness: 0.05, transparent: true, opacity: 0.3, depthWrite: false }),
    glow: new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false }), wood: std({ roughness: 0.58, map: TEX.planks() }), tile: std({ roughness: 0.38, map: TEX.tiles() }),
    shade: new THREE.MeshBasicMaterial({ color: "#000", map: TEX.edge(), transparent: true, depthWrite: false }),
  });
}
const Model = memo(function Model({ built, cast = true }: { built: Built; cast?: boolean }) {
  const m = materials();
  return <>{(Object.keys(built) as Mat[]).map((k) => <mesh key={k} geometry={built[k]} material={m[k]} castShadow={cast && !["glass", "glow", "shade", "wood", "tile"].includes(k)} receiveShadow={k !== "glow" && k !== "shade"} raycast={() => null} />)}</>;
});

/* ---- Living parts ---------------------------------------------------------------------------------- */
const plane = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);

/** Coloured light over a room's floor: calm when the air is fine, strong when it is not. */
function Glow({ zone, look, onPick }: { zone: Zone; look: ZoneLook; onPick?: () => void }) {
  const mat = useRef<THREE.MeshBasicMaterial>(null), target = useMemo(() => new THREE.Color(), []), [hover, setHover] = useState(false);
  useFrame(({ clock }, dt) => {
    if (!mat.current) return;
    mat.current.color.lerp(target.set(look.color), 1 - Math.exp(-dt * 4));
    const goal = look.alarm ? (calm() ? 0.8 : 0.72 + 0.2 * Math.sin(clock.elapsedTime * 4.4)) : (look.tint ?? 0.3) + (hover ? 0.18 : 0);
    mat.current.opacity += (goal - mat.current.opacity) * (1 - Math.exp(-dt * 8));
  });
  return (
    <mesh geometry={plane} position={[zone.x + zone.w / 2, 0.03, zone.z + zone.d / 2]} scale={[zone.w, 1, zone.d]} renderOrder={1}
      onPointerOver={onPick && ((e) => { e.stopPropagation(); setHover(true); document.body.style.cursor = "pointer"; })}
      onPointerOut={onPick && (() => { setHover(false); document.body.style.cursor = ""; })}
      onClick={onPick && ((e) => { if (e.delta < 6) { e.stopPropagation(); onPick(); } })}>
      <meshBasicMaterial ref={mat} color={look.color} map={TEX.tint()} transparent opacity={0} depthWrite={false} toneMapped={false} />
    </mesh>
  );
}

const LED = { ok: "#25d08a", warn: "#ffb020", bad: "#ff4d45", off: "#8a94a3" };
/** The status light on a room's sensor node. */
function Led({ at, state }: { at: V3; state: keyof typeof LED }) {
  const halo = useRef<THREE.SpriteMaterial>(null);
  useFrame(({ clock }) => { if (halo.current) halo.current.opacity = state === "off" ? 0 : calm() ? 0.6 : 0.45 + 0.35 * Math.sin(clock.elapsedTime * (state === "ok" ? 1.8 : 6)); });
  return (
    <group position={[at[0], at[1] + 0.06, at[2] - 0.035]}>
      <mesh><sphereGeometry args={[0.026, 12, 10]} /><meshBasicMaterial color={LED[state]} toneMapped={false} /></mesh>
      <sprite scale={state === "ok" ? 0.34 : 0.62}><spriteMaterial ref={halo} map={TEX.glow()} color={LED[state]} transparent depthWrite={false} toneMapped={false} /></sprite>
    </group>
  );
}

function Pane({ x, z, open }: { x: readonly [number, number]; z: number; open: boolean }) {
  const slide = useRef<THREE.Mesh>(null), half = (x[1] - x[0]) / 2 - 0.05, mid = (x[0] + x[1]) / 2;
  useFrame((_, dt) => {
    if (!slide.current) return;
    const goal = open ? x[0] + half / 2 + 0.08 : mid + half / 2;
    slide.current.position.x += (goal - slide.current.position.x) * (calm() ? 1 : 1 - Math.exp(-dt * 4));
  });
  const y = 0.5 + (WALL - 0.55) / 2;
  return (
    <>
      <mesh position={[x[0] + half / 2 + 0.04, y, z + 0.02]} raycast={() => null}><boxGeometry args={[half, WALL - 0.55, 0.02]} /><meshStandardMaterial color="#a9d2f5" transparent opacity={0.32} roughness={0.05} depthWrite={false} /></mesh>
      <mesh ref={slide} position={[mid + half / 2, y, z - 0.02]} raycast={() => null}><boxGeometry args={[half, WALL - 0.55, 0.02]} /><meshStandardMaterial color="#a9d2f5" transparent opacity={0.32} roughness={0.05} depthWrite={false} /></mesh>
    </>
  );
}

const blade = new RoundedBoxGeometry(0.11, 0.2, 0.012, 2, 0.005).translate(0, 0.12, 0);
function FanHead({ on }: { on: boolean }) {
  const g = useRef<THREE.Group>(null), speed = useRef(0);
  useFrame((_, dt) => { speed.current += ((on && !calm() ? 16 : 0) - speed.current) * (1 - Math.exp(-dt * 1.6)); if (g.current) g.current.rotation.z += speed.current * dt; });
  return (
    <group position={FAN} rotation-y={-0.9}>
      <mesh castShadow><torusGeometry args={[0.25, 0.013, 8, 36]} /><meshStandardMaterial color="#ffffff" roughness={0.4} /></mesh>
      <mesh rotation-x={Math.PI / 2}><cylinderGeometry args={[0.05, 0.06, 0.14, 18]} /><meshStandardMaterial color="#e3e7ec" roughness={0.4} /></mesh>
      <group ref={g}>{[0, 1, 2, 3].map((i) => <mesh key={i} geometry={blade} rotation-z={(i * Math.PI) / 2}><meshStandardMaterial color="#8fb4da" roughness={0.4} transparent opacity={0.9} /></mesh>)}</group>
    </group>
  );
}

/** Soft streaks that show moving air: cool from the AC, fresh through a window. */
function Air({ n, from, to, color, width }: { n: number; from: V3; to: V3; color: string; width: number }) {
  const g = useRef<THREE.Group>(null), dir = useMemo(() => new THREE.Vector3(...to).sub(new THREE.Vector3(...from)), [from, to]), q = useMemo(() => new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize()), [dir]);
  useFrame(({ clock }) => g.current?.children.forEach((m, i) => {
    const k = (clock.elapsedTime * 0.32 + (i * 0.618)) % 1;
    m.position.set(from[0] + ((i + 0.5) / n - 0.5) * width + dir.x * k, from[1] + dir.y * k + Math.sin(k * 5 + i) * 0.04, from[2] + dir.z * k);
    ((m as THREE.Mesh).material as THREE.MeshBasicMaterial).opacity = Math.sin(k * Math.PI) * 0.5;
  }));
  if (calm()) return null;
  return <group ref={g}>{Array.from({ length: n }, (_, i) => <mesh key={i} quaternion={q} raycast={() => null}><capsuleGeometry args={[0.014, 0.42, 4, 8]} /><meshBasicMaterial color={color} transparent opacity={0} depthWrite={false} toneMapped={false} /></mesh>)}</group>;
}
const AC_FROM: V3 = [5.9, 1, 3.7], AC_TO: V3 = [5.9, 0.42, 1.5], WIN_FROM: V3 = [5.5, 0.85, -0.7], WIN_TO: V3 = [5.5, 0.7, 2.4];

/** LPG stays low because it is heavier than air. CO fills the room. */
function Gas({ zone, kind }: { zone: Zone; kind: "co" | "lpg" }) {
  const ref = useRef<THREE.Points>(null), n = 130;
  const [pos, seed] = useMemo(() => [new Float32Array(n * 3), Float32Array.from({ length: n * 3 }, Math.random)], []);
  const top = kind === "lpg" ? 0.5 : 1.45;
  useFrame(({ clock }) => {
    const t = calm() ? 0 : clock.elapsedTime * 0.18, a = ref.current?.geometry.attributes.position;
    if (!a) return;
    for (let i = 0; i < n; i++) {
      const [sx, sy, sz] = [seed[i * 3], seed[i * 3 + 1], seed[i * 3 + 2]];
      a.setXYZ(i, zone.x + 0.4 + (zone.w - 0.8) * (0.5 + 0.5 * Math.sin(sx * 6.28 + t * (1 + sy))), 0.15 + top * (0.5 + 0.5 * Math.sin(sy * 6.28 + t * 1.6)), zone.z + 0.4 + (zone.d - 0.8) * (0.5 + 0.5 * Math.cos(sz * 6.28 + t * (1 + sx))));
    }
    a.needsUpdate = true;
  });
  return (
    <points ref={ref} frustumCulled={false} raycast={() => null} renderOrder={3}>
      <bufferGeometry><bufferAttribute attach="attributes-position" args={[pos, 3]} /></bufferGeometry>
      <pointsMaterial map={TEX.puff()} size={1.25} transparent opacity={0.42} depthWrite={false} color={kind === "lpg" ? "#ff9d2e" : "#ff5a52"} toneMapped={false} />
    </points>
  );
}

const PEOPLE: { at: V3; turn: number; seated: boolean; shirt: string; hair: string }[] = [
  { at: [5.82, 0, 3.4], turn: 0, seated: true, shirt: "#e0705a", hair: "#2d2420" }, { at: [5.02, 0, 3.4], turn: -0.15, seated: true, shirt: "#4d8f8b", hair: "#4a3427" },
  { at: [4.25, 0, 1.25], turn: -1.2, seated: false, shirt: "#e8b84d", hair: "#1f1b1a" }, { at: [7.3, 0, 1.45], turn: 1.3, seated: false, shirt: "#7d6bb0", hair: "#5a3d2b" },
];
function People({ n }: { n: number }) {
  const g = useRef<THREE.Group>(null);
  useFrame(({ clock }) => { if (!calm()) g.current?.children.forEach((p, i) => { p.scale.y = 1 + 0.008 * Math.sin(clock.elapsedTime * 1.7 + i * 2); }); });
  return <group ref={g}>{PEOPLE.slice(0, n).map((p, i) => <group key={i} position={p.at} rotation-y={p.turn}><Model built={model(`person${i}`, () => person(p.seated, p.shirt, p.hair))} /></group>)}</group>;
}

function Flat({ unit, zones, look, onPick, fine, night }: { unit: string; zones: Zone[]; look: Props["look"]; onPick?: Props["onPick"]; fine: boolean; night: boolean }) {
  const mirrored = unit.endsWith("2");
  // Zones arrive in building coordinates. Convert them to flat A coordinates, then mirror the whole group.
  const local = useMemo(() => zones.map((z) => ({ ...z, x: mirrored ? SPAN - z.x - z.w : z.x })), [zones, mirrored]);
  const at = (r: string) => { const z = local.find((q) => q.room === r); return z ? look(z.id) : undefined; };
  const living = at("living"), bedroom = at("bedroom");
  return (
    <group position-x={mirrored ? SPAN : 0} scale-x={mirrored ? -1 : 1}>
      <Model built={model(fine ? "flat" : "flat-lite", () => flat(fine))} />
      {local.map((z) => {
        const l = look(z.id);
        return (
          <group key={z.id}>
            <Glow zone={z} look={l} onPick={onPick && (() => onPick(unit, z.room))} />
            <Led at={NODES[z.room]} state={l.node ?? "ok"} />
            {(l.alarm === "co" || l.alarm === "lpg") && <Gas zone={z} kind={l.alarm} />}
          </group>
        );
      })}
      <Pane {...PANES.living} open={!!living?.windowOpen} /><Pane {...PANES.bedroom} open={!!bedroom?.windowOpen} />
      <FanHead on={!!living?.fan} />
      {living?.windowOpen && <Air n={7} from={WIN_FROM} to={WIN_TO} width={2.4} color={night ? "#8cc4ff" : "#4b9df0"} />}
      {living?.ac && <Air n={6} from={AC_FROM} to={AC_TO} width={0.85} color={night ? "#a8dcff" : "#62b5f5"} />}
      <People n={living?.people ?? 0} />
      {night && LAMPS.map((p, i) => <mesh key={i} geometry={plane} position={[p[0] + (i === 3 ? 0.7 : i ? -0.72 : -0.85), 0.05, p[2] + (i === 1 ? 0.7 : i === 2 ? -0.75 : i ? 0 : -0.85)]} scale={i ? 2.2 : 2.6} renderOrder={2} raycast={() => null}><meshBasicMaterial map={TEX.glow()} color="#ffb765" transparent opacity={fine ? 0.3 : 0.5} blending={THREE.AdditiveBlending} depthWrite={false} toneMapped={false} /></mesh>)}
      {night && !fine && <pointLight position={[5.6, 1.9, 2.4]} color="#ffbf80" intensity={11} distance={8} decay={1.6} />}
      {night && fine && <><pointLight position={[7.2, 1.35, 3.1]} color="#ffbd78" intensity={7} distance={6.5} decay={1.7} /><pointLight position={[7.2, 1.2, 5.5]} color="#ffbd78" intensity={4} distance={4.5} decay={1.7} /><pointLight position={[1.1, 1.3, 1.7]} color="#ffe0b0" intensity={4} distance={4.5} decay={1.7} /><pointLight position={[1.5, 1.5, 5.4]} color="#e6f1ff" intensity={3} distance={4.5} decay={1.7} /></>}
    </group>
  );
}

function Slab({ w, d, x, z, night }: { w: number; d: number; x: number; z: number; night: boolean }) {
  const g = useMemo(() => new RoundedBoxGeometry(w, 0.26, d, 4, 0.1), [w, d]);
  return <mesh geometry={g} position={[x, -0.125, z]} receiveShadow castShadow raycast={() => null}><meshStandardMaterial color={night ? "#aab3c2" : "#eeebe5"} roughness={0.85} /></mesh>;
}

function Storey({ y, hidden, children, shaft, night }: { y: number; hidden: boolean; children: ReactNode; shaft: boolean; night: boolean }) {
  const g = useRef<THREE.Group>(null);
  useFrame((_, dt) => {
    if (!g.current) return;
    const goal = hidden ? y + 14 : y;
    g.current.position.y += (goal - g.current.position.y) * (calm() ? 1 : 1 - Math.exp(-dt * 5));
    g.current.visible = !hidden || g.current.position.y < y + 12;
  });
  return (
    <group ref={g} position-y={y}>
      <Slab w={SPAN + 0.5} d={FLAT_D + 0.5} x={SPAN / 2} z={FLAT_D / 2} night={night} />
      <Model built={model("corridor", corridor)} />
      {shaft && (
        <group raycast={() => null}>
          <mesh position={[9, GAP / 2 + 0.45, 7.02]}><boxGeometry args={[1.5, GAP - 1.5, 0.5]} /><meshStandardMaterial color="#cfe4f5" transparent opacity={night ? 0.16 : 0.3} roughness={0.05} depthWrite={false} /></mesh>
          {([[0.1, 0.1], [17.9, 0.1], [0.1, 6.9], [17.9, 6.9]] as const).map(([x, z]) => <mesh key={`${x}${z}`} position={[x, GAP / 2 + 0.5, z]}><cylinderGeometry args={[0.045, 0.045, GAP - 1.5, 10]} /><meshStandardMaterial color={night ? "#6f7b8f" : "#c5cbd4"} roughness={0.4} metalness={0.4} /></mesh>)}
        </group>
      )}
      {children}
    </group>
  );
}

/* ---- Light, labels and frame ----------------------------------------------------------------------- */
function Light({ night, single }: { night: boolean; single: boolean }) {
  const { gl, scene } = useThree();
  useEffect(() => {
    const p = new THREE.PMREMGenerator(gl), env = p.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = env.texture;
    return () => { scene.environment = null; env.dispose(); p.dispose(); };
  }, [gl, scene]);
  useEffect(() => { scene.environmentIntensity = night ? 0.16 : 0.42; }, [scene, night]);
  const r = single ? 8 : 17;
  return (
    <>
      <hemisphereLight args={night ? ["#93a6cf", "#2c303b", single ? 0.75 : 0.95] : ["#ffffff", "#eee9e2", 1.15]} />
      <directionalLight position={single ? [15, 17, -11] : [24, 26, -21]} target-position={single ? [4, 0, 3.5] : [9, GAP, 3.5]} color={night ? "#b4c6ee" : "#fff7ec"} intensity={night ? 1.0 : 2.5} castShadow shadow-mapSize={[2048, 2048]} shadow-radius={5} shadow-bias={-0.0005} shadow-normalBias={0.03}>
        <orthographicCamera key={r} attach="shadow-camera" args={[-r, r, r, -r, 1, 90]} />
      </directionalLight>
      <directionalLight position={[-14, 12, -10]} color={night ? "#5b78c9" : "#dfeaff"} intensity={night ? 0.35 : 0.55} />
    </>
  );
}

type Anchor = { id: string; at: V3; floor: number };
/** Labels are ordinary buttons over the canvas, moved with the camera, so they stay sharp and work with a keyboard. */
function Labels({ box, anchors, top }: { box: RefObject<HTMLDivElement | null>; anchors: Anchor[]; top: number | null }) {
  const p = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    for (const el of (box.current?.children ?? []) as HTMLCollectionOf<HTMLElement>) {
      const a = anchors.find((q) => q.id === el.dataset.id);
      if (!a) continue;
      p.set(...a.at).project(camera);
      el.style.visibility = p.z > 1 || (top !== null && a.floor !== top) ? "hidden" : "visible";
      el.style.transform = `translate(-50%, -50%) translate(${(((p.x + 1) / 2) * size.width).toFixed(1)}px, ${(((1 - p.y) / 2) * size.height).toFixed(1)}px)`;
    }
  });
  return null;
}

class Safe extends Component<{ children: ReactNode }, { bad: boolean }> {
  state = { bad: false };
  static getDerivedStateFromError() { return { bad: true }; }
  render() { return this.state.bad ? <p className="no3d">3D view needs WebGL</p> : this.props.children; }
}
const Ground = ({ w, d, x, z, y, night }: { w: number; d: number; x: number; z: number; y: number; night: boolean }) => <mesh geometry={plane} position={[x, y, z]} scale={[w, 1, d]} raycast={() => null}><meshBasicMaterial map={TEX.ground()} color="#0b1220" transparent opacity={night ? 0.7 : 0.2} depthWrite={false} toneMapped={false} /></mesh>;

const ROOM_AT: Record<string, V3> = { living: [5.4, 0.95, 1.2], kitchen: [1.5, 0.95, 2.35], bedroom: [5.35, 0.95, 5.2], bathroom: [1.6, 0.95, 5.5] };
const VIEW = { home: new THREE.Vector3(6.2, 10.6, -10.4), flat: new THREE.Vector3(5.2, 11, -10.6), wide: new THREE.Vector3(17, 17.5, -25), tall: new THREE.Vector3(24, 20, -24) };
const box3 = (x0: number, y0: number, z0: number, x1: number, y1: number, z1: number) => new THREE.Box3(new THREE.Vector3(x0, y0, z0), new THREE.Vector3(x1, y1, z1));

function View({ slot, zones, look, focus = null, home = 0, single = false, onPick, tag, pad = {} }: Props & { slot: string }) {
  const night = useStore((s) => s.theme) === "dark", [life, setLife] = useState(0), [seen, setSeen] = useState(true), host = useRef<HTMLDivElement>(null), box = useRef<HTMLDivElement>(null), [tall, setTall] = useState(false);
  const floors = useMemo(() => [...new Set(zones.map((z) => z.floor))], [zones]);
  const byUnit = useMemo(() => zones.reduce((m, z) => m.set(z.unit, [...(m.get(z.unit) ?? []), z]), new Map<string, Zone[]>()), [zones]);
  const top = focus ? Number(focus.replace("C", "")[0]) : null;
  const anchors = useMemo<Anchor[]>(() => single
    ? zones.map((z) => ({ id: z.id, at: ROOM_AT[z.room], floor: 1 }))
    : [...byUnit].filter(([u]) => !u.startsWith("C")).map(([u, zs]) => ({ id: u, at: [u.endsWith("2") ? 12.6 : 5.4, (zs[0].floor - 1) * GAP + 1.75, 3.9], floor: zs[0].floor })), [single, zones, byUnit]);
  const area = useMemo(() => {
    if (single) return [box3(-0.2, -0.25, -0.2, FLAT_W + 0.2, WALL, FLAT_D + 0.2)];
    if (top === null) return [box3(-0.3, 0, -0.3, SPAN + 0.3, 2 * GAP + WALL, FLAT_D + 0.3), box3(-1.7, -0.6, -3, SPAN + 1.7, -0.3, FLAT_D + 1.4)];
    const y = (top - 1) * GAP, x = focus!.startsWith("C") ? 5 : focus!.endsWith("2") ? SPAN - FLAT_W : 0;
    return [box3(x - 0.5, y - 0.2, -0.4, x + FLAT_W + 0.5, y + WALL, FLAT_D + 0.4)];
  }, [single, top, focus]);
  // Draw only while the view is on screen, to spare the phone's battery.
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const io = new IntersectionObserver((all) => setSeen(all[all.length - 1].isIntersecting)), ro = new ResizeObserver(([e]) => setTall(e.contentRect.width < e.contentRect.height * 1.15));
    io.observe(el); ro.observe(el);
    return () => { io.disconnect(); ro.disconnect(); };
  }, []);
  useEffect(() => { (materials().glow as THREE.MeshBasicMaterial).color.setScalar(night ? 1.15 : 0.92); }, [night]);
  const labels = tag ? anchors.map((a) => [a, tag(a.id)] as const).filter((x): x is readonly [Anchor, Tag] => !!x[1]) : [];
  return (
    <Safe>
      <div className="canvas" ref={host}>
        <Canvas key={life} frameloop={seen ? "always" : "never"} shadows="percentage" dpr={[1, 2]} camera={{ fov: FOV, position: [30, 30, -30], near: 1, far: 220 }} gl={{ antialias: true, alpha: true, toneMapping: THREE.NeutralToneMapping }}
          onCreated={({ gl }) => gl.domElement.addEventListener("webglcontextlost", () => setTimeout(() => setLife((n) => n + 1), 300), { once: true })}>
          <Light night={night} single={single} />
          {single ? (
            <>
              {[...byUnit].map(([unit, zs]) => <Flat key={unit} unit={`${unit.slice(0, 2)}1`} zones={unit.endsWith("2") ? zs.map((z) => ({ ...z, x: SPAN - z.x - z.w })) : zs} look={look} onPick={onPick} fine night={night} />)}
              <Slab w={FLAT_W + 0.5} d={FLAT_D + 0.5} x={FLAT_W / 2} z={FLAT_D / 2} night={night} />
              <Ground w={15.6} d={13.8} x={3.7} z={4} y={-0.3} night={night} />
            </>
          ) : (
            <>
              {floors.map((f) => (
                <Storey key={f} y={(f - 1) * GAP} hidden={top !== null && f > top} shaft={f < floors.length && (top === null || f < top)} night={night}>
                  {[...byUnit].filter(([, zs]) => zs[0].floor === f).map(([unit, zs]) => unit.startsWith("C")
                    ? <group key={unit}><Glow zone={zs[0]} look={look(zs[0].id)} onPick={onPick && (() => onPick(unit, "corridor"))} /></group>
                    : <Flat key={unit} unit={unit} zones={zs} look={look} onPick={onPick} fine={false} night={night} />)}
                </Storey>
              ))}
              <Model built={model("garden", garden)} />
              <Ground w={42} d={24} x={8.7} z={3.4} y={-0.8} night={night} />
            </>
          )}
          <Rig key={slot} boxes={area} dir={single ? VIEW.home : focus ? VIEW.flat : tall ? VIEW.tall : VIEW.wide} home={home} gentle={single} pad={{ top: 16, right: 16, bottom: 16, left: 16, ...pad }} />
          {labels.length > 0 && <Labels box={box} anchors={anchors} top={top} />}
        </Canvas>
        {labels.length > 0 && <div className="tags" ref={box}>{labels.map(([a, x]) => <button key={a.id} data-id={a.id} aria-label={x.label ?? x.text} className={`tag tone-${x.tone}`} onClick={() => { const [u, r] = a.id.split("/"); onPick?.(u, r ?? "living"); }}>{x.icon}{x.text}</button>)}</div>}
      </div>
    </Safe>
  );
}

/* ---- One view for the whole app --------------------------------------------------------------------- */
/** Starting a 3D view takes over a second, because the graphics card has to compile it. So there is only one:
 *  it lives in its own element, and each page borrows it. */
const useShown = create<{ slot: string; props: Props | null }>(() => ({ slot: "", props: null }));
const Shown = () => { const { slot, props } = useShown(); return props && <View slot={slot} {...props} />; };
let element: HTMLDivElement | null = null;
function theView() {
  if (!element) {
    element = Object.assign(document.createElement("div"), { className: "twin" });
    createRoot(element).render(<Shown />);
  }
  return element;
}

export default function Twin3D(props: Props) {
  const here = useRef<HTMLDivElement>(null), slot = useId();
  useLayoutEffect(() => {
    const at = here.current!, view = theView();
    at.append(view);
    return () => { if (view.parentNode === at) view.remove(); };
  }, []);
  useLayoutEffect(() => { if (element?.parentNode === here.current) useShown.setState({ slot, props }); });
  return <div className="twin" ref={here} />;
}
