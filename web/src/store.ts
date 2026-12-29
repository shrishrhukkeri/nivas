import { create } from "zustand";
import type { Alert, BuildingState, Card, Config, FlatState, Lang } from "./types";

export type Theme = "light" | "dark";
export type Page = "home" | "building" | "lab";

interface Store {
  config: Config | null; flat: FlatState | null; building: BuildingState | null; live: boolean; page: Page; lang: Lang; toasts: Alert[]; failed: boolean; waiting: boolean; alarmOpen: boolean; alarmHidden: number[]; theme: Theme; oops: number;
  set: (p: Partial<Store>) => void;
}
const saved = localStorage.getItem("nivas.lang") as Lang | null;
export const useStore = create<Store>((set) => ({
  config: null, flat: null, building: null, live: false, page: "home", lang: saved ?? "en", toasts: [], failed: false, waiting: false, alarmOpen: false, alarmHidden: [], theme: localStorage.getItem("nivas.theme") === "dark" ? "dark" : "light", oops: 0,
  set: (p) => set(p),
}));
const { getState, setState } = useStore;

export async function api<T = { ok: boolean }>(path: string, body?: unknown, method = body === undefined ? "GET" : "POST"): Promise<T> {
  const r = await fetch(`/api/${path}`, { method, headers: body === undefined ? {} : { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(path === "ask" ? 60000 : 8000) });
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Error ${r.status}`);
  return r.json();
}

/** What the hub last said, and presses it has not confirmed yet. The screen shows the first with the second on top. */
interface Press { change: (f: FlatState) => FlatState; rev: number | null }
let told: FlatState | null = null;
let presses: Press[] = [];
let line: Promise<unknown> = Promise.resolve();
const show = () => setState({ flat: told && presses.reduce((f, p) => p.change(f), told) });
const drop = (p: Press) => { presses = presses.filter((x) => x !== p); show(); };
const forget = () => { told = null; presses = []; };

let oopsTimer = 0;
export const oops = () => { setState({ oops: Date.now() }); clearTimeout(oopsTimer); oopsTimer = window.setTimeout(() => setState({ oops: 0 }), 4000); };

/** A button press: shown at once, then sent. If the hub refuses or can't be reached, it is undone and the person is told. */
export function press(path: string, body: unknown, change: Press["change"]): Promise<void> {
  const p: Press = { change, rev: null };
  presses.push(p);
  show();
  const sent = line.then(async () => {      // one at a time, so quick taps arrive in order
    try {
      p.rev = (await api<{ rev?: number }>(path, body)).rev ?? 0;
      if (told && (told.rev ?? 0) >= p.rev && p.rev > 0) drop(p);
    } catch {
      drop(p);
      oops();
    }
  });
  line = sent;
  return sent;
}

let socket: WebSocket | null = null;
let retry = 0;
let timer = 0;

function connect() {
  clearTimeout(timer);
  const old = socket;
  socket = null;
  old?.close();
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  socket = ws;
  ws.onopen = () => { retry = 0; presses = presses.filter((p) => p.rev === null); setState({ live: true }); };
  ws.onclose = () => {
    if (socket !== ws) return;
    setState({ live: false });
    timer = window.setTimeout(() => void reconnect(), Math.min(8000, 500 * 2 ** retry++));
  };
  ws.onmessage = (e) => {
    if (socket !== ws) return;
    const m = JSON.parse(e.data);
    if (m.type === "state") {
      if (m.state.who === "manager") setState({ building: m.state });
      else {
        told = m.state as FlatState;
        presses = presses.filter((p) => p.rev === null || p.rev > (told!.rev ?? Infinity));
        show();
      }
    } else if (m.type === "alert") {
      const a = m.alert as Alert;
      notify(a);
      const over = /^(cleared|sensor_fixed|node_up)$/.test(a.key);      // good news replaces the warning it answers
      setState({ toasts: [...getState().toasts.filter((t) => !(over && t.params.unit === a.params.unit)).slice(-2), a] });
      window.setTimeout(() => setState({ toasts: getState().toasts.filter((t) => t.id !== a.id) }), a.level === "critical" ? 9000 : 6000);
    } else if (m.type === "card") {
      if (told) told = { ...told, cards: [m.card as Card, ...told.cards.filter((c) => c.id !== m.card.id)].sort((x, y) => y.id - x.id).slice(0, 12) };
      show();
    }
  };
}

/** After a restart the hub may no longer know this sign-in. Then ask the person to sign in again, instead of trying for ever. */
async function reconnect() {
  if (retry > 2) {
    const config = await api<Config>("config").catch(() => null);
    if (config && !config.who) { forget(); setState({ config, flat: null, building: null }); return; }
  }
  connect();
}

let audio: AudioContext | null = null;
export const unlockAudio = () => { audio ??= new AudioContext(); void audio.resume(); };

/** Critical: four short high beeps. Everything else: one soft tone. */
function notify(a: Alert) {
  if (a.level === "critical" || a.level === "warning") navigator.vibrate?.(a.level === "critical" ? [300, 120, 300, 120, 300] : 150);
  if (!audio || audio.state !== "running") return;
  const beeps = a.level === "critical" ? 4 : 1;
  for (let i = 0; i < beeps; i++) {
    const at = audio.currentTime + i * 0.22, osc = audio.createOscillator(), gain = audio.createGain();
    osc.frequency.value = a.level === "critical" ? 1960 : 660;
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(a.level === "critical" ? 0.25 : 0.08, at + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + (a.level === "critical" ? 0.14 : 0.5));
    osc.connect(gain).connect(audio.destination);
    osc.start(at);
    osc.stop(at + 0.6);
  }
}

const WAKE_MS = 240_000;       // a hub on a free cloud plan sleeps when nobody visits, and needs a while to start

export async function boot() {
  for (const until = Date.now() + WAKE_MS; ;) {
    try {
      const config = await api<Config>("config");
      setState({ config, failed: false, waiting: false, page: config.who === "manager" ? "building" : "home" });
      if (config.who) { connect(); refreshPush(); }
      return;
    } catch {
      if (Date.now() > until) return setState({ failed: true, waiting: false });
      setState({ waiting: true });
      await new Promise((r) => setTimeout(r, 2000));
    }
  }
}

export async function signIn(body: { who?: string; code?: string }, stay = false) {
  const { who } = await api<{ who: string }>("session", body);
  if (who !== "manager") localStorage.setItem("nivas.who", who);
  forget();
  setState({ config: { ...getState().config!, who }, flat: null, building: null, ...(!stay && { page: who === "manager" ? "building" : "home" }) });
  connect();
  refreshPush();
}

/** In demo mode the tabs switch identity, so one laptop can show every view. */
export async function go(page: Page) {
  const before = getState().page;
  setState({ page });                       // the tab opens at once and fills in when the hub answers
  if (!getState().config?.demo) return;
  // One switch at a time, and each looks at the tab that is open by then, so quick taps always end up right.
  switching = switching.then(async () => {
    const { page: open, config } = getState(), manager = config?.who === "manager";
    const who = open === "building" && !manager ? "manager" : open === "home" && manager ? localStorage.getItem("nivas.who") ?? "unit:101" : null;
    if (!who) return;
    try { await signIn({ who }, true); } catch { setState({ page: before }); oops(); }
  });
  await switching;
}
let switching: Promise<unknown> = Promise.resolve();

export function setTheme(theme: Theme) {
  localStorage.setItem("nivas.theme", theme);
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0d0f13" : "#f3f5f8");
  setState({ theme });
}

export function setLang(lang: Lang) {
  localStorage.setItem("nivas.lang", lang);
  document.documentElement.lang = lang;
  setState({ lang });
  refreshPush();
}

/* ---- Alerts when the app is closed. This browser's own subscription is the truth for the switch. ---- */
const canPush = () => "serviceWorker" in navigator && "PushManager" in window && typeof Notification !== "undefined";
const subscription = async () => (canPush() ? (await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription()) ?? null : null);
export const pushOn = async () => canPush() && Notification.permission === "granted" && !!(await subscription());

/** True if alerts can now reach this browser. */
export async function enablePush(): Promise<boolean> {
  if (!canPush() || (await Notification.requestPermission()) !== "granted") return false;
  await register();
  return true;
}

export async function disablePush(): Promise<void> {
  const sub = await subscription();
  if (!sub) return;
  await sub.unsubscribe();                                     // from here on nothing can reach this browser
  await api("push", { endpoint: sub.endpoint }, "DELETE").catch(() => undefined);      // the hub also drops it by itself when a send fails
}

async function register() {
  const { config, lang } = getState(), reg = await navigator.serviceWorker.ready;
  const key = Uint8Array.from(atob(config!.push_key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  let sub = await reg.pushManager.getSubscription();
  const old = sub?.options.applicationServerKey;
  if (sub && old && new Uint8Array(old).join() !== key.join()) { await sub.unsubscribe(); sub = null; }      // made for another hub key, so it would never arrive
  sub ??= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  await api("push", { sub: sub.toJSON(), lang });
}

/** Tells the hub again who and which language this browser is for. A hub that restarted may have forgotten. */
const refreshPush = () => void pushOn().then((on) => (on ? register() : undefined)).catch(() => undefined);
