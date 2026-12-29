"""Thin clients for Ollama (on the Pi) and Groq. Both return raw JSON text."""
import json
import time
from collections import deque

import httpx

from .. import config


class LLMError(Exception):
    pass


class Ollama:
    def __init__(self, client: httpx.AsyncClient, model: str = config.LOCAL_MODEL) -> None:
        self.http, self.model, self.name = client, model, "local"

    async def ready(self) -> bool:
        try:
            r = await self.http.get(f"{config.OLLAMA_URL}/api/tags", timeout=2)
            names = [m["name"] for m in r.json().get("models", [])]
            return any(n == self.model or n == f"{self.model}:latest" for n in names)
        except (httpx.HTTPError, ValueError, KeyError):
            return False

    async def ask(self, system: str, user: str, schema: dict) -> str:
        body = {"model": self.model, "stream": False, "think": False, "format": schema, "keep_alive": "60m",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"temperature": 0.2, "num_ctx": 2048, "num_predict": 320}}
        try:
            r = await self.http.post(f"{config.OLLAMA_URL}/api/chat", json=body, timeout=config.LOCAL_TIMEOUT)
            if r.status_code == 400 and "think" in r.text:       # model has no thinking switch
                body.pop("think")
                r = await self.http.post(f"{config.OLLAMA_URL}/api/chat", json=body, timeout=config.LOCAL_TIMEOUT)
            r.raise_for_status()
            return r.json()["message"]["content"]
        except (httpx.HTTPError, ValueError, KeyError) as e:
            raise LLMError(f"ollama: {type(e).__name__}") from e


class Groq:
    """gpt-oss-120b first, gpt-oss-20b if it fails. Keeps a reserve of calls for emergencies."""
    RESERVE = 0.2

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.http, self.name = client, "groq"
        self.calls: deque = deque()
        self.online = True          # the Lab can switch this off to show an internet cut
        self.last_error = ""

    @property
    def configured(self) -> bool:
        return bool(config.GROQ_KEY)

    def allowed(self, urgent: bool) -> bool:
        now = time.monotonic()
        while self.calls and now - self.calls[0] > 86400:
            self.calls.popleft()
        minute = sum(now - c < 60 for c in self.calls)
        day_cap = config.GROQ_PER_DAY * (1 if urgent else 1 - self.RESERVE)
        return minute < config.GROQ_PER_MINUTE and len(self.calls) < day_cap

    async def ask(self, system: str, user: str, schema: dict, *, urgent: bool = False, name: str = "reply") -> tuple[str, str]:
        if not self.configured or not self.online:
            raise LLMError("groq: offline")
        for model in (config.GROQ_MODEL, config.GROQ_BACKUP):
            if not self.allowed(urgent):
                raise LLMError("groq: call limit")
            self.calls.append(time.monotonic())
            body = {"model": model, "temperature": 0.2, "max_completion_tokens": 1500, "reasoning_effort": "low", "include_reasoning": False,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}}
            try:
                r = await self.http.post(f"{config.GROQ_URL}/chat/completions", json=body, timeout=config.GROQ_TIMEOUT,
                                         headers={"Authorization": f"Bearer {config.GROQ_KEY}"})
                r.raise_for_status()
                self.last_error = ""
                return r.json()["choices"][0]["message"]["content"], model
            except httpx.HTTPStatusError as e:
                self.last_error = f"HTTP {e.response.status_code}"
            except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
                self.last_error = type(e).__name__
        raise LLMError(f"groq: {self.last_error}")


def compact(packet: dict) -> str:
    return json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
