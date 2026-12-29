"""Translated text shared by the hub, push notifications and the web app."""
import json
from pathlib import Path

LANGS = {"en": 0, "hi": 1, "kn": 2}
NAMES = {"en": "English", "hi": "Hindi", "kn": "Kannada"}
TEXT = json.loads((Path(__file__).parent / "i18n.json").read_text(encoding="utf-8"))


def say(group: str, key: str, lang: str = "en", **params) -> str:
    row = TEXT[group].get(key)
    if row is None:
        return ""
    i = LANGS.get(lang, 0)
    if "room" in params:
        name = TEXT["room"][params["room"]][i]
        params["room"] = name.lower() if lang == "en" else name
    if "sensor" in params:
        params["sensor"] = TEXT["sensor"][params["sensor"]][i]
    if "unit" in params:
        u = params["unit"]
        params["unit"] = f"the floor {u[1]} corridor" if u.startswith("C") else f"flat {u}" if lang == "en" else u
    out = row[i].format_map({k: v for k, v in params.items()} | _Blank(params))
    return out[:1].upper() + out[1:]


class _Blank(dict):
    def __missing__(self, key):
        return ""
