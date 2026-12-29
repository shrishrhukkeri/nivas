import { useStore } from "./store";
import type { Lang } from "./types";

const L: Record<Lang, number> = { en: 0, hi: 1, kn: 2 };
const UI = {
  home: ["Home", "घर", "ಮನೆ"], building: ["Building", "इमारत", "ಕಟ್ಟಡ"], lab: ["Lab", "लैब", "ಲ್ಯಾಬ್"],
  flat: ["Flat {n}", "फ्लैट {n}", "ಫ್ಲ್ಯಾಟ್ {n}"],
  air_good: ["The air is fresh", "हवा ताज़ी है", "ಗಾಳಿ ತಾಜಾ ಇದೆ"], air_fair: ["The air is getting stale", "हवा बासी हो रही है", "ಗಾಳಿ ಹಳಸುತ್ತಿದೆ"], air_poor: ["The air needs refreshing", "ताज़ी हवा चाहिए", "ತಾಜಾ ಗಾಳಿ ಬೇಕು"],
  danger: ["Danger in the {room}", "{room} में खतरा", "{room}ಯಲ್ಲಿ ಅಪಾಯ"],
  soon: ["CO₂ about {n} in 15 min", "15 मिनट में CO₂ लगभग {n}", "15 ನಿಮಿಷದಲ್ಲಿ CO₂ ಸುಮಾರು {n}"],
  comfortable: ["Comfortable", "आरामदायक", "ಆರಾಮದಾಯಕ"], warm: ["Warm", "गर्म", "ಬೆಚ್ಚಗೆ"], hot: ["Hot", "बहुत गर्म", "ಸೆಕೆ"], cool: ["Cool", "ठंडा", "ತಂಪು"], cold: ["Cold", "बहुत ठंडा", "ಚಳಿ"],
  rooms: ["Rooms", "कमरे", "ಕೋಣೆಗಳು"], devices: ["Devices", "उपकरण", "ಸಾಧನಗಳು"], fan: ["Fan", "पंखा", "ಫ್ಯಾನ್"], ac: ["AC", "AC", "AC"], on: ["On", "चालू", "ಆನ್"], off: ["Off", "बंद", "ಆಫ್"],
  locked: ["Locked during gas alarm", "गैस अलार्म में बंद", "ಅನಿಲ ಅಲಾರಂನಲ್ಲಿ ಲಾಕ್"], window: ["Window", "खिड़की", "ಕಿಟಕಿ"], open: ["Probably open", "शायद खुली", "ಬಹುಶಃ ತೆರೆದಿದೆ"], closed: ["Probably closed", "शायद बंद", "ಬಹುಶಃ ಮುಚ್ಚಿದೆ"],
  feel: ["How does it feel?", "कैसा लग रहा है?", "ಹೇಗೆ ಅನಿಸುತ್ತಿದೆ?"], too_cool: ["Too cool", "ठंडा", "ತಂಪು"], right: ["Just right", "ठीक", "ಸರಿ"], too_warm: ["Too warm", "गर्म", "ಸೆಕೆ"], thanks: ["Thanks, noted", "धन्यवाद", "ಧನ್ಯವಾದ"],
  ask: ["Ask about your air", "हवा के बारे में पूछें", "ಗಾಳಿಯ ಬಗ್ಗೆ ಕೇಳಿ"], q1: ["Why is it stuffy?", "घुटन क्यों है?", "ಏಕೆ ಉಸಿರುಕಟ್ಟುತ್ತಿದೆ?"], q2: ["Can I save power?", "बिजली कैसे बचाऊँ?", "ವಿದ್ಯುತ್ ಉಳಿಸಬಹುದೇ?"], q3: ["Is it OK for a baby?", "बच्चे के लिए ठीक है?", "ಮಗುವಿಗೆ ಸರಿಯೇ?"],
  do_it: ["Do it", "करें", "ಮಾಡಿ"], opened: ["I did it", "कर दिया", "ಮಾಡಿದೆ"], done: ["Done", "हो गया", "ಮುಗಿಯಿತು"], checking: ["Checking", "जाँच रहे हैं", "ಪರಿಶೀಲಿಸುತ್ತಿದೆ"],
  by_sensors: ["From your sensors", "आपके सेंसर से", "ನಿಮ್ಮ ಸೆನ್ಸರ್‌ಗಳಿಂದ"], by_rules: ["Instant safety guide", "तुरंत सुरक्षा सलाह", "ತಕ್ಷಣದ ಸುರಕ್ಷತಾ ಸಲಹೆ"], by_local: ["Answered at home", "घर में ही जवाब", "ಮನೆಯಲ್ಲೇ ಉತ್ತರ"], by_groq: ["Answered by supervisor AI", "सुपरवाइज़र AI का जवाब", "ಮೇಲ್ವಿಚಾರಕ AI ಉತ್ತರ"], reviewed: ["double-checked", "दोबारा जाँचा", "ಮರುಪರಿಶೀಲಿಸಲಾಗಿದೆ"],
  all_alerts: ["Alerts", "अलर्ट", "ಎಚ್ಚರಿಕೆಗಳು"],
  auto: ["Automatic comfort", "स्वचालित आराम", "ಸ್ವಯಂಚಾಲಿತ ಆರಾಮ"], auto_hint: ["Acts when it gets hot or crowded", "गर्मी या भीड़ होने पर चलता है", "ಸೆಕೆ ಅಥವಾ ಜನ ಹೆಚ್ಚಾದಾಗ ಕೆಲಸ ಮಾಡುತ್ತದೆ"],
  auto_off: ["Off. You control the fan and AC", "बंद। पंखा और AC आप चलाते हैं", "ಆಫ್. ಫ್ಯಾನ್ ಮತ್ತು AC ನಿಮ್ಮ ನಿಯಂತ್ರಣದಲ್ಲಿ"], auto_paused: ["Keeping your settings for 30 minutes", "30 मिनट तक आपकी सेटिंग रहेगी", "30 ನಿಮಿಷ ನಿಮ್ಮ ಸೆಟ್ಟಿಂಗ್ ಇರುತ್ತದೆ"],
  auto_heat: ["Cooling, because it got hot", "गर्मी बढ़ी, इसलिए ठंडा कर रहे हैं", "ಸೆಕೆ ಹೆಚ್ಚಿದ್ದರಿಂದ ತಂಪಾಗಿಸುತ್ತಿದೆ"], auto_crowd: ["Cooling more for extra people", "लोग ज़्यादा हैं, इसलिए ज़्यादा ठंडा", "ಜನ ಹೆಚ್ಚಿರುವುದರಿಂದ ಹೆಚ್ಚು ತಂಪು"],
  real_node: ["Real node", "असली नोड", "ನಿಜವಾದ ನೋಡ್"], simulated: ["Simulated", "सिम्युलेटेड", "ಸಿಮ್ಯುಲೇಟೆಡ್"],
  also: ["Also:", "साथ में:", "ಜೊತೆಗೆ:"], node_off: ["Node offline", "नोड बंद है", "ನೋಡ್ ಆಫ್‌ಲೈನ್"],
  sending: ["Sending…", "भेज रहे हैं…", "ಕಳುಹಿಸುತ್ತಿದೆ…"], not_sent: ["That didn't reach the hub. Press again.", "यह हब तक नहीं पहुँचा। फिर दबाएँ।", "ಇದು ಹಬ್ ತಲುಪಲಿಲ್ಲ. ಮತ್ತೆ ಒತ್ತಿ."], oops: ["That didn't work, so nothing changed. Try again.", "यह नहीं हुआ, कुछ नहीं बदला। फिर कोशिश करें।", "ಅದು ಆಗಲಿಲ್ಲ, ಏನೂ ಬದಲಾಗಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."],
  im_ok: ["I'm OK", "मैं ठीक हूँ", "ನಾನು ಚೆನ್ನಾಗಿದ್ದೇನೆ"], calling: ["Getting help in", "मदद बुलाएँगे", "ಸಹಾಯಕ್ಕೆ"], asked: ["Asking again in", "फिर पूछेंगे", "ಮತ್ತೆ ಕೇಳುತ್ತೇವೆ"], seconds: ["sec", "सेकंड", "ಸೆಕೆಂಡ್"],
  help_told: ["Your family and building security have been told", "परिवार और सुरक्षा को बता दिया गया है", "ಕುಟುಂಬ ಮತ್ತು ಭದ್ರತೆಗೆ ತಿಳಿಸಲಾಗಿದೆ"], family_told: ["Your family has been told", "परिवार को बता दिया गया है", "ಕುಟುಂಬಕ್ಕೆ ತಿಳಿಸಲಾಗಿದೆ"],
  they_ok: ["They pressed I'm OK. Phone to check.", "उन्होंने 'मैं ठीक हूँ' दबाया। फ़ोन करके पूछें।", "ಅವರು 'ನಾನು ಚೆನ್ನಾಗಿದ್ದೇನೆ' ಒತ್ತಿದ್ದಾರೆ. ಫೋನ್ ಮಾಡಿ ಕೇಳಿ."], ok_sent: ["Everyone knows you answered", "सबको बता दिया कि आपने जवाब दिया", "ನೀವು ಉತ್ತರಿಸಿದ್ದನ್ನು ಎಲ್ಲರಿಗೂ ತಿಳಿಸಲಾಗಿದೆ"],
  phone_them: ["Phone them now", "अभी उन्हें फ़ोन करें", "ಈಗಲೇ ಅವರಿಗೆ ಫೋನ್ ಮಾಡಿ"], no_answer: ["No answer? Call 112", "जवाब नहीं? 112 पर कॉल करें", "ಉತ್ತರವಿಲ್ಲವೇ? 112 ಗೆ ಕರೆ ಮಾಡಿ"], dont_enter: ["Don't go in alone", "अकेले अंदर न जाएँ", "ಒಬ್ಬರೇ ಒಳಗೆ ಹೋಗಬೇಡಿ"], security_told: ["Building security has been told too", "इमारत की सुरक्षा को भी बता दिया गया है", "ಕಟ್ಟಡದ ಭದ್ರತೆಗೂ ತಿಳಿಸಲಾಗಿದೆ"],
  ok_note: ["This pauses the call for help. The alarm stays on until the air is safe.", "इससे मदद की कॉल रुकेगी। हवा सुरक्षित होने तक अलार्म चलेगा।", "ಇದು ಸಹಾಯದ ಕರೆಯನ್ನು ನಿಲ್ಲಿಸುತ್ತದೆ. ಗಾಳಿ ಸುರಕ್ಷಿತವಾಗುವವರೆಗೆ ಅಲಾರಂ ಇರುತ್ತದೆ."],
  call: ["Call 112", "112 पर कॉल", "112 ಗೆ ಕರೆ"], call_gas: ["Call 1906", "1906 पर कॉल", "1906 ಗೆ ಕರೆ"], hide: ["Back to app", "ऐप पर लौटें", "ಆ್ಯಪ್‌ಗೆ ಹಿಂತಿರುಗಿ"],
  settings: ["Settings", "सेटिंग्स", "ಸೆಟ್ಟಿಂಗ್‌ಗಳು"], language: ["Language", "भाषा", "ಭಾಷೆ"], alerts: ["Alerts on this phone", "इस फ़ोन पर अलर्ट", "ಈ ಫೋನ್‌ನಲ್ಲಿ ಎಚ್ಚರಿಕೆ"], alerts_hint: ["Even when the app is closed", "ऐप बंद होने पर भी", "ಆ್ಯಪ್ ಮುಚ್ಚಿದ್ದರೂ"], alerts_no: ["Not available in this browser", "इस ब्राउज़र में उपलब्ध नहीं", "ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಲಭ್ಯವಿಲ್ಲ"],
  private: ["Keep questions at home", "सवाल घर में ही रखें", "ಪ್ರಶ್ನೆಗಳು ಮನೆಯಲ್ಲೇ ಇರಲಿ"], private_hint: ["Only critical alarms use the internet AI", "सिर्फ़ गंभीर अलार्म इंटरनेट AI लेते हैं", "ಗಂಭೀರ ಅಲಾರಂ ಮಾತ್ರ ಇಂಟರ್ನೆಟ್ AI ಬಳಸುತ್ತದೆ"],
  sign_out: ["Sign out", "साइन आउट", "ಸೈನ್ ಔಟ್"], offline: ["Offline", "ऑफ़लाइन", "ಆಫ್‌ಲೈನ್"], reconnect: ["Reconnecting", "फिर जुड़ रहे हैं", "ಮರುಸಂಪರ್ಕ"], last_hour: ["Last hour", "पिछला घंटा", "ಕಳೆದ ಗಂಟೆ"], next15: ["Next 15 min", "अगले 15 मिनट", "ಮುಂದಿನ 15 ನಿಮಿಷ"],
  temp: ["Temperature", "तापमान", "ತಾಪಮಾನ"], humidity: ["Humidity", "नमी", "ತೇವಾಂಶ"], gas: ["LPG", "LPG", "LPG"], co: ["CO", "CO", "CO"], recent: ["Recent", "हाल में", "ಇತ್ತೀಚಿನ"], nothing: ["Nothing to report", "सब ठीक है", "ಎಲ್ಲವೂ ಸರಿ"],
  blind: ["Gas protection is reduced in the {room}", "{room} में गैस सुरक्षा कम है", "{room}ಯಲ್ಲಿ ಅನಿಲ ರಕ್ಷಣೆ ಕಡಿಮೆಯಾಗಿದೆ"],
  air_unknown: ["The air can't be read right now", "अभी हवा की रीडिंग नहीं मिल रही", "ಈಗ ಗಾಳಿಯ ಮಾಹಿತಿ ಸಿಗುತ್ತಿಲ್ಲ"],
  sensors: ["Sensors", "सेंसर", "ಸೆನ್ಸರ್‌ಗಳು"], all_working: ["All {n} working", "सभी {n} ठीक हैं", "ಎಲ್ಲಾ {n} ಕೆಲಸ ಮಾಡುತ್ತಿವೆ"], some_down: ["{n} to check", "{n} की जाँच करें", "{n} ಪರಿಶೀಲಿಸಿ"], check: ["Check sensor", "सेंसर जाँचें", "ಸೆನ್ಸರ್ ಪರಿಶೀಲಿಸಿ"],
  st_ok: ["Working", "ठीक", "ಸರಿ"], st_warming: ["Warming up", "गर्म हो रहा है", "ಬೆಚ್ಚಗಾಗುತ್ತಿದೆ"], st_offline: ["Offline", "ऑफ़लाइन", "ಆಫ್‌ಲೈನ್"], st_missing: ["No signal", "सिग्नल नहीं", "ಸಿಗ್ನಲ್ ಇಲ್ಲ"], st_erratic: ["Bad readings", "गलत रीडिंग", "ತಪ್ಪು ಮಾಹಿತಿ"], st_frozen: ["Stuck", "अटका हुआ", "ಸ್ಥಗಿತ"], st_wrong: ["Looks wrong", "गलत लगता है", "ತಪ್ಪಾಗಿದೆ"], st_suspect: ["Needs a check", "जाँच ज़रूरी", "ಪರಿಶೀಲಿಸಿ"],
  switch_profile: ["Switch profile", "प्रोफ़ाइल बदलें", "ಪ್ರೊಫೈಲ್ ಬದಲಿಸಿ"], profile: ["Profile", "प्रोफ़ाइल", "ಪ್ರೊಫೈಲ್"], resident: ["Resident", "निवासी", "ನಿವಾಸಿ"], family: ["Family", "परिवार", "ಕುಟುಂಬ"], manager: ["Building manager", "इमारत प्रबंधक", "ಕಟ್ಟಡ ವ್ಯವಸ್ಥಾಪಕ"],
  resident_hint: ["Lives in the flat and controls it", "फ्लैट में रहते हैं और उसे चलाते हैं", "ಫ್ಲ್ಯಾಟ್‌ನಲ್ಲಿ ವಾಸಿಸಿ ನಿಯಂತ್ರಿಸುತ್ತಾರೆ"], family_hint: ["Gets told when nobody answers", "जवाब न मिलने पर सूचना पाते हैं", "ಉತ್ತರ ಇಲ್ಲದಿದ್ದರೆ ಸೂಚನೆ ಪಡೆಯುತ್ತಾರೆ"], manager_hint: ["Sees alarms and sensor health only", "सिर्फ़ अलार्म और सेंसर की स्थिति देखते हैं", "ಅಲಾರಂ ಮತ್ತು ಸೆನ್ಸರ್ ಸ್ಥಿತಿ ಮಾತ್ರ ನೋಡುತ್ತಾರೆ"],
  choose_flat: ["Choose a flat", "फ्लैट चुनें", "ಫ್ಲ್ಯಾಟ್ ಆರಿಸಿ"], floor: ["Floor {n}", "मंज़िल {n}", "ಮಹಡಿ {n}"], dark_mode: ["Dark mode", "डार्क मोड", "ಡಾರ್ಕ್ ಮೋಡ್"], live: ["Live", "लाइव", "ಲೈವ್"], dismiss: ["Dismiss", "हटाएँ", "ಮುಚ್ಚಿ"], more: ["{n} more", "{n} और", "ಇನ್ನೂ {n}"], less: ["Show less", "कम दिखाएँ", "ಕಡಿಮೆ ತೋರಿಸಿ"], controls: ["Controls", "नियंत्रण", "ನಿಯಂತ್ರಣ"],
  tap_help: ["Tap to see what to do", "क्या करना है, देखने के लिए छुएँ", "ಏನು ಮಾಡಬೇಕು ಎಂದು ನೋಡಲು ಒತ್ತಿ"],
  near: ["Stay out of the area. We'll tell you when it's safe.", "उस जगह से दूर रहें। सुरक्षित होने पर बताएँगे।", "ಆ ಜಾಗದಿಂದ ದೂರವಿರಿ. ಸುರಕ್ಷಿತವಾದಾಗ ತಿಳಿಸುತ್ತೇವೆ."], normal: ["Normal", "सामान्य", "ಸಾಮಾನ್ಯ"],
} as const;
export type Key = keyof typeof UI;
type Params = Record<string, string | number | boolean | undefined>;
const fill = (s: string, p: Params = {}) => s.replace(/\{(\w+)\}/g, (_, k) => String(p[k] ?? ""));

export function useText() {
  const lang = useStore((s) => s.lang), shared = useStore((s) => s.config?.text);
  const i = L[lang];
  const t = (k: Key, p?: Params) => fill(UI[k][i], p);
  const room = (r: string) => shared?.room[r]?.[i] ?? r;
  const sensor = (s: string) => shared?.sensor[s]?.[i] ?? s;
  const say = (group: string, key: string, p: Params = {}) => {
    const row = shared?.[group]?.[key];
    if (!row) return "";
    const unit = String(p.unit ?? "");
    const out = fill(row[i], {
      ...p, sensor: p.sensor ? sensor(String(p.sensor)) : "", room: p.room ? (lang === "en" ? room(String(p.room)).toLowerCase() : room(String(p.room))) : "",
      unit: unit.startsWith("C") ? (lang === "en" ? `the floor ${unit[1]} corridor` : unit) : t("flat", { n: unit }).replace(/^F/, lang === "en" ? "f" : "F"),
    });
    return out.charAt(0).toUpperCase() + out.slice(1);
  };
  return { t, room, sensor, say, lang };
}
