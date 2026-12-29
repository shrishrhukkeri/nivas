import { AnimatePresence, motion } from "motion/react";
import { Building2, Check, ChevronRight, ChevronsUpDown, HeartHandshake, House, LogOut, Moon, Settings2, ShieldCheck, Sun, WifiOff, X, type LucideIcon } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useText, type Key } from "./i18n";
import { api, disablePush, enablePush, pushOn, setLang, setTheme, signIn, useStore, press } from "./store";
import type { Lang } from "./types";
import { Sheet, Switch } from "./ui";

/* ---- Who is looking --------------------------------------------------------------------------------- */
type Role = "unit" | "family" | "manager";
const ROLES: [Role, LucideIcon, Key, Key][] = [["unit", House, "resident", "resident_hint"], ["family", HeartHandshake, "family", "family_hint"], ["manager", Building2, "manager", "manager_hint"]];
export const roleOf = (who: string): [Role, string] => { const [r, u = ""] = who.split(":"); return [r as Role, u]; };

/** Top left on every screen: says who you are, and one tap changes it. */
export function Profile() {
  const config = useStore((s) => s.config)!, { t } = useText(), [open, setOpen] = useState(false), [busy, setBusy] = useState("");
  const [role, unit] = roleOf(config.who!), last = unit || (localStorage.getItem("nivas.who") ?? "unit:101").split(":")[1];
  const [, Icon, name] = ROLES.find(([r]) => r === role)!;
  const floors = [...new Set(config.layout.units.map((u) => u[0]))].sort().reverse();
  const pick = async (who: string, close: boolean) => {
    if (who !== config.who) { setBusy(who); await signIn({ who }).catch(() => undefined); setBusy(""); }
    if (close) setOpen(false);
  };
  return (
    <>
      <button className="profile" onClick={() => setOpen(true)} aria-haspopup="dialog" aria-expanded={open} aria-label={`${t("switch_profile")}: ${unit ? `${t("flat", { n: unit })}, ` : ""}${t(name)}`}>
        <span className={`avatar ${role}`}><Icon size={20} /></span>
        <span className="who"><b>{unit ? t("flat", { n: unit }) : t("building")}</b><small>{t(name)}</small></span><ChevronsUpDown size={16} />
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={config.demo ? t("switch_profile") : t("profile")} anchor>
        {config.demo ? (
          <>
            <div className="roles" role="radiogroup" aria-label={t("switch_profile")}>
              {ROLES.map(([r, I, n, hint]) => (
                <button key={r} role="radio" aria-checked={r === role} onClick={() => void pick(r === "manager" ? r : `${r}:${last}`, r === "manager")}>
                  <span className={`avatar ${r}`}><I size={20} /></span><span><b>{t(n)}</b><small>{t(hint)}</small></span>{r === role && <Check size={20} className="tick" />}</button>
              ))}
            </div>
            {role !== "manager" && (
              <div className="plan"><h3>{t("choose_flat")}</h3>
                {floors.map((f) => <div key={f}><span>{t("floor", { n: f })}</span>{config.layout.units.filter((u) => u[0] === f).map((u) => <button key={u} aria-pressed={u === unit} className={busy === `${role}:${u}` ? "busy" : ""} onClick={() => void pick(`${role}:${u}`, true)}>{u}</button>)}</div>)}
              </div>
            )}
          </>
        ) : (
          <><p className="hint">{t(ROLES.find(([r]) => r === role)![3])}</p>
            <button className="wide" onClick={() => void api("session", {}, "DELETE").then(() => location.reload())}><LogOut size={18} />{t("sign_out")}</button></>
        )}
      </Sheet>
    </>
  );
}

export function ThemeSwitch() {
  const theme = useStore((s) => s.theme), { t } = useText(), dark = theme === "dark";
  return (
    <button role="switch" aria-checked={dark} aria-label={t("dark_mode")} title={t("dark_mode")} className="theme" onClick={() => setTheme(dark ? "light" : "dark")}>
      <Sun size={15} /><Moon size={15} />
      <motion.i initial={false} animate={{ x: dark ? 30 : 0 }} transition={{ type: "spring", stiffness: 520, damping: 34 }}>{dark ? <Moon size={16} /> : <Sun size={16} />}</motion.i>
    </button>
  );
}

export function Settings() {
  const { t, lang } = useText(), flat = useStore((s) => s.flat), resident = useStore((s) => s.config!.who!.startsWith("unit")), [open, setOpen] = useState(false);
  const [push, setPush] = useState<"" | "on" | "no">(""), turn = useRef(0);
  useEffect(() => { if (open) { const mine = turn.current; void pushOn().then((on) => mine === turn.current && setPush(on ? "on" : "")).catch(() => undefined); } }, [open]);
  const alerts = async (on: boolean) => {
    const mine = ++turn.current;
    setPush(on ? "on" : "");                                   // shown at once, then checked
    const ok = await (on ? enablePush() : disablePush().then(() => true)).catch(() => false);
    if (mine === turn.current && !ok) setPush(on ? "no" : "on");
  };
  return (
    <>
      <button className="icon" onClick={() => setOpen(true)} aria-label={t("settings")}><Settings2 size={21} /></button>
      <Sheet open={open} onClose={() => setOpen(false)} title={t("settings")}>
        <div className="row"><span>{t("language")}</span><div className="seg small">{([["en", "English"], ["hi", "हिन्दी"], ["kn", "ಕನ್ನಡ"]] as [Lang, string][]).map(([k, n]) => <button key={k} aria-pressed={lang === k} onClick={() => setLang(k)}>{n}</button>)}</div></div>
        <div className="row"><span>{t("alerts")}<small>{push === "no" ? t("alerts_no") : t("alerts_hint")}</small></span><Switch label={t("alerts")} on={push === "on"} onChange={(v) => void alerts(v)} /></div>
        {resident && flat && <div className="row"><span>{t("private")}<small>{t("private_hint")}</small></span><Switch label={t("private")} on={flat.private} onChange={(v) => void press("privacy", { private: v }, (f) => ({ ...f, private: v }))} /></div>}
      </Sheet>
    </>
  );
}

export function Live() {
  const live = useStore((s) => s.live), { t } = useText();
  return <span className={`link ${live ? "" : "down"}`}>{live ? <ShieldCheck size={16} /> : <WifiOff size={16} />}{live ? t("live") : t("reconnect")}</span>;
}

/* ---- The 3D view with cards floating over it --------------------------------------------------------- */
/** Measures what the floating cards cover, so the model is framed in the space that is left. */
export function useStage() {
  const stage = useRef<HTMLElement>(null), top = useRef<HTMLDivElement>(null), bottom = useRef<HTMLDivElement>(null), [pad, setPad] = useState({ top: 80, bottom: 110 });
  const watched = useRef<{ nodes: (HTMLElement | null)[]; stop: () => void }>({ nodes: [], stop: () => undefined });
  // Runs after every render because the cards can mount later than the stage. It only does work when they change.
  useLayoutEffect(() => {
    const nodes = [stage.current, top.current, bottom.current];
    if (nodes.every((n, i) => n === watched.current.nodes[i])) return;
    watched.current.stop();
    const measure = () => {
      const [s, a, b] = nodes;
      if (!s) return;
      const next = { top: Math.round((a ? a.offsetTop + a.offsetHeight : 0) + 12), bottom: Math.round((b ? s.clientHeight - b.offsetTop : 0) + 14) };
      setPad((p) => (Math.abs(p.top - next.top) + Math.abs(p.bottom - next.bottom) > 3 ? next : p));
    };
    const ro = new ResizeObserver(measure);
    nodes.forEach((n) => n && ro.observe(n));
    watched.current = { nodes, stop: () => ro.disconnect() };
    measure();
  });
  useEffect(() => () => { watched.current.stop(); watched.current.nodes = []; }, []);
  return { stage, top, bottom, pad };
}

export interface NoticeItem { id: string; tone: "bad" | "warn" | "info"; icon: ReactNode; title: string; text?: string; value?: ReactNode; more?: ReactNode; open?: () => void; close?: () => void; solid?: boolean; short?: string; brief?: string }
/** Alerts sit on top of the 3D view as slim cards, most urgent first. */
const NARROW = "(max-width: 760px)", SMALL = "(max-width: 760px), (max-height: 560px)";
/** `slim`: on a small screen each alert is one short chip. The full list opens in a sheet, so it never covers the 3D view. */
export function Notices({ items, slim }: { items: NoticeItem[]; slim?: boolean }) {
  const { t } = useText(), [all, setAll] = useState(false), [narrow, setNarrow] = useState(() => matchMedia(slim ? SMALL : NARROW).matches);
  useEffect(() => { const m = matchMedia(slim ? SMALL : NARROW), f = () => setNarrow(m.matches); m.addEventListener("change", f); return () => m.removeEventListener("change", f); }, [slim]);
  useEffect(() => { if (!items.length) setAll(false); }, [items.length]);      // nothing left to show
  // A phone shows the most serious card and keeps the rest one tap away, so the model stays visible.
  // Every danger is always shown: only advice and sensor cards are ever folded away.
  const dangers = items.filter((n) => n.solid).length, chips = slim && narrow;
  const shown = items.slice(0, chips ? Math.min(4, Math.max(2, dangers)) : Math.max(narrow ? 1 : 2, dangers)), rest = items.slice(shown.length);
  return (
    <>
      {chips ? items.length > 0 && (
        <div className="alerts" role="status" aria-live="polite">
          {shown.map((n) => <button key={n.id} className={`alert ${n.tone} ${n.solid ? "solid" : ""}`} onClick={n.open ?? (() => setAll(true))}>{n.icon}<b>{n.short ?? n.title}</b>{n.brief && <span>{n.brief}</span>}</button>)}
          {rest.length > 0 && <button className={`alert ${rest.some((n) => n.solid) ? "solid" : ""}`} aria-label={t("more", { n: rest.length })} onClick={() => setAll(true)}><b>+{rest.length}</b></button>}
        </div>
      ) : (
        <div className="notices" role="status" aria-live="polite">
          <AnimatePresence mode="popLayout" initial={false}>
            {shown.map((n) => (
              <motion.div key={n.id} layout="position" className={`notice ${n.tone} ${n.solid ? "solid" : ""}`} initial={{ opacity: 0, y: -14, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, scale: 0.96 }} transition={{ type: "spring", stiffness: 420, damping: 34 }}>
                <button className="body" onClick={n.open} disabled={!n.open}>
                  <span className="mark">{n.icon}</span><span className="words"><b>{n.title}</b>{n.text && <small>{n.text}</small>}{n.more}</span>{n.value ?? (n.open && <ChevronRight size={18} />)}
                </button>
                {n.close && <button className="icon" onClick={n.close} aria-label={t("dismiss")}><X size={17} /></button>}
              </motion.div>
            ))}
          </AnimatePresence>
          {rest.length > 0 && <button className="more" onClick={() => setAll(true)}>{t("more", { n: rest.length })}</button>}
        </div>
      )}
      <Sheet open={all && items.length > 0} onClose={() => setAll(false)} title={t("all_alerts")}>
        <ul className="alert-list">
          {items.map((n) => (
            <li key={n.id} className={`${n.tone} ${n.solid ? "solid" : ""}`}>
              <button onClick={() => { setAll(false); n.open?.(); }} disabled={!n.open}><span className="mark">{n.icon}</span><span className="words"><b>{n.title}</b>{n.text && <small>{n.text}</small>}{n.more}</span>{n.value ?? (n.open && <ChevronRight size={18} />)}</button>
              {n.close && <button className="icon" onClick={n.close} aria-label={t("dismiss")}><X size={17} /></button>}
            </li>
          ))}
        </ul>
      </Sheet>
    </>
  );
}
