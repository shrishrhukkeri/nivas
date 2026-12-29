import { Activity, CircleCheck, Flame, Lock, Maximize, ShieldCheck, TriangleAlert, Wind } from "lucide-react";
import { useCallback, useState } from "react";
import { useText } from "./i18n";
import { Notices, useStage, type NoticeItem } from "./Shell";
import { useStore } from "./store";
import Twin3D, { type ZoneLook } from "./Twin3D";
import type { UnitRow } from "./types";
import { TONES } from "./ui";

const STATUS: Record<string, [string, keyof typeof TONES]> = { critical: ["Alarm", "bad"], warning: ["Warning", "warn"], offline: ["Node offline", "idle"], fault: ["Check sensor", "warn"], stuffy: ["Stuffy", "ok"], good: ["All good", "good"] };
const PROBLEM: Record<string, string> = { offline: "Offline", missing: "No signal", erratic: "Bad readings", frozen: "Stuck", wrong: "Looks wrong", suspect: "Needs a check" };
const STAGE = { alert: "Waiting for reply", paused: "Occupant answered", escalated: "No reply. Go now.", resolved: "Resolved" };
const clock = (s: number) => new Date(s * 1000).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
const place = (u: string) => (u.startsWith("C") ? `Floor ${u[1]} corridor` : `Flat ${u}`);
const floorOf = (u: string) => Number(u.replace("C", "")[0]);

export default function Building() {
  const b = useStore((s) => s.building), layout = useStore((s) => s.config!.layout), { room, sensor } = useText(), { stage, top, bottom, pad } = useStage();
  const [picked, setPicked] = useState<string | null>(null), [home, setHome] = useState(0), [wide, setWide] = useState("");
  // One danger: fly to it. Several, or after "Whole building": stay wide until something new happens.
  const dangers = b?.incidents.filter((i) => i.level === "critical" && i.hazard !== "noise") ?? [], seen = dangers.map((i) => i.id).join();
  const focus = picked ?? (new Set(dangers.map((i) => i.unit)).size === 1 && wide !== seen ? dangers[0].unit : null);
  const look = useCallback((id: string): ZoneLook => {
    const [unit, r] = id.split("/"), u = b?.units.find((x) => x.id === unit), inc = b?.incidents.find((i) => i.unit === unit && i.room === r && i.hazard !== "noise"), f = u?.faults.filter((x) => x.room === r) ?? [];
    const node = f.some((x) => !x.sensor) ? "off" : f.some((x) => x.problem !== "suspect") ? "bad" : f.length ? "warn" : "ok", s = u?.status ?? "good";
    if (inc) return { color: TONES.bad, alarm: inc.hazard, node };
    return { color: node === "off" ? TONES.idle : f.length ? "#f4b63d" : { critical: "#ea6a62", warning: "#f4b63d", stuffy: "#d5cf6a" }[s] ?? "#7fd3b0", tint: node !== "ok" || s === "warning" ? 0.6 : s === "critical" ? 0.35 : 0.14, node };
  }, [b]);
  const tag = useCallback((unit: string) => {
    const s = b?.units.find((x) => x.id === unit)?.status ?? "good";
    return { text: unit, tone: STATUS[s][1], label: `Flat ${unit}, ${STATUS[s][0]}` };
  }, [b]);
  if (!b) return <main className="home loading"><section className="stage" ref={stage} /></main>;
  const active = b.incidents.filter((i) => i.hazard !== "noise"), online = b.units.reduce((n, u) => n + u.online, 0), nodes = b.units.reduce((n, u) => n + u.nodes, 0), faults = b.units.flatMap((u) => u.faults.map((f) => ({ ...f, unit: u.id }))), broken = faults.filter((f) => f.sensor).length;
  const floors = [...new Set(b.units.map((u) => floorOf(u.id)))].sort((x, y) => y - x);
  const choose = (u: string) => setPicked((p) => (p === u ? null : u));
  const notices: NoticeItem[] = [...active].sort((x, y) => Number(y.stage === "escalated") - Number(x.stage === "escalated")).map((i) => ({
    id: `i${i.id}`, tone: i.level === "critical" ? "bad" : "warn", solid: i.level === "critical", icon: i.hazard === "co" ? <Wind size={19} /> : <Flame size={19} />,
    title: `${i.hazard === "co" ? "Carbon monoxide" : "Gas leak"} in ${place(i.unit).toLowerCase().replaceAll(" ", "\u00a0")}`,
    text: `${room(i.room)} · ${i.stage === "escalated" && i.answered ? "They answered. Still go and check." : STAGE[i.stage]}${i.left !== null ? ` ${i.left}\u00a0s` : ""}`,
    more: focus === i.unit && (i.summary || i.node_lost || i.sensor_doubt) ? <span className="extra">{i.node_lost ? "The sensor stopped reporting. Treat it as dangerous." : i.sensor_doubt ? "The sensor also reported a fault. Treat the alarm as real." : i.summary}</span> : undefined,
    value: <strong>{i.value.toLocaleString()}<small>ppm</small></strong>, open: () => setPicked(i.unit),
  }));
  const cell = (u: UnitRow) => { const [label, tone] = STATUS[u.status]; return (
    <button key={u.id} className={`cell tone-${tone}`} aria-pressed={picked === u.id} aria-label={`${place(u.id)}, ${label}`} onClick={() => choose(u.id)}><b>{u.id.startsWith("C") ? "Hall" : u.id}{u.locked && <Lock size={13} />}</b><span><i style={{ background: TONES[tone] }} />{u.id.startsWith("C") && u.status === "good" ? "Good" : label}</span></button>); };
  return (
    <main className="home">
      <section className="stage tall" ref={stage} style={{ "--tone": active.length ? TONES.bad : broken ? TONES.warn : TONES.good } as React.CSSProperties}>
        <Twin3D zones={layout.zones} look={look} focus={focus} home={home} pad={pad} onPick={choose} tag={tag} />
        <div className="stage-top" ref={top}><Notices items={notices} /></div>
        <div className="stage-bottom" ref={bottom}>
          <div className="glass status"><span className={`badge ${active.length ? "bad" : broken || online < nodes ? "warn" : ""}`}>{active.length ? <TriangleAlert size={24} /> : <ShieldCheck size={24} />}</span>
            <div><h1>{active.length ? `${active.length} active alarm${active.length > 1 ? "s" : ""}` : "Everything is safe"}</h1><p>{online} of {nodes} nodes · {broken ? `${broken} sensor${broken > 1 ? "s" : ""} to check` : "sensors OK"}</p></div>
            <button className="icon solid" aria-label={focus ? "Show whole building" : "Reset view"} title={focus ? "Show whole building" : "Reset view"} onClick={() => { setPicked(null); setWide(seen); setHome((n) => n + 1); }}><Maximize size={19} /></button></div>
        </div>
      </section>
      <div className="side">
        <section className="block"><h2 className="label">Floors</h2>
          <div className="floors">{floors.map((f) => { const on = (x: string) => b.units.find((u) => u.id === x)!; return <div key={f}><small>{f}</small>{cell(on(`${f}02`))}{cell(on(`C${f}`))}{cell(on(`${f}01`))}</div>; })}</div>
        </section>
        <section className="block"><h2 className="label">Sensor health</h2>
          <div className="card list">
            {faults.length === 0 && <p className="none"><Activity size={17} />All sensors report normally</p>}
            {faults.slice(0, 8).map((f) => <button key={f.unit + f.room + f.sensor} className="event" onClick={() => setPicked(f.unit)}><i className={f.sensor === "gas" || f.sensor === "co" ? "critical" : "warning"} /><span>{place(f.unit)}, {room(f.room).toLowerCase()}: {f.sensor ? sensor(f.sensor) : "node"}</span><time>{PROBLEM[f.problem]}</time></button>)}
          </div>
        </section>
        <section className="block"><h2 className="label">History</h2>
          <div className="card list">
            {b.history.length === 0 && <p className="none"><CircleCheck size={17} />No incidents yet</p>}
            {b.history.slice(0, 6).map((i) => <div key={i.id} className="event"><i className={i.level} /><span>{i.hazard === "co" ? "CO" : "Gas"} in {place(i.unit).toLowerCase()}, peak {i.peak.toLocaleString()} ppm</span><time>{clock(i.at)}</time></div>)}
          </div>
        </section>
      </div>
    </main>
  );
}
