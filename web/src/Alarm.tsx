import { AnimatePresence, motion } from "motion/react";
import { Check, Flame, Phone, Volume2, Wind, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useText } from "./i18n";
import { api, useStore } from "./store";
import type { Incident } from "./types";

const ICON = { co: Wind, lpg: Flame, noise: Volume2 };
/** Gas and carbon monoxide together: nothing electrical may be touched, not even the geyser. */
const BOTH = ["no_switches", "leave_home", "open_windows"];
const FALLBACK = { co: ["leave_room", "open_windows", "appliance_off"], lpg: ["no_switches", "close_valve", "leave_home"], noise: ["confirm_ok"] };

function Ring({ left, total }: { left: number; total: number }) {
  const r = 88, c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 200 200" className="ring" aria-hidden>
      <circle cx="100" cy="100" r={r} />
      <motion.circle cx="100" cy="100" r={r} className="fg" strokeDasharray={c} animate={{ strokeDashoffset: c * (1 - Math.min(1, left / total)) }} transition={{ duration: 1, ease: "linear" }} />
    </svg>
  );
}

/** The first tested step always leads, then what the AI picked, then the rest of the tested steps. */
const steps = (h: Incident["hazard"], picked: string[] = []) => [...new Set([FALLBACK[h][0], ...picked, ...FALLBACK[h]])].slice(0, 3);

/** Takes over the screen when the flat is in danger. One question, one big answer. */
export default function Alarm() {
  const flat = useStore((s) => s.flat), { t, say, room } = useText(), hidden = useStore((s) => s.alarmHidden), [ok, setOk] = useState<"" | "sending" | "failed">("");
  const family = flat?.who.startsWith("family");
  // The hub sorts by danger. Closing the screen hides only what it showed, so a new danger always opens it again.
  const all = flat?.incidents.filter((i) => (i.level === "critical" || i.hazard === "noise") && (!family || i.stage === "escalated")) ?? [];
  const show = all.some((i) => !hidden.includes(i.id)), inc: Incident | undefined = all[0], also = all.slice(1).filter((i) => i.hazard !== "noise");
  useEffect(() => {
    useStore.setState({ alarmOpen: !!show });
    return () => useStore.setState({ alarmOpen: false });
  }, [show]);
  // Shows the press at once, but only says "confirmed" when the hub has it: help must never be called off by a guess.
  const imOk = async () => {
    setOk("sending");
    for (let i = 0; i < 3; i++) if (await api("ok", {}).then(() => true, () => false)) { setTimeout(() => setOk(""), 1500); return; }
    setOk("failed");
  };
  const card = flat?.cards.find((c) => c.incident === inc?.id);
  if (!flat) return null;
  const Icon = inc ? ICON[inc.hazard] : Wind;
  return (
    <AnimatePresence>
      {show && inc && (
        <motion.section key={inc.id} role="alertdialog" aria-modal aria-label={say("alert", family ? `help_${inc.hazard}` : `${inc.hazard}_${inc.level}`, { room: inc.room, unit: inc.unit })}
          className={`alarm ${inc.hazard === "noise" ? "ask" : ""}`} initial={{ opacity: 0, scale: 1.03 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.22 }}>
          <button className="icon close" onClick={() => useStore.setState({ alarmHidden: all.map((i) => i.id) })} aria-label={t("hide")}><X size={22} /></button>
          <div className="alarm-main">
            <div className="where"><Icon size={20} />{room(inc.room)}{inc.hazard !== "noise" && <b>{inc.value.toLocaleString()} ppm</b>}</div>
            <h1>{say("alert", family ? `help_${inc.hazard}` : `${inc.hazard}_${inc.level}`, { room: inc.room, unit: inc.unit })}</h1>
            {also.map((i) => { const Also = ICON[i.hazard]; return <div key={i.id} className="also"><Also size={18} /><span>{t("also")} {say("alert", `${i.hazard}_critical`, { room: i.room, unit: i.unit })}</span><b>{i.value.toLocaleString()} ppm</b></div>; })}
            <ol>{(family ? [t("phone_them"), t("no_answer"), ...(inc.hazard === "noise" ? [] : [t("dont_enter")])] : (also.length ? BOTH : steps(inc.hazard, card?.reply.actions)).map((a) => say("action", a, card?.params[a]))).map((text, i) => <li key={text}><i>{i + 1}</i>{text}</li>)}</ol>
          </div>
          <div className="alarm-side">
            {inc.left !== null && !family ? (
              <div className="count"><Ring left={inc.left} total={60} /><div><span>{inc.stage === "paused" ? t("asked") : t("calling")}</span><strong>{inc.left}</strong><span>{t("seconds")}</span></div></div>
            ) : (
              <div className="told"><Check size={34} />{(!family || inc.hazard !== "noise") && <p>{inc.answered ? t(family ? "they_ok" : "ok_sent") : family ? t("security_told") : inc.hazard === "noise" ? t("family_told") : t("help_told")}</p>}</div>
            )}
            {!family && inc.stage !== "paused" && !inc.answered && <button className="ok" autoFocus disabled={ok === "sending"} onClick={() => void imOk()}>{ok === "sending" ? t("sending") : t("im_ok")}</button>}
            {ok === "failed" && <p className="fine" role="alert">{t("not_sent")}</p>}
            {inc.stage === "paused" && <p className="fine"><Check size={18} />{t("ok_note")}</p>}
            <div className="calls"><a href="tel:112"><Phone size={18} />{t("call")}</a>{inc.hazard === "lpg" && <a href="tel:1906"><Phone size={18} />{t("call_gas")}</a>}</div>
          </div>
        </motion.section>
      )}
    </AnimatePresence>
  );
}
