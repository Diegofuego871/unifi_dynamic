"""
Fehlerprotokoll der Controller-Abfragen (seit 2.25.0).

Zweck: unregelmässige Fehler des Controllers (etwa HTTP 500 auf stat/sta)
eingrenzen. Das Log von Home Assistant zeigt pro Störung nur eine Zeile;
hier steht jede fehlgeschlagene Anfrage mit Antwortzeit und bereinigtem
Fehlertext, dazu Zähler pro Stunde und Endpunkt, auch für erfolgreiche
Anfragen (nur gezählt, nicht einzeln gespeichert).

Nie gespeichert: API-Key, Request-Header, Cookies und Antwortinhalte
erfolgreicher Abfragen. Der Endpunkt ist nur der Pfad, ohne Host.

Eigener Store pro Hub, gespeichert über PeriodicSaver und beim Entladen
sofort. Grenzen: MAX_ENTRIES Einträge, Zähler KEEP_HOURS_SECONDS.
"""

from __future__ import annotations

from dataclasses import dataclass
import html
import re
import time
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORAGE_VERSION
from .storage_util import PeriodicSaver

STORE_SUFFIX = "api_log"
SAVE_DELAY = 300
MAX_ENTRIES = 500
KEEP_HOURS_SECONDS = 14 * 86400
TEXT_LIMIT = 500

KIND_HTTP = "http"
KIND_TIMEOUT = "timeout"
KIND_NETWORK = "network"
KIND_INVALID_JSON = "invalid_json"
KINDS = (KIND_HTTP, KIND_TIMEOUT, KIND_NETWORK, KIND_INVALID_JSON)

_STYLE_SCRIPT = re.compile(r"<(style|script)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")
_LOOKS_HTML = re.compile(r"<\s*(!doctype|html|head|body|style|script|title|div|p|h\d)\b", re.I)


def clean_text(text: Any, content_type: str | None = None) -> str:
    """
    Fehlertext lesbar und kurz machen.

    Bei HTML (Fehlerseite des Controllers) zuerst <style> und <script> samt
    Inhalt, Kommentare und alle Tags entfernen, Entitäten auflösen; danach
    Leerraum zusammenfassen und erst dann kürzen. Sonst bestünden die 500
    Zeichen nur aus CSS, wie bisher die 200 Zeichen im Log.
    """
    raw = "" if text is None else str(text)
    if (content_type and "html" in content_type.lower()) or _LOOKS_HTML.search(raw):
        raw = _STYLE_SCRIPT.sub(" ", raw)
        raw = _COMMENT.sub(" ", raw)
        raw = _TAG.sub(" ", raw)
        raw = html.unescape(raw)
    return _SPACE.sub(" ", raw).strip()[:TEXT_LIMIT]


@dataclass
class ApiResult:
    """Ergebnis einer Anfrage an den Controller (ohne Inhalt bei Fehlern)."""

    ok: bool
    endpoint: str
    payload: Any = None
    kind: str | None = None
    status: int | None = None
    exc: str | None = None
    ms: float = 0.0
    content_type: str | None = None
    retry_after: str | None = None
    server: str | None = None
    text: str = ""


class ApiLog:
    """Fehlerprotokoll und Stundenzähler eines Hubs."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{entry_id}_{STORE_SUFFIX}"
        )
        self._saver = PeriodicSaver(self._store, self.data, SAVE_DELAY)
        self._entries: list[dict[str, Any]] = []
        # "<Stundenbeginn>|<Endpunkt>" -> Zähler, siehe _count.
        self._hours: dict[str, dict[str, Any]] = {}

    # -- Speicher -------------------------------------------------------------

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self.load(stored, time.time())

    def load(self, stored: dict[str, Any], now: float) -> None:
        entries = stored.get("entries") if isinstance(stored, dict) else None
        self._entries = [dict(e) for e in (entries or []) if isinstance(e, dict)][-MAX_ENTRIES:]
        hours = stored.get("hours") if isinstance(stored, dict) else None
        self._hours = {
            str(key): dict(value)
            for key, value in (hours or {}).items()
            if isinstance(value, dict) and isinstance(value.get("t"), (int, float))
        }
        self.prune(now)

    def data(self) -> dict[str, Any]:
        # Nur flache Kopien (eine Operation in C, ohne Python-Schleife): unter
        # HA 2024.12 ruft der Store diese Funktion im Executor auf, während
        # der Event Loop weiter Einträge anhängt.
        return {"entries": list(self._entries), "hours": dict(self._hours)}

    async def async_save(self) -> None:
        await self._saver.async_save()

    # -- Aufzeichnen ----------------------------------------------------------

    @callback
    def record(
        self,
        result: ApiResult,
        *,
        attempt: int,
        failures_in_row: int,
        since_success: float | None,
        now: float | None = None,
    ) -> None:
        """Eine Anfrage zählen und bei einem Fehler protokollieren."""
        at = time.time() if now is None else now
        self._count(result, at)
        if not result.ok:
            self._entries.append(
                {
                    "t": round(at, 3),
                    "endpoint": result.endpoint,
                    "attempt": attempt,
                    "kind": result.kind,
                    "status": result.status,
                    "exc": result.exc,
                    "ms": round(result.ms, 1),
                    "content_type": result.content_type,
                    "retry_after": result.retry_after,
                    "server": result.server,
                    "text": clean_text(result.text, result.content_type),
                    "failures_in_row": failures_in_row,
                    "since_success": None if since_success is None else round(since_success, 1),
                }
            )
            if len(self._entries) > MAX_ENTRIES:
                del self._entries[: len(self._entries) - MAX_ENTRIES]
        self.prune(at)
        self._saver.schedule()

    def _count(self, result: ApiResult, now: float) -> None:
        hour = now - (now % 3600)
        key = f"{int(hour)}|{result.endpoint}"
        bucket = self._hours.get(key)
        if bucket is None:
            bucket = self._hours[key] = {
                "t": int(hour),
                "endpoint": result.endpoint,
                "requests": 0,
                "errors": {},
                "ms_sum": 0.0,
                "ms_max": 0.0,
            }
        bucket["requests"] += 1
        bucket["ms_sum"] = round(bucket["ms_sum"] + result.ms, 1)
        bucket["ms_max"] = round(max(bucket["ms_max"], result.ms), 1)
        if not result.ok and result.kind:
            errors = bucket["errors"]
            errors[result.kind] = errors.get(result.kind, 0) + 1

    def prune(self, now: float) -> None:
        limit = now - KEEP_HOURS_SECONDS
        stale = [key for key, value in self._hours.items() if value["t"] < limit]
        for key in stale:
            del self._hours[key]

    # -- Abfragen -------------------------------------------------------------

    @property
    def entries(self) -> list[dict[str, Any]]:
        return list(self._entries)

    def hours(self) -> list[dict[str, Any]]:
        """Zähler pro Stunde und Endpunkt, mit mittlerer Antwortzeit."""
        out = []
        for value in sorted(self._hours.values(), key=lambda v: (v["t"], v["endpoint"])):
            requests = value["requests"] or 0
            out.append(
                {
                    **value,
                    "ms_avg": round(value["ms_sum"] / requests, 1) if requests else None,
                }
            )
        return out
