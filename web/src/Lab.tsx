import { Activity, AirVent, Bath, BedDouble, Building2, Cable, ChefHat, CloudOff, CookingPot, Flame, Leaf, Maximize, Power, RefreshCw, Sofa, Sun, TriangleAlert, Unplug, Users, Volume2, WifiOff, Wind } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useText } from "./i18n";
import { Notices, useStage, type NoticeItem } from "./Shell";
import { api, oops, useStore } from "./store";
import Twin3D, { type Tag, type ZoneLook } from "./Twin3D";
import type { Fault, LabState } from "./types";
import { co2Color, scale, Switch, tempColor, TONES } from "./ui";

const ICONS: Record<string, typeof Sun> = { users: Users, sun: Sun, chef: ChefHat, flame: Flame, alert: TriangleAlert, volume: Volume2, wifi: WifiOff, wind: Wind, unplug: Unplug, activity: Activity, cable: Cable };
type Metric = "co2" | "t" | "gas";
const gasColor = (v: number) => scale(v, [[0, "#9fd9c1"], [0.35, "#f4c95d"], [1, "#ea4a43"]]);
const SCALE: Record<Metric, { stops: string[]; from: string; to: string }> = {
  co2: { stops: ["#7fd3b0", "#a8d8a0", "#f4c95d", "#ec6a5c"], from: "450", to: "1,500 ppm" }, t: { stops: ["#6fa8f5", "#86d3b4", "#f4c95d", "#ec6a5c"], from: "20°", to: "34°" }, gas: { stops: ["#9fd9c1", "#f4c95d", "#ea4a43"], from: "Clear", to: "Alarm" },
};
const show = (v: number | null, unit: string) => (v === null ? "--" : `${v}${unit}`);

const ROOM_ICON: Record<string, typeof Sun> = { living: Sofa, bedroom: BedDouble, kitchen: CookingPot, bathroom: Bath };
const STAGE: Record<string, string> = { alert: "Help in", paused: "Answered", escalated: "Help called", resolved: "Resolved" };
const PROBLEM: Record<string, string> = { offline: "node offline", missing: "no signal", erratic: "bad readings", frozen: "stuck", wrong: "looks wrong", suspect: "needs a check" };

export default function Lab() {
  const layout = useStore((s) => s.config!.layout), [lab, setLab] = useState<LabState | null>(null), [unit, pickUnit] = useState(""), [metric, setMetric] = useState<Metric>("co2"), [speed, setSpeed] = useState(1), [home, setHome] = useState(0), { stage, top, bottom, pad } = useStage(), { room, sensor } = useText();
  /** Opening a flat, or going back to the building, starts its options at the top. Moving between flats keeps your place. */
  const setUnit = useCallback((u: string) => { if (!unit !== !u) scrollTo(0, 0); pickUnit(u); }, [unit]);
  const turn = useRef(0), line = useRef<Promise<unknown>>(Promise.resolve());
  const load = useCallback(async () => {
    const at = turn.current, next = await api<LabState>("lab").catch(() => null);
    if (next?.scenes && at === turn.current) setLab(next);        // an answer from before the last press would undo it on screen
  }, []);
  useEffect(() => { void load(); const id = setInterval(load, 1000); return () => clearInterval(id); }, [load]);
  /** Shown at once, sent in order, then checked against the hub. */
  const send = (path: string, body: object, change: (l: LabState) => LabState) => {
    turn.current++;
    setLab((l) => l && change(l));
    const mine = turn.current;
    line.current = line.current.then(() => api(path, body)).catch(oops).then(() => { if (mine === turn.current) { turn.current++; void load(); } });
  };
  const flip = (key: string) => {
    const on = !lab?.scenes[unit]?.includes(key);
    if (on && (key === "co" || key === "lpg")) setMetric("gas");
    if (on && key === "heat") setMetric("t");
    send("lab/scene", { scene: key, unit, on }, (l) => ({ ...l, scenes: { ...l.scenes, [unit]: on ? [...l.scenes[unit], key] : l.scenes[unit].filter((k) => k !== key) } }));
  };
  const faults = useMemo(() => new Map<string, Fault[]>(lab?.units.flatMap((u) => [...new Set(u.faults.map((f) => f.room))].map((r): [string, Fault[]] => [`${u.id}/${r}`, u.faults.filter((f) => f.room === r)])) ?? []), [lab]);
  const look = useCallback((id: string): ZoneLook => {
    const z = lab?.zones[id], f = faults.get(id);
    if (!lab || !z) return { color: TONES.idle };
    const gas = Math.max(z.co / 100, z.lpg / 2000);
    return { tint: 0.72, node: !z.online ? "off" : f ? (f.every((x) => x.problem === "suspect") ? "warn" : "bad") : "ok", windowOpen: z.window, fan: z.fan, ac: z.ac, color: metric === "co2" ? co2Color(z.co2) : metric === "t" ? tempColor(z.t) : gasColor(gas), alarm: gas >= 1 ? (z.co / 100 > z.lpg / 2000 ? "co" : "lpg") : undefined, people: Math.min(4, lab.people[id] ?? 0) };
  }, [lab, metric, faults]);
  const zones = useMemo(() => (unit ? layout.zones.filter((z) => z.unit === unit) : layout.zones), [layout, unit]);
  const tag = useCallback((id: string): Tag | null => {
    if (!unit) return { text: id, tone: lab?.incidents.some((i) => i.unit === id) ? "bad" : lab?.scenes[id]?.length ? "accent" : "plain", label: `Flat ${id}` };
    const z = lab?.zones[id], name = id.split("/")[1], Icon = ROOM_ICON[name];
    if (!z) return null;
    // In the gas view, name a room if it has a gas sensor or if gas has reached it
    if (metric === "gas" && name !== "kitchen" && name !== "bathroom" && Math.max(z.co / 100, z.lpg / 2000) < 0.1) return null;
    const lpg = name === "kitchen" || z.lpg / 2000 > z.co / 100;
    return { icon: <Icon size={15} />, tone: Math.max(z.co / 100, z.lpg / 2000) >= 1 ? "bad" : z.online ? "room" : "idle", label: room(name), text: metric === "co2" ? `${z.co2.toLocaleString()} ppm` : metric === "t" ? `${z.t.toFixed(0)}°` : `${lpg ? "LPG" : "CO"} ${(lpg ? z.lpg : z.co).toLocaleString()}` };
  }, [lab, unit, metric, room]);
  const live = lab?.live[unit] ?? [];
  const k = lab?.kpi, bar = SCALE[metric], on = lab?.scenes[unit] ?? [], here = (u: string) => !unit || u === unit, where = (u: string) => (unit ? "" : u.startsWith("C") ? `Floor ${u[1]} corridor, ` : `Flat ${u}, `), spot = (u: string, r: string) => (unit ? room(r) : `${where(u)}${room(r).toLowerCase()}`);
  // What the hub has worked out for itself from the sensors
  const notices: NoticeItem[] = [
    ...(lab?.incidents ?? []).filter((i) => here(i.unit)).map((i): NoticeItem => {
      const off = i.hazard !== "noise" && !lab?.scenes[i.unit]?.includes(i.hazard);
      return { id: `i${i.id}`, tone: i.level === "critical" ? "bad" : "warn", solid: i.level === "critical", icon: i.hazard === "co" ? <Wind size={19} /> : i.hazard === "lpg" ? <Flame size={19} /> : <Volume2 size={19} />,
        title: i.hazard === "co" ? "Carbon monoxide" : i.hazard === "lpg" ? "Gas leak" : "Loud sound", value: <strong>{i.value.toLocaleString()}<small>{i.hazard === "noise" ? "dB" : "ppm"}</small></strong>,
        text: `${spot(i.unit, i.room)} · ${i.sensor_doubt ? "Sensor lost, alarm stays on" : off ? "Fixed, clearing" : `${STAGE[i.stage]}${i.left !== null ? ` ${i.left}\u00a0s` : ""}`}`, open: unit ? undefined : () => setUnit(i.unit),
        short: unit ? (i.hazard === "co" ? "CO alarm" : i.hazard === "lpg" ? "Gas leak" : "Loud sound") : `${i.unit.startsWith("C") ? "Corridor" : i.unit} ${i.hazard === "co" ? "CO" : i.hazard === "lpg" ? "Gas" : "Sound"}`, brief: i.sensor_doubt ? "Sensor lost" : off ? "Clearing" : i.left !== null ? `${i.left}\u00a0s` : STAGE[i.stage] };
    }),
    // A leak nobody can detect is said out loud here, so a test never looks safer than it is
    ...layout.units.filter((u) => here(u) && lab?.scenes[u]?.includes("lpg") && faults.get(`${u}/kitchen`)?.some((f) => (f.sensor === "gas" && f.problem !== "suspect") || !f.sensor) && !lab.incidents.some((i) => i.unit === u && i.hazard === "lpg")).map((u): NoticeItem => ({ id: `blind${u}`, tone: "bad", icon: <TriangleAlert size={19} />, title: "This leak can't be detected", short: "Leak not detected", text: `${where(u)}The gas sensor is out. Resident and manager were warned.`, open: unit ? undefined : () => setUnit(u) })),
    ...(lab?.units ?? []).filter((u) => here(u.id)).flatMap((u) => u.faults.map((f): NoticeItem => ({ id: `f${u.id}${f.room}${f.sensor}`, tone: "warn", icon: f.sensor ? <Unplug size={19} /> : <WifiOff size={19} />, title: `${room(f.room)}: ${f.sensor ? `${sensor(f.sensor)} ` : ""}${PROBLEM[f.problem]}`, text: unit ? undefined : `Flat ${u.id}`, short: `${unit ? "" : `${u.id} `}${f.sensor ? `${sensor(f.sensor)} ` : ""}${PROBLEM[f.problem]}`.replace(/^[a-z]/, (c) => c.toUpperCase()), open: unit ? undefined : () => setUnit(u.id) }))),
  ];
  // What NIVAS has done by itself
  for (const u of layout.units.filter(here)) {
    const a = lab?.auto[u], scenes = lab?.scenes[u] ?? [], at = unit ? "" : `Flat ${u} · `, open = unit ? undefined : () => setUnit(u), pre = unit ? "" : `${u} `;
    if (!a) continue;
    const hot = a.why.includes("heat"), crowd = a.why.includes("crowd"), held = a.blocked === "locked" ? "Waiting. Switches are locked for safety" : a.blocked ? "Waiting for the living room node" : "";
    const say = (id: string, icon: NoticeItem["icon"], title: string, text: string, short: string, brief?: string) => notices.push({ id: `${id}${u}`, tone: "info", icon, title, text: at + text, short: pre + short, brief, open });
    if (hot) say("hot", held ? <Sun size={19} /> : <AirVent size={19} />, held ? "It is hot" : `AC turned on at ${a.set}°`, held || "It is hot. Fan on too", held ? "Hot" : `AC on ${a.set}°`, held ? "Waiting" : "+ fan");
    if (crowd) say("crowd", <Users size={19} />, held ? "More people" : a.ac ? `AC set to ${a.set}°` : "Fan turned on", held || (a.ac ? "More people. Fan on too" : "More people"), held || hot ? "More people" : a.ac ? `AC ${a.set}°` : "Fan on", held ? "Waiting" : hot ? "AC lower" : a.ac ? "+ fan" : undefined);
    if (a.saved) say("saved", <Leaf size={19} />, "Saving power", "AC and fan are off", "Saving power", "AC, fan off");
    if ((scenes.includes("heat") && !hot) || (scenes.includes("guests") && !crowd)) {
      if (!a.on) say("kept", <Power size={19} />, "Automatic comfort is off", "Turn it on in Home, under Controls", "Automatic comfort is off");
      else if (a.paused) say("kept", <Power size={19} />, "Your settings are kept", "Someone used a switch", "Your settings are kept");
    }
  }
  const floors = [...new Set(layout.units.map((u) => u[0]))].sort().reverse();
  return (
    <main className="home lab">
      <section className="stage" ref={stage}>
        <Twin3D key={unit} zones={zones} single={!!unit} look={look} home={home} pad={pad} onPick={(u) => !unit && !u.startsWith("C") && setUnit(u)} tag={tag} />
        <div className="stage-top" ref={top}><Notices items={notices} slim /></div>
        <div className="stage-bottom" ref={bottom}>
          <div className="glass metric"><div className="seg">{([["co2", "CO₂"], ["t", "Heat"], ["gas", "Gas"]] as [Metric, string][]).map(([m, n]) => <button key={m} aria-pressed={metric === m} onClick={() => setMetric(m)}>{n}</button>)}</div>
            <div className="scale"><span>{bar.from}</span><i style={{ background: `linear-gradient(90deg, ${bar.stops.join()})` }} /><span>{bar.to}</span></div>
            <button className="icon" aria-label="Reset view" title="Reset view" onClick={() => setHome((n) => n + 1)}><Maximize size={16} /></button></div>
        </div>
      </section>
      <div className="side">
        <div className="picker"><div className="seg flats" role="group" aria-label="View"><button aria-pressed={!unit} aria-label="Whole building" title="Whole building" onClick={() => setUnit("")}><Building2 size={18} /></button>{[...layout.units].sort().map((u) => <button key={u} aria-pressed={u === unit} aria-label={`Flat ${u}`} className={lab?.scenes[u]?.length ? "live" : ""} onClick={() => setUnit(u)}>{u}</button>)}</div></div>
        <section className="block">
          {unit ? (
            <>
              <div className="headline"><div><h1>Flat {unit}</h1><p>{live.length === layout.scenes.length ? "Running on real sensors" : on.length ? `${on.length} on` : "Switch on any mix"}</p></div>
                <button className="ghost" disabled={!on.length} onClick={() => send("lab/clear", { unit }, (l) => ({ ...l, scenes: { ...l.scenes, [unit]: [] } }))}><Power size={16} />All off</button></div>
              <div className="scenes">
                {live.length > 0 && <p className="card livenote"><Activity size={18} />Real nodes run {live.length === layout.scenes.length ? "this flat" : "part of this flat"}. Try it for real, or simulate it in another flat.</p>}
                {layout.scenes.map((s) => { const Icon = ICONS[s.icon] ?? Sun, is = on.includes(s.key); return (
                  <button key={s.key} role="switch" aria-checked={is} aria-label={s.title} aria-description={s.hint} title={s.hint} disabled={live.includes(s.key)} className={is ? "ran" : ""} onClick={() => flip(s.key)}><Icon size={21} /><span><b>{s.title}</b><small>{s.hint}</small></span><i className={`switch ${is ? "on" : ""}`} aria-hidden><i /></i></button>); })}
              </div>
            </>
          ) : (
            <>
              <div className="headline"><div><h1>Lab</h1><p>Pick a flat to set what happens there</p></div>
                <button className="ghost" onClick={() => { setSpeed(1); send("lab/reset", {}, (l) => ({ ...l, scenes: Object.fromEntries(Object.keys(l.scenes).map((u) => [u, []])) })); }}><RefreshCw size={16} />Reset</button></div>
              <div className="floors pair">{floors.map((f) => <div key={f}><small>{f}</small>{["2", "1"].map((e) => { const u = `${f}0${e}`, list = lab?.scenes[u] ?? [], alarm = lab?.incidents.some((i) => i.unit === u); return (
                <button key={u} className={`cell ${alarm ? "tone-bad" : ""}`} aria-label={`Flat ${u}, ${list.length} scenes on`} onClick={() => setUnit(u)}><b>{u}</b><span className="icons">{list.length ? list.slice(0, 4).map((x) => { const s = layout.scenes.find((y) => y.key === x)!, Icon = ICONS[s.icon] ?? Sun; return <Icon key={x} size={16} aria-label={s.title} />; }) : <em>Ordinary evening</em>}{list.length > 4 && <small>+{list.length - 4}</small>}</span></button>); })}</div>)}</div>
            </>
          )}
        </section>
        <section className="block"><h2 className="label">Measured live</h2>
          <div className="kpis">
            <div><b>{show(k?.help_s ?? null, " s")}</b><span>Until help is called</span></div>
            <div><b>{show(k?.answer_s ?? null, " s")}</b><span>Typical AI reply</span></div>
            <div><b>{show(k?.schema_first ?? null, "%")}</b><span>AI replies valid first time</span></div>
            <div><b>{show(k?.forecast_error ?? null, "%")}</b><span>CO₂ forecast error</span></div>
          </div>
        </section>
        <section className="block"><h2 className="label">Simulation</h2>
          <div className="card list settings">
            <div className="row"><span>Time<small>Alarms always run in real time</small></span><div className="seg small">{[1, 10, 60].map((x) => <button key={x} aria-pressed={speed === x} onClick={() => { setSpeed(x); void api("lab/speed", { speed: x }).catch(oops); }}>{x}×</button>)}</div></div>
            <div className="row"><span>Internet<small>{lab?.groq_configured ? "Turn off to show offline mode" : "Running fully on the hub"}</small></span>{lab?.groq_configured ? <Switch label="Internet" on={lab.groq_online} onChange={(v) => send("lab/internet", { online: v }, (l) => ({ ...l, groq_online: v }))} /> : <CloudOff size={20} />}</div>
          </div>
        </section>
      </div>
    </main>
  );
}
