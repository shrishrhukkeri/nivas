"""SQLite history: telemetry for the CO2 forecast KPI, incidents, and push subscriptions."""
import json
import time
import sqlite3
import threading

from . import config


class Store:
    def __init__(self, path=None) -> None:
        config.DATA.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path or config.DATA / "nivas.db", check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock, self.db:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS reading(at REAL, zone TEXT, hw INTEGER, data TEXT);
                CREATE INDEX IF NOT EXISTS reading_i ON reading(zone, at);
                CREATE TABLE IF NOT EXISTS incident(id TEXT PRIMARY KEY, data TEXT);
                CREATE TABLE IF NOT EXISTS push(endpoint TEXT PRIMARY KEY, who TEXT, lang TEXT, sub TEXT);
            """)

    def _run(self, sql: str, args=()) -> list:
        with self.lock, self.db:
            return self.db.execute(sql, args).fetchall()

    def reading(self, at: float, zone: str, hw: bool, data: dict) -> None:
        self._run("INSERT INTO reading VALUES(?,?,?,?)", (at, zone, int(hw), json.dumps(data)))

    def real_zones(self) -> list[str]:
        """Rooms where a real node has reported in the last three days."""
        return [z for (z,) in self._run("SELECT DISTINCT zone FROM reading WHERE hw = 1 AND at > ?", (time.time() - 3 * 86400,))]

    def prune(self, before: float) -> None:
        self._run("DELETE FROM reading WHERE at < ? AND hw = 0", (before,))   # real sensor logs are kept

    def export(self, zone: str) -> list[tuple]:
        return self._run("SELECT at, data FROM reading WHERE zone=? AND hw=1 ORDER BY at", (zone,))

    def incident(self, key: str, data: dict) -> None:
        self._run("INSERT OR REPLACE INTO incident VALUES(?,?)", (key, json.dumps(data)))

    def subscribe(self, who: str, lang: str, sub: dict) -> None:
        self._run("INSERT OR REPLACE INTO push VALUES(?,?,?,?)", (sub["endpoint"], who, lang, json.dumps(sub)))

    def unsubscribe(self, endpoint: str) -> None:
        self._run("DELETE FROM push WHERE endpoint=?", (endpoint,))

    def subscribers(self, who: str) -> list[tuple]:
        return self._run("SELECT lang, sub FROM push WHERE who=?", (who,))
