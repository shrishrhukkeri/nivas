import { AnimatePresence, motion } from "motion/react";
import { Activity, AirVent, ArrowUp, ChevronRight, Bath, BedDouble, Check, CookingPot, Fan, Flame, Lock, Minus, Plus, ShieldAlert, Sofa, Sparkles, TriangleAlert, Unplug, Wind, X } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useText, type Key } from "./i18n";
import { Notices, useStage, type NoticeItem } from "./Shell";
import { api, press, useStore } from "./store";
import type { Tag, ZoneLook } from "./Twin3D";
import type { Card, DeviceState, FlatState, RoomName } from "./types";
import { Chart, co2Color, co2Tone, Sheet, Switch, TONES } from "./ui";

const Twin3D = lazy(() => import("./Twin3D"));
const ROOMS: [RoomName, typeof Sofa][] = [["living", Sofa], ["bedroom", BedDouble], ["kitchen", CookingPot], ["bathroom", Bath]];
const HAZARD = ["co_", "lpg_", "noise_"];
const fail = (e: Error) => console.warn(e.message);

function AirRing({ value, tone }: { value: number | null; tone: string }) {
  const c = 2 * Math.PI * 34;
  return (
    <div className="air" role="img" aria-label={value === null ? "Air unknown" : `Air ${value} of 100`}>
      <svg viewBox="0 0 80 80"><circle cx="40" cy="40" r="34" /><motion.circle cx="40" cy="40" r="34" stroke={tone} strokeDasharray={c} initial={false} animate={{ strokeDashoffset: c * (1 - (value ?? 0) / 100) }} transition={{ duration: 0.8 }} /></svg>
      <strong>{value ?? "–"}</strong>
    </div>
  );
}

function Answer({ card, onClose, readOnly, bare }: { card: Card; onClose: () => void; readOnly: boolean; bare?: boolean }) {
  const { t, say } = useText();
  const act = (id: string) => void press("action", { card: card.id, action: id }, (f) => ({ ...f, cards: f.cards.map((c) => (c.id === card.id && !c.done?.includes(id) ? { ...c, done: [...(c.done ?? []), id] } : c)) }));
  const stuck = useStore((s) => !!s.flat && (s.flat.locked || !s.flat.rooms.living.online));
  const doable = (id: string) => ["open_window", "close_window"].includes(id) || (!stuck && ["fan_on", "ac_on", "ac_save"].includes(id));
  return (
    <motion.section layout="position" className={bare ? "answer bare" : "card answer"} initial={{ opacity: 0, y: bare ? 0 : 14 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: 0.97 }}>
      {!bare && <header><Sparkles size={18} /><h3>{card.question || say("alert", card.kind, { room: card.room, sensor: card.sensor })}</h3><button className="icon" onClick={onClose} aria-label={t("dismiss")}><X size={18} /></button></header>}
      {card.thinking && card.source === "rules" && card.question ? <div className="shimmer" aria-label={t("checking")}><i /><i /></div> : <p>{card.reply.explanation.replace(/CO2/g, "CO₂")}</p>}
      <ul>
        {card.reply.actions.filter((a) => a !== "all_good").map((a) => {
          const done = card.done?.includes(a), effect = say("effect", a, card.params[a]);
          return (
            <li key={a}>
              <div><b>{say("action", a, card.params[a])}</b>{effect && <span>{effect}</span>}</div>
              {doable(a) && !readOnly && <button className={done ? "done" : ""} disabled={done} onClick={() => act(a)}>{done ? <><Check size={16} />{t("done")}</> : a.includes("window") ? t("opened") : t("do_it")}</button>}
            </li>
          );
        })}
      </ul>
      <footer>{t(`by_${card.source}` as Key)}{card.reviewed && card.source === "local" ? `, ${t("reviewed")}` : ""}{card.thinking && <em> · {t("checking")}</em>}</footer>
    </motion.section>
  );
}

function Ask() {
  const { t, lang } = useText(), [q, setQ] = useState(""), [error, setError] = useState("");
  const send = async (text: string) => {
    if (text.trim().length < 2) return;
    setQ("");
    setError("");
    await api("ask", { question: text, lang }).catch((e: Error) => setError(e.message));
  };
  return (
    <section className="ask">
      <form onSubmit={(e) => { e.preventDefault(); void send(q); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("ask")} aria-label={t("ask")} maxLength={300} enterKeyHint="send" />
        <button aria-label="Send" disabled={q.trim().length < 2}><ArrowUp size={20} /></button>
      </form>
      <div className="chips">{(["q1", "q2", "q3"] as const).map((k) => <button key={k} onClick={() => void send(t(k))}>{t(k)}</button>)}</div>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}

function RoomSheet({ name, flat, onClose }: { name: RoomName | null; flat: FlatState; onClose: () => void }) {
  const { t, room } = useText();
  const keys = name === "kitchen" ? ["lpg", "t", "rh"] : name === "bathroom" ? ["co", "t", "rh"] : ["co2", "t", "rh"];
  const [key, setKey] = useState("co2"), [data, setData] = useState<{ points: [number, number][]; forecast: [number, number][] }>({ points: [], forecast: [] });
  const shown = keys.includes(key) ? key : keys[0];
  useEffect(() => {
    if (!name) return;
    let on = true;
    const load = () => api<typeof data>(`series?room=${name}&key=${shown}`).then((d) => on && setData(d)).catch(fail);
    void load();
    const id = setInterval(load, 4000);
    return () => { on = false; clearInterval(id); };
  }, [name, shown]);
  if (!name) return <Sheet open={false} onClose={onClose} title=""><i /></Sheet>;
  const r = flat.rooms[name], label: Record<string, string> = { co2: "CO₂", t: t("temp"), rh: t("humidity"), lpg: t("gas"), co: t("co") };
  const unit: Record<string, string> = { co2: "ppm", t: "°C", rh: "%", lpg: "ppm", co: "ppm" }, v = r[shown as "co2"];
  return (
    <Sheet open onClose={onClose} title={room(name)}>
      <div className="seg">{keys.map((k) => <button key={k} aria-pressed={k === shown} onClick={() => { setKey(k); setData({ points: [], forecast: [] }); }}>{label[k]}</button>)}</div>
      <p className="big">{v === undefined ? "--" : Math.round(v)}<small>{unit[shown]}</small></p>
      <Chart {...data} unit={unit[shown]} limit={shown === "co2" ? 1000 : shown === "co" ? 100 : shown === "lpg" ? 2000 : undefined} />
      <div className="legend"><span>{t("last_hour")}</span>{data.forecast.length > 0 && <span className="ahead">{t("next15")}</span>}</div>
      {r.window !== undefined && <div className="row"><span>{t("window")}</span><b>{r.window ? t("open") : t("closed")}</b></div>}
      {!r.online && <div className="row bad"><span>{t("offline")}</span></div>}
    </Sheet>
  );
}

const NAME_ORDER: RoomName[] = ["living", "bedroom", "kitchen", "bathroom"];
const dotOf = (s: DeviceState) => (s === "ok" ? TONES.good : s === "warming" ? "var(--accent)" : s === "offline" ? TONES.idle : s === "suspect" ? TONES.warn : TONES.bad);
export const deviceCounts = (f: FlatState) => {
  const all = Object.values(f.devices).filter((d) => d.node !== "absent").flatMap((d) => Object.values(d.sensors));
  return { all: all.length, bad: all.filter((s) => s !== "ok" && s !== "warming").length };
};

/** Is the gas or CO sensor in this room unable to protect? */
const gap = (f: FlatState, n: RoomName) => ["gas", "co"].some((d) => { const s = f.devices[n]?.sensors[d]; return s !== undefined && f.devices[n].node !== "absent" && !["ok", "suspect", "warming"].includes(s); });

/** A fault card disappears once the sensor or node works again. */
const repaired = (f: FlatState, c: Card) => {
  const d = f.devices[c.room as RoomName];
  return c.kind.startsWith("fault_") ? d?.sensors[c.sensor] === "ok" : (c.kind === "node_down" || c.kind === "flat_down") && d?.node === "ok";
};

function DevicesSheet({ open, onClose, flat }: { open: boolean; onClose: () => void; flat: FlatState }) {
  const { t, room, sensor } = useText();
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  return (
    <Sheet open={open} onClose={onClose} title={t("sensors")}>
      {NAME_ORDER.filter((n) => flat.devices[n]?.node !== "absent").map((n) => (
        <section key={n} className="node"><h3>{room(n)}<em className={flat.rooms[n].real ? "real" : ""}>{t(flat.rooms[n].real ? "real_node" : "simulated")}</em></h3>
          {Object.entries(flat.devices[n].sensors).map(([d, s]) => <div key={d} className="dev"><i style={{ background: dotOf(s) }} /><span>{cap(sensor(d))}</span><b className={s === "ok" ? "" : "attention"}>{t(`st_${s}` as Key)}</b></div>)}
        </section>
      ))}
    </Sheet>
  );
}

/** What a card is about. A newer card about the same thing takes its place, also while it is open. */
const about = (c: Card) => `${c.kind} ${c.room} ${c.sensor ?? ""}`;

const TINT = { good: 0.1, warn: 0.55, bad: 0.65 };
const nodeLight = (f: FlatState, n: RoomName): ZoneLook["node"] => {
  const d = f.devices[n], s = Object.values(d.sensors);
  return d.node !== "ok" ? "off" : s.some((x) => ["missing", "erratic", "frozen", "wrong"].includes(x)) ? "bad" : s.includes("suspect") ? "warn" : "ok";
};

export default function Home() {
  const flat = useStore((s) => s.flat), layout = useStore((s) => s.config!.layout), { t, room, say, lang } = useText(), { stage, top, bottom, pad } = useStage();
  const [open, setOpen] = useState<RoomName | null>(null), [devices, setDevices] = useState(false), [gone, setGone] = useState<number[]>([]), [felt, setFelt] = useState<number | null>(null), [detail, setDetail] = useState<string | null>(null);
  const unit = flat?.unit, zones = useMemo(() => layout.zones.filter((z) => z.unit === unit), [layout, unit]);
  const look = useCallback((id: string): ZoneLook => {
    const name = id.split("/")[1] as RoomName, r = flat?.rooms[name], inc = flat?.incidents.find((i) => i.room === name && i.hazard !== "noise");
    if (!flat || !r || !r.online) return { color: TONES.idle, tint: 0.45, node: "off" };
    const color = inc ? TONES.bad : r.co2 !== undefined ? co2Color(r.co2) : name === "living" || name === "bedroom" ? TONES.idle : gap(flat, name) ? "#f4b63d" : co2Color(420);
    return {
      color, tint: r.co2 !== undefined ? TINT[co2Tone(r.co2)] : gap(flat, name) ? 0.55 : 0.1, alarm: inc?.hazard, windowOpen: !!r.window, node: nodeLight(flat, name),
      ...(name === "living" && { people: flat.guests ? 4 : flat.occupancy === "empty" || flat.occupancy === "unknown" ? 0 : 1, fan: !!flat.fan, ac: !!flat.ac.on }),
    };
  }, [flat]);
  const tag = useCallback((id: string): Tag | null => {
    const name = id.split("/")[1] as RoomName, r = flat?.rooms[name], Icon = ROOMS.find(([n]) => n === name)![1], inc = flat?.incidents.find((i) => i.room === name && i.hazard !== "noise");
    if (!flat || !r) return null;
    const light = nodeLight(flat, name), text = !r.online ? t("offline") : inc ? `${inc.value.toLocaleString()} ppm` : light !== "ok" ? t("check") : r.t !== undefined ? `${r.t.toFixed(0)}°` : "--";
    return { text, icon: <Icon size={15} />, tone: !r.online ? "idle" : inc ? "bad" : light !== "ok" ? "warn" : "room", label: `${room(name)}, ${text}` };
  }, [flat, t, room]);
  if (!flat || !flat.ready) return <main className="home loading"><section className="stage" ref={stage} /></main>;
  const family = flat.who.startsWith("family"), hazards = flat.incidents.filter((i) => i.hazard !== "noise"), hazard = hazards[0], low = (s: string) => (lang === "en" ? s.toLowerCase() : s);
  const known = flat.air !== null, air = flat.air ?? 0, count = deviceCounts(flat);
  const blind = (["kitchen", "bathroom"] as RoomName[]).find((n) => gap(flat, n));
  const tone = hazard ? TONES.bad : blind ? TONES.warn : !known ? TONES.idle : air >= 72 ? TONES.good : air >= 45 ? TONES.warn : TONES.bad;
  const title = hazard ? t("danger", { room: low(room(hazard.room)) }) : blind ? t("blind", { room: low(room(blind)) }) : t(!known ? "air_unknown" : air >= 72 ? "air_good" : air >= 45 ? "air_fair" : "air_poor");
  const cards = flat.cards.filter((c) => !gone.includes(c.id) && !HAZARD.some((h) => c.kind.startsWith(h)) && !repaired(flat, c));
  const asked = cards.find((c) => c.kind === "question"), advice = cards.filter((c) => c.kind !== "question").filter((c, i, l) => l.findIndex((x) => about(x) === about(c)) === i), shown = advice.find((c) => about(c) === detail);
  const hide = (id: number) => { setGone((g) => [...g, id]); setDetail(null); };
  const heading = (c: Card) => say("alert", c.kind, { room: c.room, sensor: c.sensor });
  const notices: NoticeItem[] = [
    ...hazards.map((i) => ({ id: `h${i.id}`, tone: i.level === "critical" ? "bad" as const : "warn" as const, solid: i.level === "critical", icon: i.hazard === "co" ? <Wind size={19} /> : <Flame size={19} />, title: say("alert", `${i.hazard}_${i.level}`, { room: i.room, unit: i.unit }),
      text: i.level === "critical" && (!family || i.stage === "escalated") ? t("tap_help") : undefined, value: <strong>{i.value.toLocaleString()}<small>ppm</small></strong>, open: i.level === "critical" && (!family || i.stage === "escalated") ? () => useStore.setState({ alarmHidden: [] }) : undefined })),
    ...flat.near.map((n) => ({ id: `n${n.unit}${n.hazard}`, tone: "bad" as const, icon: <ShieldAlert size={19} />, title: say("alert", `near_${n.hazard}`), text: t("near") })),
    ...advice.map((c) => { const fault = c.kind.startsWith("fault_") || c.kind.endsWith("_down"); return { id: `c${c.id}`, tone: fault ? "warn" as const : "info" as const, icon: fault ? c.kind.startsWith("fault_missing") || c.kind.endsWith("_down") ? <Unplug size={19} /> : <TriangleAlert size={19} /> : <Sparkles size={19} />, title: heading(c), text: c.reply.explanation, open: () => setDetail(about(c)), close: () => hide(c.id) }; }),
  ];
  const down = !flat.rooms.living.online;            // the fan and AC hang on this node
  const feel = (v: number) => { setFelt(v); void press("feel", { vote: v }, (f) => f); setTimeout(() => setFelt(null), 1800); };
  const ctl = (b: { fan?: boolean; ac?: boolean; set?: number }) => void press("control", b, (f) => (f.locked ? f : {
    ...f, fan: b.fan === undefined ? f.fan : +b.fan, ac: { on: b.ac === undefined ? f.ac.on : +b.ac, set: b.set ?? f.ac.set } }));
  return (
    <main className="home">
      <section className="stage" ref={stage} style={{ "--tone": tone } as React.CSSProperties}>
        <Suspense fallback={null}><Twin3D zones={zones} look={look} tag={tag} single pad={pad} onPick={(_, r) => setOpen(r as RoomName)} /></Suspense>
        <div className="stage-top" ref={top}><Notices items={notices} /></div>
        <div className="stage-bottom" ref={bottom}>
          <div className="glass status"><AirRing value={hazard ? 0 : flat.air} tone={tone} />
            <div><h1>{title}</h1><p>{[known && `CO₂ ${flat.co2} ppm`, flat.comfort && !hazard && t(flat.comfort.label as Key), flat.rooms.living.t !== undefined && `${flat.rooms.living.t.toFixed(0)}°`, flat.speed > 1 && `${flat.speed}×`].filter(Boolean).join(" · ")}</p>
              {flat.forecast !== null && flat.co2 !== null && Math.abs(flat.forecast - flat.co2) >= 100 && !hazard && <p className={`soon ${co2Tone(flat.forecast)}`}>{t("soon", { n: Math.round(flat.forecast / 10) * 10 })}</p>}</div></div>
        </div>
      </section>
      <div className="side">
        <section className="block"><h2 className="label">{t("controls")}</h2>
          <div className="tiles">
            <div className={`tile device ${flat.fan ? "on" : ""}`}><motion.span className="spin" animate={{ rotate: flat.fan ? 360 : 0 }} transition={flat.fan ? { repeat: Infinity, ease: "linear", duration: 1.1 } : { duration: 0.4 }}><Fan size={24} /></motion.span>
              {flat.locked ? <Lock size={18} className="lock" /> : down ? <Unplug size={18} className="lock off" /> : <Switch label={t("fan")} disabled={family} on={!!flat.fan} onChange={(v) => ctl({ fan: v })} />}<b>{t("fan")}</b><span>{flat.locked ? t("locked") : down ? t("node_off") : flat.fan ? t("on") : t("off")}</span></div>
            <div className={`tile device ${flat.ac.on ? "on" : ""}`}><AirVent size={24} />
              {flat.locked ? <Lock size={18} className="lock" /> : down ? <Unplug size={18} className="lock off" /> : <Switch label={t("ac")} disabled={family} on={!!flat.ac.on} onChange={(v) => ctl({ ac: v })} />}<b>{t("ac")}</b>
              {flat.locked || down ? <span>{t(flat.locked ? "locked" : "node_off")}</span> : flat.ac.on ? <span className="step"><button disabled={family || flat.ac.set <= 22} aria-label="Cooler" onClick={() => ctl({ set: flat.ac.set - 1 })}><Minus size={16} /></button>{flat.ac.set}°<button disabled={family || flat.ac.set >= 28} aria-label="Warmer" onClick={() => ctl({ set: flat.ac.set + 1 })}><Plus size={16} /></button></span> : <span>{t("off")}</span>}</div>
          </div>
          {!family && <div className="card list"><div className="row"><span>{t("auto")}<small>{t(!flat.auto.on ? "auto_off" : flat.auto.paused ? "auto_paused" : flat.auto.why.includes("heat") ? "auto_heat" : flat.auto.why.includes("crowd") ? "auto_crowd" : "auto_hint")}</small></span>
            <Switch label={t("auto")} on={flat.auto.on} onChange={(v) => void press("auto", { on: v }, (f) => ({ ...f, auto: { ...f.auto, on: v, paused: false, why: v ? f.auto.why : [] } }))} /></div></div>}
          {!family && <div className="feelrow"><span>{t("feel")}</span><div className="seg feel">{([[-1, "too_cool"], [0, "right"], [1, "too_warm"]] as [number, Key][]).map(([v, k]) => <button key={k} aria-pressed={felt === v} onClick={() => feel(v)}>{felt === v ? <Check size={18} /> : t(k)}</button>)}</div></div>}
        </section>
        {!family && <section className="block"><Ask /><AnimatePresence mode="popLayout">{asked && <Answer key={asked.id} card={asked} readOnly={family} onClose={() => hide(asked.id)} />}</AnimatePresence></section>}
        <section className="block"><h2 className="label">{t("rooms")}</h2>
          <div className="tiles rooms">
            {ROOMS.map(([name, Icon]) => {
              const r = flat.rooms[name], bad = hazards.some((i) => i.room === name);
              const faults = Object.values(flat.devices[name].sensors).filter((s) => s !== "ok" && s !== "warming" && s !== "offline"), faulty = r.online && !bad && faults.length > 0;
              const main = name === "kitchen" ? `${t("gas")} ${bad ? `${Math.round(r.lpg ?? 0)} ppm` : low(t("normal"))}` : name === "bathroom" ? `CO ${bad ? `${Math.round(r.co ?? 0)} ppm` : low(t("normal"))}` : (r.co2 === undefined ? "" : `CO₂ ${Math.round(r.co2)}`);
              return (
                <button key={name} className={`tile ${bad ? "bad" : ""}`} onClick={() => setOpen(name)}>
                  <Icon size={22} /><i style={{ background: !r.online ? TONES.idle : bad ? TONES.bad : faulty ? TONES.warn : r.co2 !== undefined ? TONES[co2Tone(r.co2)] : TONES.good }} />
                  <b>{room(name)}</b><span>{!r.online ? t("offline") : faulty ? t("check") : [main, r.t !== undefined && `${r.t.toFixed(0)}°`].filter(Boolean).join(" · ")}</span>
                </button>
              );
            })}
          </div>
          <button className={`card sensors ${count.bad ? "attention" : ""}`} onClick={() => setDevices(true)}><Activity size={22} /><b>{t("sensors")}</b><span>{count.bad ? t("some_down", { n: count.bad }) : t("all_working", { n: count.all })}</span><ChevronRight size={18} /></button>
        </section>
        <section className="block"><h2 className="label">{t("recent")}</h2>
          <div className="card list">
            {flat.alerts.length === 0 && <p className="none">{t("nothing")}</p>}
            {flat.alerts.slice(0, 5).map((a) => <div key={a.id} className="event"><i className={a.level} /><span>{say("alert", a.key, a.params)}</span><time>{new Date(a.at * 1000).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}</time></div>)}
          </div>
        </section>
      </div>
      <Sheet open={!!shown} onClose={() => setDetail(null)} title={shown ? heading(shown) : ""}>{shown && <Answer card={shown} bare readOnly={family} onClose={() => hide(shown.id)} />}</Sheet>
      <RoomSheet name={open} flat={flat} onClose={() => setOpen(null)} />
      <DevicesSheet open={devices} onClose={() => setDevices(false)} flat={flat} />
    </main>
  );
}
