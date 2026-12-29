import { AnimatePresence, motion } from "motion/react";
import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useText } from "./i18n";
import { useStore } from "./store";

export const co2Tone = (v = 0) => (v >= 1400 ? "bad" : v >= 1000 ? "warn" : "good");
export const TONES = { good: "#22b07d", ok: "#8cc152", warn: "#f0a63a", bad: "#ea4a43", idle: "#9aa6b6" };
const mix = (a: string, b: string, k: number) => "#" + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - k) + parseInt(b.slice(i, i + 2), 16) * k).toString(16).padStart(2, "0")).join("");
/** Smooth colour scale through the given stops. */
export function scale(v: number, stops: [number, string][]) {
  if (v <= stops[0][0]) return stops[0][1];
  for (let i = 1; i < stops.length; i++) if (v <= stops[i][0]) return mix(stops[i - 1][1], stops[i][1], (v - stops[i - 1][0]) / (stops[i][0] - stops[i - 1][0]));
  return stops[stops.length - 1][1];
}
export const co2Color = (v = 420) => scale(v, [[450, "#7fd3b0"], [800, "#a8d8a0"], [1000, "#f4c95d"], [1500, "#ec6a5c"]]);
export const tempColor = (v = 26) => scale(v, [[20, "#6fa8f5"], [25, "#86d3b4"], [29, "#f4c95d"], [34, "#ec6a5c"]]);

export function Sheet({ open, onClose, title, children, anchor }: { open: boolean; onClose: () => void; title: string; children: ReactNode; anchor?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const before = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    addEventListener("keydown", k);
    return () => { removeEventListener("keydown", k); before?.focus(); };
  }, [open]);
  // Drawn on the page itself: inside the top bar it would be trapped under the tabs.
  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div className={`scrim ${anchor ? "anchor" : ""}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div ref={ref} tabIndex={-1} role="dialog" aria-modal aria-label={title} className="sheet" onClick={(e) => e.stopPropagation()}
            initial={{ y: anchor ? -10 : 60, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: anchor ? -10 : 60, opacity: 0 }} transition={{ type: "spring", stiffness: 380, damping: 36 }}>
            <header><h2>{title}</h2><button className="icon" onClick={onClose} aria-label="Close"><X size={20} /></button></header>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

export function Switch({ on, onChange, label, disabled }: { on: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button role="switch" aria-checked={on} aria-label={label} disabled={disabled} className={`switch ${on ? "on" : ""}`} onClick={() => onChange(!on)}>
      <motion.i layout transition={{ type: "spring", stiffness: 600, damping: 34 }} />
    </button>
  );
}

export function Toasts() {
  const all = useStore((s) => s.toasts), covered = useStore((s) => s.alarmOpen), page = useStore((s) => s.page), oops = useStore((s) => s.oops), { say, t } = useText();
  // Whatever already has a card on the 3D view, or the full-screen alarm, needs no pop-up as well.
  const toasts = covered ? [] : all.filter((a) => (page === "lab" ? a.level === "info" && !/^(cleared|sensor_fixed|node_up|auto_.*)$/.test(a.key) : a.level === "info") || (page === "building" && a.level !== "critical"));
  return (
    <div className="toasts" role="status" aria-live="polite">
      <AnimatePresence>
        {!!oops && <motion.div key={`oops${oops}`} layout className="toast warning" initial={{ y: -24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ opacity: 0 }}><i />{t("oops")}</motion.div>}
        {toasts.map((a) => (
          <motion.div key={a.id} layout className={`toast ${a.level}`} initial={{ y: -24, opacity: 0, scale: 0.96 }} animate={{ y: 0, opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.96 }}>
            <i />{say("alert", a.key, a.params)}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

/** Line chart with the live twin's forecast as a dashed tail. */
export function Chart({ points, forecast, unit, limit }: { points: [number, number][]; forecast: [number, number][]; unit: string; limit?: number }) {
  if (points.length < 2) return <div className="chart empty" />;
  const W = 640, H = 200, all = [...points, ...forecast], t0 = all[0][0], t1 = all[all.length - 1][0];
  const vs = all.map((p) => p[1]).concat(limit && Math.max(...all.map((p) => p[1])) > limit * 0.75 ? [limit] : []);
  const lo = Math.min(...vs), hi = Math.max(...vs), pad = Math.max((hi - lo) * 0.18, hi * 0.02, 0.5);
  const x = (t: number) => ((t - t0) / (t1 - t0 || 1)) * W, y = (v: number) => H - 8 - ((v - lo + pad) / (hi - lo + 2 * pad)) * (H - 16);
  const path = (p: [number, number][]) => p.map(([t, v], i) => `${i ? "L" : "M"}${x(t).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  const last = points[points.length - 1];
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Now ${last[1]} ${unit}`}>
      <defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="var(--accent)" stopOpacity=".22" /><stop offset="1" stopColor="var(--accent)" stopOpacity="0" /></linearGradient></defs>
      {limit && limit < hi + pad && limit > lo - pad && <><line x1="0" x2={W} y1={y(limit)} y2={y(limit)} className="limit" /><text x="4" y={y(limit) - 6}>{limit}</text></>}
      <path d={`${path(points)}L${x(last[0])} ${H}L0 ${H}Z`} fill="url(#fill)" />
      <path d={path(points)} className="line" />
      {forecast.length > 1 && <path d={path(forecast)} className="line ahead" />}
      <circle cx={x(last[0])} cy={y(last[1])} r="6" className="dot" />
    </svg>
  );
}
