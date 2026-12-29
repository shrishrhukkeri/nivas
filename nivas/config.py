"""Settings come from environment variables or a .env file. No secrets in code."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("NIVAS_DATA", ROOT / "data"))


def _bool(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


DEMO = _bool("NIVAS_DEMO", "1")                      # demo sign-in and the Lab page
ACCESS_CODES = os.getenv("NIVAS_ACCESS_CODES", "")   # "101:code,family-101:code,manager:code"
HOST = os.getenv("NIVAS_HOST", "127.0.0.1")
PORT = int(os.getenv("NIVAS_PORT", "8000"))
MQTT_HOST = os.getenv("MQTT_HOST", "")               # empty = run the built-in broker
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
LOCAL_MODEL = os.getenv("LOCAL_MODEL", "qwen3.5:2b")
LOCAL_TIMEOUT = float(os.getenv("LOCAL_TIMEOUT", "45"))

GROQ_URL = os.getenv("GROQ_URL", "https://api.groq.com/openai/v1")
GROQ_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_BACKUP = os.getenv("GROQ_BACKUP", "openai/gpt-oss-20b")
GROQ_TIMEOUT = float(os.getenv("GROQ_TIMEOUT", "6"))
GROQ_PER_MINUTE = int(os.getenv("GROQ_PER_MINUTE", "10"))
GROQ_PER_DAY = int(os.getenv("GROQ_PER_DAY", "100"))
