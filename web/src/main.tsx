import "@fontsource-variable/inter";
import { createRoot } from "react-dom/client";
import App from "./App";
import { boot, unlockAudio, useStore } from "./store";
import "./styles.css";

document.documentElement.lang = useStore.getState().lang;
if ("serviceWorker" in navigator) void navigator.serviceWorker.register("/sw.js").catch(() => undefined);
// The hub was updated while this page was open: load the new version, at most once a minute.
addEventListener("vite:preloadError", (e) => {
  if (Date.now() - Number(sessionStorage.getItem("nivas.reload") ?? 0) < 60_000) return;
  e.preventDefault();
  sessionStorage.setItem("nivas.reload", String(Date.now()));
  location.reload();
});
addEventListener("pointerdown", unlockAudio, { once: true });
void boot();
createRoot(document.getElementById("root")!).render(<App />);

// The focus ring is for people moving with the Tab key, not after a tap
addEventListener("keydown", (e) => { if (e.key === "Tab") document.documentElement.dataset.keys = "1"; });
addEventListener("pointerdown", () => { delete document.documentElement.dataset.keys; });
