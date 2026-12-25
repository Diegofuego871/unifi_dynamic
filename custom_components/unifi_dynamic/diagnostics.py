"""
Diagnose-Export (seit 2.25.0): Version, Abfrage-Einstellungen, Zustand der
Verbindung und das Fehlerprotokoll der Controller-Abfragen.

Unkenntlich gemacht werden API-Key, Host, MAC- und IP-Adressen sowie
Client-Namen, auch innerhalb von Freitexten (Fehlertexte des Controllers
können etwa eine Adresse oder einen Namen enthalten).
"""

from __future__ import annotations

import re
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import (
    CONF_OFFLINE_AFTER_FAILURES,
    CONF_SCAN_INTERVAL,
    DEFAULT_OFFLINE_AFTER_FAILURES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

REDACTED = "**REDACTED**"
TO_REDACT = {"api_key", "host"}

_MAC = re.compile(r"\b[0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5}\b|\b[0-9a-fA-F]{12}\b")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
# Mindestens vier Gruppen (oder "::"), damit Uhrzeiten wie 05:54:12 bleiben.
_IPV6 = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}\b|\b(?:[0-9a-fA-F]{1,4}:){1,7}:(?:[0-9a-fA-F]{1,4})?\b")


def _secrets(entry: ConfigEntry, coordinator: Any) -> list[str]:
    """Wörtlich zu ersetzende Werte: Key, Host und Namen der Clients."""
    values = {str(entry.data.get("api_key") or ""), str(entry.data.get("host") or "")}
    cache = getattr(coordinator, "_client_cache", {}) if coordinator is not None else {}
    for data in cache.values():
        for field in ("name", "hostname"):
            value = str((data or {}).get(field) or "").strip()
            if value:
                values.add(value)
    # Längere zuerst, damit ein Name nicht nur teilweise ersetzt wird.
    return sorted((v for v in values if len(v) >= 3), key=len, reverse=True)


def scrub(value: Any, secrets: list[str]) -> Any:
    """Freitexte rekursiv bereinigen."""
    if isinstance(value, dict):
        return {key: scrub(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item, secrets) for item in value]
    if not isinstance(value, str):
        return value
    text = value
    for secret in secrets:
        text = re.sub(re.escape(secret), REDACTED, text, flags=re.I)
    text = _MAC.sub(REDACTED, text)
    text = _IPV6.sub(REDACTED, text)
    return _IPV4.sub(REDACTED, text)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Diagnose eines Hubs."""
    integration = await async_get_integration(hass, DOMAIN)
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    secrets = _secrets(entry, coordinator)

    def option(key: str, default: Any) -> Any:
        return entry.options.get(key, entry.data.get(key, default))

    out: dict[str, Any] = {
        "version": str(integration.version),
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "scan_interval": option(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            "offline_after_failures": option(
                CONF_OFFLINE_AFTER_FAILURES, DEFAULT_OFFLINE_AFTER_FAILURES
            ),
        },
        "loaded": coordinator is not None,
    }
    if coordinator is not None:
        out["state"] = {
            "clients": len(getattr(coordinator, "_client_cache", {})),
            "failures_in_row": coordinator._failures,
            "offline": coordinator._offline,
            "auth_failed": coordinator.auth_failed,
        }
        out["api_log"] = {
            "entries": coordinator.api_log.entries,
            "hours": coordinator.api_log.hours(),
        }
    return scrub(out, secrets)
