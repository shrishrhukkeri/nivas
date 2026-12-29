import { MotionConfig, motion } from "motion/react";
import { Building2, FlaskConical, House, ShieldCheck, WifiOff } from "lucide-react";
import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import Alarm from "./Alarm";
import Home from "./Home";
import { useText, type Key } from "./i18n";
import { Live, Profile, Settings, ThemeSwitch } from "./Shell";
import { go, signIn, useStore, type Page } from "./store";
import { Toasts } from "./ui";

const Building = lazy(() => import("./Building"));
const Lab = lazy(() => import("./Lab"));
const NAV: [Page, typeof House][] = [["home", House], ["building", Building2], ["lab", FlaskConical]];

/** If one page breaks, the menu, the alarm and the alerts keep working. */
class Guard extends Component<{ children: ReactNode }, { bad: boolean }> {
  state = { bad: false };
  static getDerivedStateFromError() { return { bad: true }; }
  render() {
    return this.state.bad ? <main className="signin"><h1>This page didn't load</h1><button className="primary" onClick={() => location.reload()}>Try again</button></main> : this.props.children;
  }
}

function SignIn() {
  const demo = useStore((s) => s.config!.demo), [code, setCode] = useState(""), [error, setError] = useState("");
  const enter = (b: { who?: string; code?: string }) => signIn(b).catch((e) => setError(e.message));
  return (
    <main className="signin">
      <img src="/icon.svg" alt="" width={72} height={72} />
      <h1>NIVAS</h1>
      <p>Safer air, private by design</p>
      {demo ? (
        <div className="choices">
          <button className="primary" onClick={() => enter({ who: "unit:101" })}><House size={20} />Open flat 101</button>
          <button onClick={() => enter({ who: "manager" })}><Building2 size={20} />Building manager</button>
        </div>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void enter({ code }); }}>
          <label htmlFor="code">Access code</label>
          <input id="code" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" autoFocus />
          <button className="primary">Continue</button>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <p className="promise"><ShieldCheck size={16} />No cameras. No recordings.</p>
    </main>
  );
}

export default function App() {
  const { config, page, live, failed, waiting } = useStore(), { t } = useText(), [scrolled, setScrolled] = useState(false);
  useEffect(() => { const f = () => setScrolled(scrollY > 12); addEventListener("scroll", f, { passive: true }); return () => removeEventListener("scroll", f); }, []);
  useEffect(() => { scrollTo(0, 0); }, [page]);
  // Fetch the other tabs quietly, so the first tap on them is instant too
  useEffect(() => { const id = setTimeout(() => { void import("./Building"); void import("./Lab"); }, 1500); return () => clearTimeout(id); }, []);
  if (failed) return <main className="signin"><WifiOff size={40} /><h1>Can't reach the hub</h1><button className="primary" onClick={() => location.reload()}>Try again</button></main>;
  if (!config) return waiting ? <main className="signin" role="status"><img src="/icon.svg" alt="" width={72} height={72} className="waking" /><h1>Starting NIVAS</h1><p>This can take a minute or two.</p></main> : null;
  if (!config.who) return <SignIn />;
  const manager = config.who === "manager";
  const tabs = NAV.filter(([p]) => config.demo || p === (manager ? "building" : "home"));
  return (
    <MotionConfig reducedMotion="user">
      <div className="app">
        <header className={`bar ${scrolled ? "scrolled" : ""}`}><Profile /><Live /><div className="tools"><Settings /><ThemeSwitch /></div></header>
        {tabs.length > 1 && <nav aria-label="Main">
          {tabs.map(([p, Icon]) => (
            <button key={p} aria-current={page === p ? "page" : undefined} onClick={() => void go(p)}>
              {page === p && <motion.span layoutId="nav" className="navpill" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
              <Icon size={21} strokeWidth={page === p ? 2.3 : 1.9} /><span>{t(p as Key)}</span>
            </button>
          ))}
        </nav>}
        <Guard key={page}><Suspense fallback={<main />}>
          <motion.div className="page" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.22 }}>
            {page === "home" ? <Home /> : page === "building" ? <Building /> : <Lab />}
          </motion.div>
        </Suspense></Guard>
        {!live && <div className="reconnect" role="status"><WifiOff size={16} />{t("reconnect")}</div>}
        {page !== "lab" && <Alarm />}
        <Toasts />
      </div>
    </MotionConfig>
  );
}
