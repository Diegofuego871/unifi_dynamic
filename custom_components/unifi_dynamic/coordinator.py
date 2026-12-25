"""Coordinator mit persistentem Client-Cache und Purge-Logik."""

from __future__ import annotations

import asyncio
from email.utils import parsedate_to_datetime
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Final

from aiohttp import ClientError, ClientTimeout
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import slugify

from . import statistics_cleanup
from .api_log import (
    KIND_HTTP,
    KIND_INVALID_JSON,
    KIND_NETWORK,
    KIND_TIMEOUT,
    ApiLog,
    ApiResult,
    clean_text,
)
from .signal_log import SignalLog
from .storage_util import PeriodicSaver
from .const import (
    AP_NAMES_RETRY,
    AP_NAMES_TTL,
    CLIENT_FIELDS,
    CLIENTS_PATH,
    CONF_API_KEY,
    CONF_HOST,
    CONF_OFFLINE_AFTER_FAILURES,
    CONF_PURGE_DAYS,
    CONF_PURGE_EXCLUDE,
    CONF_SCAN_INTERVAL,
    CONF_SITE,
    CONF_VERIFY_SSL,
    DEFAULT_SITE,
    DEVICES_PATH,
    DEFAULT_OFFLINE_AFTER_FAILURES,
    DEFAULT_PURGE_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VERIFY_SSL,
    AVAIL_CONTROLLER,
    AVAIL_KEEP_DAYS,
    AVAIL_SAVE_DELAY,
    AVAIL_STORE_SUFFIX,
    CACHE_STORE_SUFFIX,
    DOMAIN,
    DOWNTIME_GRACE_SECONDS,
    FIELD_AP_NAME,
    FIELD_FIRST_SEEN,
    FIELD_SEEN_AT,
    LAST_SEEN_STEP_SECONDS,
    OFFLINE_AFTER_INTERVALS,
    OFFLINE_AFTER_SECONDS,
    PURGE_SKIP_DISABLED,
    PURGE_SKIP_NO_CONTACT,
    REQUEST_TIMEOUT_SECONDS,
    STORAGE_SAVE_DELAY,
    STORAGE_VERSION,
    STORE_ANCHOR,
    STORE_AP_NAMES,
    STORE_CLIENT_CACHE,
    STORE_DEVICE_LINKS,
    STORE_KNOWN_NAMES,
    STORE_MIGRATION_FLAG,
)

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)

# Kurze Serverfehler (seit 2.25.0): eine Wiederholung nach RETRY_DELAY_SECONDS.
# Ein Retry-After bis RETRY_AFTER_MAX_SECONDS wird beachtet, ein längeres
# heisst: nicht wiederholen. Keine Wiederholung bei Timeout, 401, 403, 429.
RETRY_STATUSES: Final = frozenset({500, 502, 503, 504})
RETRY_DELAY_SECONDS = 2.0
RETRY_AFTER_MAX_SECONDS = 10.0
# Erst ab diesem Fehlversuch in Folge eine Warnung im Log; ein einzelner
# Aussetzer, der sich sofort erholt, steht nur im Fehlerprotokoll.
WARN_AFTER_FAILURES: Final = 3


def retry_delay(retry_after: str | None) -> float | None:
    """Wartezeit vor der Wiederholung, None = nicht wiederholen."""
    if not retry_after:
        return RETRY_DELAY_SECONDS
    value = retry_after.strip()
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError, IndexError, OverflowError):
            return RETRY_DELAY_SECONDS
    if seconds > RETRY_AFTER_MAX_SECONDS:
        return None
    return max(seconds, 0.0)


# ---------------------------------------------------------------------------
# Hilfsfunktionen (zentral, damit Slug-Logik nicht mehrfach existiert)
# ---------------------------------------------------------------------------


def as_epoch_seconds(value: Any) -> float | None:
    """Wandelt einen Zeitwert in Epoch-Sekunden. Toleriert Millisekunden."""
    if value is None or isinstance(value, bool):
        return None

    try:
        v = float(value)
    except (TypeError, ValueError):
        return None

    if v <= 0:
        return None

    # Manche Quellen liefern Millisekunden.
    if v > 10_000_000_000:
        v /= 1000.0

    return v


def _first_seen(data: dict[str, Any]) -> float | None:
    """
    Erster Kontakt: bevorzugt das "first_seen" des Controllers, das auch vor
    der Installation liegende Zeiten kennt, sonst der eigene Erstkontakt.
    """
    return as_epoch_seconds(data.get("first_seen")) or as_epoch_seconds(
        data.get(FIELD_FIRST_SEEN)
    )


def preferred_client_name(data: dict[str, Any], mac: str) -> str:
    """Anzeigename eines Clients: Name, sonst Hostname, sonst MAC."""
    return str(data.get("name") or data.get("hostname") or mac)


# async_get_device_by_identifier existiert erst ab Home Assistant 2026.8.0
# (Umstellung auf pro Config-Entry eindeutige Identifier). Das alte
# async_get_device(identifiers=...) ist seither als deprecated markiert und
# wird ab 2027.8.0 entfernt, hacs.json lässt aber Home Assistant ab 2024.12.0
# zu. Das Flag wird einmalig zur Ladezeit geprüft, nicht bei jedem Aufruf.
_HAS_DEVICE_BY_IDENTIFIER: Final = hasattr(dr.DeviceRegistry, "async_get_device_by_identifier")

# Ausfallzustand je Entry über einen Reload hinweg (nicht über einen Neustart:
# die anhaltende Meldung überlebt ihn ebenfalls nicht). Wert: offline_since.
# Ohne ihn begänne ein neu geladener Coordinator mit "online", gäbe nach der
# Rückkehr des Controllers keine Entwarnung, und die Meldung bliebe stehen.
OFFLINE_STATE_KEY: Final = f"{DOMAIN}_offline_state"


def get_client_device(
    dev_reg: dr.DeviceRegistry, entry_id: str, mac: str
) -> dr.DeviceEntry | None:
    """
    Gerät eines Clients nachschlagen, kompatibel mit alten und neuen Kernen.

    Zentrale Stelle für alle Aufrufer, damit nicht an sechs Stellen einzeln
    zwischen altem und neuem Lookup unterschieden werden muss.
    """
    if _HAS_DEVICE_BY_IDENTIFIER:
        return dev_reg.async_get_device_by_identifier((DOMAIN, mac), entry_id)
    return dev_reg.async_get_device(identifiers={(DOMAIN, mac)})


def device_entry_ids(device: dr.DeviceEntry) -> set[str]:
    """
    Config Entries eines Geräts, kompatibel mit alten und neuen Kernen.

    Seit Home Assistant 2026.8 gehört ein Gerät genau einem Entry
    (config_entry_id). DeviceEntry.config_entries ist seit 2026.10 veraltet
    und fällt mit 2027.10 weg, in 2024.12 bis 2026.7 gibt es nur sie.
    Zusammengesetzte Geräte aus der Zeit vor der Umstellung liefern ihre
    Entries dort weiterhin ohne Warnung über config_entries.
    """
    if not hasattr(device, "config_entry_id"):
        return set(device.config_entries)
    if getattr(device, "is_composite_device", False):
        return set(device.config_entries)
    return {device.config_entry_id} if device.config_entry_id else set()


def client_slug(data: dict[str, Any], mac: str) -> str:
    """
    Slug für entity_ids: <name>_<letzte 4 Hex der MAC>.

    Bewusst an einer Stelle definiert; sensor.py, binary_sensor.py und
    __init__.py importieren diese Funktion, damit die IDs nicht auseinander
    laufen können.
    """
    name = preferred_client_name(data, mac)
    mac_suffix = slugify(mac.replace(":", "")[-4:]) if isinstance(mac, str) else "mac"
    return f"{slugify(name)}_{mac_suffix}"


def _extract_clients(payload: Any) -> dict[str, dict[str, Any]]:
    """Extrahiert die Clientliste aus der UniFi-Antwort."""
    if not isinstance(payload, dict):
        return {}

    data = payload.get("data")
    if not isinstance(data, list):
        return {}

    out: dict[str, dict[str, Any]] = {}
    for client in data:
        if not isinstance(client, dict):
            continue
        mac = client.get("mac")
        if mac:
            out[str(mac).lower()] = client
    return out


def normalize_mac_list(raw: Any) -> list[str]:
    """
    Ausnahmeliste vereinheitlichen: Einträge getrimmt und klein, leere
    weg, Reihenfolge bleibt. Gemeinsame Stelle für Options-Flow, Panel,
    Meldungsaktionen und Purge.
    """
    return [str(item).strip().lower() for item in (raw or []) if str(item).strip()]


def get_excluded_macs(entry: ConfigEntry) -> set[str]:
    """MACs, die vom automatischen Entfernen ausgenommen sind."""
    raw = entry.options.get(CONF_PURGE_EXCLUDE, entry.data.get(CONF_PURGE_EXCLUDE, []))
    if not isinstance(raw, (list, tuple, set)):
        return set()
    return set(normalize_mac_list(raw))


def _get_int_option(entry: ConfigEntry, key: str, default: int) -> int:
    raw = entry.options.get(key, entry.data.get(key, default))
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


# ---------------------------------------------------------------------------
# Purge-Ergebnis
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class PurgedClient:
    """Ein im Purge entfernter (oder im Testlauf ermittelter) Client."""

    mac: str
    name: str
    seen_at: float
    age_seconds: float
    entities: int

    @property
    def age_hours(self) -> float:
        return self.age_seconds / 3600

    @property
    def age_days(self) -> float:
        return self.age_seconds / 86400


@dataclass(slots=True)
class PurgeResult:
    """Ergebnis eines Purge-Laufs, Grundlage für Log und Benachrichtigung."""

    purge_days: int
    cache_size: int
    dry_run: bool = False
    skipped: bool = False
    # Grund des Aussetzens, siehe PURGE_SKIP_* in const.py. Nur gesetzt, wenn
    # skipped True ist.
    skip_reason: str | None = None
    # Sekunden seit dem letzten erfolgreichen Poll. None, wenn es noch keinen
    # gab.
    contact_gap: float | None = None
    clients: list[PurgedClient] = field(default_factory=list)
    removed_entities: int = 0
    removed_devices: int = 0
    orphan_devices: int = 0
    protected: int = 0

    @property
    def removed_clients(self) -> int:
        return len(self.clients)

    @property
    def changed(self) -> bool:
        """True, wenn etwas entfernt wurde bzw. würde."""
        return bool(self.clients) or self.orphan_devices > 0


# ---------------------------------------------------------------------------
# Coordinator
# ---------------------------------------------------------------------------


class UnifiDynamicCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Pollt /stat/sta, pflegt einen persistenten Client-Cache und purged."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry

        self.host: str = entry.data[CONF_HOST]
        self.api_key: str = entry.data[CONF_API_KEY]
        self.verify_ssl: bool = bool(entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL))
        # Site des Controllers; Hubs von vor 2.16.0 nutzen "default".
        self.site: str = str(entry.data.get(CONF_SITE) or DEFAULT_SITE)

        # Geteilte HA-Session statt eigener ClientSession.
        self.session = async_get_clientsession(hass, verify_ssl=self.verify_ssl)

        self._client_cache: dict[str, dict[str, Any]] = {}
        self._known_names: dict[str, str] = {}
        # Client-MAC -> Geräte-ID des im Panel verknüpften HA-Geräts.
        self._device_links: dict[str, str] = {}

        # MAC -> Name der UniFi-Geräte (Access Points, Switches, Gateway).
        self._ap_names: dict[str, str] = {}
        self._ap_names_updated: float | None = None
        self._ap_names_warned = False

        # Ankerzeitpunkt für die Downtime-Gutschrift: letzter erfolgreicher Poll
        # bzw. letzte Gutschrift. Verhindert doppeltes Gutschreiben.
        self._anchor: float | None = None

        # Aufeinanderfolgende fehlgeschlagene Abfragen. Grundlage der
        # Ausfallerkennung: siehe _register_failure.
        self._failures = 0
        offline_state: dict[str, float | None] = hass.data.get(OFFLINE_STATE_KEY, {})
        self._offline = entry.entry_id in offline_state
        self._offline_since: float | None = offline_state.get(entry.entry_id)
        self._contact_callback: (
            Callable[[bool, float | None, int], Awaitable[None]] | None
        ) = None

        self._migration_done = False
        # Für Entitäten gemeldeter Stand je Client: (zuletzt gesehen, RSSI).
        # Rückt bei online Clients nur in LAST_SEEN_STEP_SECONDS vor, siehe
        # _update_reported.
        self._reported: dict[str, tuple[float, Any]] = {}
        self._removal_callbacks: list[Callable[[str], None]] = []
        # Ping-Messung (ping.PingMonitor), gesetzt in __init__.py.
        self.ping: Any = None
        # Verlauf der WLAN-Signalstärke (eigene Datei).
        self.signal = SignalLog(hass, entry.entry_id)
        self.api_log = ApiLog(hass, entry.entry_id)
        # Letzter Erfolg je Endpunkt (für "Sekunden seit dem letzten Erfolg").
        self._api_last_ok: dict[str, float] = {}
        self._ap_failures = 0
        self._new_client_callback: (
            Callable[[list[tuple[str, dict[str, Any]]]], Awaitable[None]] | None
        ) = None

        # Eigene Storage-Datei pro Config-Entry (mehrere UniFi-Hosts möglich).
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}_{CACHE_STORE_SUFFIX}"
        )
        self._saver = PeriodicSaver(self._store, self._data_to_save, STORAGE_SAVE_DELAY)

        # Verfügbarkeitsprotokoll: MAC -> Wechsel [[zeit, zustand], ...],
        # älteste zuerst. Zustand 1 = online, 0 = offline, None = keine Daten
        # (HA lief nicht oder der Controller war nicht erreichbar).
        self._avail: dict[str, list[list[Any]]] = {}
        # Letzter Lauf von _async_update_data: zeigt nach einem Neustart, seit
        # wann HA nicht mehr lief.
        self._avail_tick: float | None = None
        # Start dieser Home-Assistant-Sitzung: ein Controller-Ausfall, der
        # erst nach einem Neustart erkannt wird, beginnt frühestens hier und
        # nicht beim letzten erfolgreichen Poll vor dem Neustart.
        self._started_at = time.time()
        # Controller lehnt den API-Key ab (HTTP 401/403): Panel zeigt das an,
        # HA startet einmalig "Erneut authentifizieren".
        self._auth_failed = False
        # Eine Warnung pro Störung, erst ab WARN_AFTER_FAILURES Fehlversuchen
        # in Folge; weitere bis zum nächsten Erfolg nur im Debug-Log (bei
        # 30 s Intervall sonst 2880 pro Tag). Danach eine Info zur Erholung.
        self._poll_warned = False
        self._auth_warned = False
        self._failure_started_at: float | None = None
        # Zählt jede Abfrage (Erfolg oder Fehler). Das Panel rechnet seine
        # Kennzahlen nur neu, wenn sich der Zähler geändert hat (list_clients
        # kommt alle 10 s, eine Abfrage höchstens alle 10 s, meist 30 s).
        self.data_generation = 0
        self.panel_stats_cache: dict[str, tuple[Any, dict[str, Any], dict[str, Any] | None]] = {}
        self._avail_pruned_at = 0.0
        # Die Bereinigung der Scheinunterbrüche (_drop_phantom_outages) gilt
        # nur für Daten aus 2.7.0 bis 2.11.2 und läuft genau einmal. Ohne
        # gespeichertes Protokoll gibt es keine alten Daten.
        self._avail_phantom_cleaned = True
        self._avail_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}_{AVAIL_STORE_SUFFIX}"
        )
        self._avail_saver = PeriodicSaver(
            self._avail_store, self._avail_to_save, AVAIL_SAVE_DELAY
        )

        super().__init__(
            hass,
            logger=_LOGGER,
            name=f"{DOMAIN}_{self.host}",
            update_interval=timedelta(
                seconds=_get_int_option(entry, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
            config_entry=entry,
        )

    # -- Store --------------------------------------------------------------

    def _data_to_save(self) -> dict[str, Any]:
        return {
            STORE_CLIENT_CACHE: self._client_cache,
            STORE_AP_NAMES: self._ap_names,
            STORE_KNOWN_NAMES: self._known_names,
            STORE_ANCHOR: self._anchor,
            STORE_MIGRATION_FLAG: self._migration_done,
            STORE_DEVICE_LINKS: self._device_links,
        }

    def _schedule_save(self) -> None:
        """Verzögertes Speichern, spätestens STORAGE_SAVE_DELAY nach der Änderung."""
        self._saver.schedule()

    async def async_save_now(self) -> None:
        """Sofortiger Save, z. B. bei Unload oder Shutdown."""
        try:
            await self._saver.async_save()
        except Exception as err:  # noqa: BLE001 - Save darf nie den Unload kippen
            _LOGGER.warning("Cache konnte nicht gespeichert werden: %s", err)
        try:
            await self._avail_saver.async_save()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Verfügbarkeitsprotokoll konnte nicht gespeichert werden: %s", err)
        try:
            await self.signal.async_save()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("WLAN-Verlauf konnte nicht gespeichert werden: %s", err)
        try:
            await self.api_log.async_save()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Fehlerprotokoll konnte nicht gespeichert werden: %s", err)

    # -- Verfügbarkeitsprotokoll ----------------------------------------------

    def _avail_to_save(self) -> dict[str, Any]:
        return {
            "tick": self._avail_tick,
            "clients": self._avail,
            "phantom_cleaned": self._avail_phantom_cleaned,
        }

    def _schedule_avail_save(self) -> None:
        self._avail_saver.schedule()

    async def _async_load_availability(self) -> None:
        try:
            stored = await self._avail_store.async_load()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Verfügbarkeitsprotokoll konnte nicht geladen werden: %s", err)
            return
        if not isinstance(stored, dict):
            return
        clients = stored.get("clients")
        if isinstance(clients, dict):
            for mac, events in clients.items():
                if not isinstance(events, list):
                    continue
                clean = [
                    [float(ev[0]), ev[1] if ev[1] in (0, 1) else None]
                    for ev in events
                    if isinstance(ev, list) and len(ev) == 2 and isinstance(ev[0], (int, float))
                ]
                if clean:
                    self._avail[str(mac).lower()] = clean
        # Scheinbare Unterbrüche aus 2.7.0 bis 2.11.2 entfernen (siehe
        # _drop_phantom_outages), einmalig: die Grenze hängt vom aktuellen
        # Intervall ab. Bei jedem Start liefe sie nach einer Vergrösserung des
        # Intervalls auch über echte kurze Unterbrüche. Das Flag wird danach
        # in jedem Fall gespeichert.
        self._avail_phantom_cleaned = bool(stored.get("phantom_cleaned"))
        if not self._avail_phantom_cleaned:
            self._drop_phantom_outages()
            self._avail_phantom_cleaned = True
            self._schedule_avail_save()
        tick = as_epoch_seconds(stored.get("tick"))
        # Lief HA länger nicht, ist über diese Zeit nichts bekannt: ab dem
        # letzten Lauf "keine Daten" statt den letzten Zustand weiterzuziehen.
        gap_limit = 3 * self.update_interval.total_seconds() + 60 if self.update_interval else 300
        if tick is not None and time.time() - tick > gap_limit:
            self._avail_mark_all(None, tick)
        self._avail_tick = tick

    def _drop_phantom_outages(self) -> bool:
        """
        Entfernt Scheinunterbrüche aus einem Fehler bis 2.11.2: der erste
        Poll nach jedem Start zeichnete alle Clients für genau ein
        Abfrageintervall als offline auf.

        Echte Unterbrüche sind immer länger: offline gilt ein Client erst,
        wenn sein letzter Kontakt länger als OFFLINE_AFTER_SECONDS zurückliegt
        (also frühestens beim übernächsten Poll), und der Unterbruch beginnt
        bei diesem letzten Kontakt. Grenze deshalb 60 s bzw. 1,5 Intervalle.
        """
        interval = self.update_interval.total_seconds() if self.update_interval else 0
        limit = max(OFFLINE_AFTER_SECONDS, 1.5 * interval)
        changed = False
        for mac, events in list(self._avail.items()):
            if mac == AVAIL_CONTROLLER:
                continue
            out: list[list[Any]] = []
            i = 0
            while i < len(events):
                ev = events[i]
                nxt = events[i + 1] if i + 1 < len(events) else None
                if (
                    ev[1] == 0
                    and nxt is not None
                    and nxt[1] == 1
                    and nxt[0] - ev[0] < limit
                ):
                    # Nur den Offline-Eintrag weglassen; der folgende
                    # "online"-Eintrag wird normal übernommen bzw. mit einem
                    # davorliegenden "online" zusammengelegt.
                    changed = True
                    i += 1
                    continue
                if out and out[-1][1] == ev[1]:
                    i += 1
                    continue
                out.append(ev)
                i += 1
            self._avail[mac] = out
        return changed

    @callback
    def _avail_append(self, mac: str, at: float, state: int | None) -> bool:
        events = self._avail.setdefault(mac, [])
        if events and events[-1][1] == state:
            return False
        if events:
            # Nie vor den letzten Wechsel zurück (Uhrsprünge, seen_at).
            at = max(at, events[-1][0])
            if events[-1][0] == at:
                events.pop()
                if events and events[-1][1] == state:
                    return True
        events.append([round(at, 1), state])
        return True

    @callback
    def _avail_mark_all(self, state: int | None, at: float) -> None:
        changed = False
        for mac in list(self._avail):
            changed |= self._avail_append(mac, at, state)
        if changed:
            self._schedule_avail_save()

    @callback
    def _avail_record(self, now: float) -> None:
        """Nach einem erfolgreichen Poll: Zustandswechsel aller Clients festhalten."""
        changed = self._avail_append(AVAIL_CONTROLLER, now, 1)
        for mac, data in self._client_cache.items():
            # Direkt aus dem Cache, nicht über is_client_online: das liest
            # self.data, und das stammt noch vom vorherigen Poll - beim ersten
            # Poll nach einem Start ist es leer, und alle Clients erschienen
            # einen Poll lang als offline.
            seen = as_epoch_seconds(data.get(FIELD_SEEN_AT))
            online = seen is not None and (now - seen) <= self.offline_after
            events = self._avail.get(mac)
            last = events[-1][1] if events else "missing"
            state = 1 if online else 0
            if last == state:
                continue
            at = now
            if state == 0 and last == 1 and seen is not None:
                # Offline ab dem letzten Kontakt, nicht erst ab der Erkennung.
                at = min(now, seen)
            changed |= self._avail_append(mac, at, state)
        if now - self._avail_pruned_at > 3600:
            self._avail_pruned_at = now
            changed |= self._avail_prune(now)
        if changed:
            self._schedule_avail_save()

    @callback
    def _avail_prune(self, now: float) -> bool:
        """Wechsel älter als AVAIL_KEEP_DAYS verwerfen, den Zustand davor behalten."""
        cutoff = now - AVAIL_KEEP_DAYS * 86400
        changed = False
        for mac in list(self._avail):
            if mac != AVAIL_CONTROLLER and mac not in self._client_cache:
                del self._avail[mac]
                changed = True
                continue
            events = self._avail[mac]
            old = [ev for ev in events if ev[0] < cutoff]
            if len(old) > 1 or (old and old[-1][0] < cutoff and len(events) > len(old)):
                keep = [[cutoff, old[-1][1]]] + [ev for ev in events if ev[0] >= cutoff]
                self._avail[mac] = keep
                changed = True
        return changed

    def availability_summary(self, mac: str, seconds: float) -> dict[str, Any] | None:
        """
        Kurzfassung für die Kacheln im Panel: Anteil erreichbar, Zahl der
        Unterbrüche und längster, aus dem eigenen Protokoll. Zeiten ohne
        Daten zählen nicht mit (wie im Zeitstrahl).
        """
        now = time.time()
        start = now - seconds
        events = self._avail.get(mac.lower(), [])
        if not events:
            return None
        before = [ev for ev in events if ev[0] <= start]
        seq = ([[start, before[-1][1]]] if before else []) + [ev for ev in events if ev[0] > start]
        on = off = 0.0
        outages = 0
        longest = 0.0
        for i, (at, state) in enumerate(seq):
            end = seq[i + 1][0] if i + 1 < len(seq) else now
            span = max(0.0, end - at)
            if state == 1:
                on += span
            elif state == 0:
                off += span
                longest = max(longest, span)
                if at > start or i == 0:
                    outages += 1
        covered = on + off
        if covered <= 0:
            return None
        return {
            "pct": round(on / covered * 100, 1),
            "outages": outages,
            "longest": round(longest),
            "covered": round(covered),
        }

    def availability(self, mac: str, start: float) -> dict[str, Any]:
        """Wechsel ab start (mit dem Zustand davor) für das Panel."""
        events = self._avail.get(mac.lower(), [])
        before = [ev for ev in events if ev[0] <= start]
        after = [ev for ev in events if ev[0] > start]
        out = ([[start, before[-1][1]]] if before else []) + after
        return {
            "since": events[0][0] if events else None,
            "events": out,
            "now": time.time(),
        }

    async def async_load_cache(self) -> None:
        """
        Lädt den persistierten Client-Cache.

        Muss vor async_config_entry_first_refresh() laufen, damit offline
        Clients ihre letzten bekannten Werte und ihr _seen_at behalten.
        """
        await self._async_load_availability()
        try:
            await self.api_log.async_load()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Fehlerprotokoll konnte nicht geladen werden: %s", err)
        try:
            await self.signal.async_load()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("WLAN-Verlauf konnte nicht geladen werden: %s", err)
        try:
            stored = await self._store.async_load()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Persistenter Cache konnte nicht geladen werden: %s", err)
            return

        if not isinstance(stored, dict):
            return

        self._migration_done = bool(stored.get(STORE_MIGRATION_FLAG, False))
        self._anchor = as_epoch_seconds(stored.get(STORE_ANCHOR))

        links = stored.get(STORE_DEVICE_LINKS)
        if isinstance(links, dict):
            self._device_links = {
                str(mac).lower(): str(device_id)
                for mac, device_id in links.items()
                if device_id
            }

        names = stored.get(STORE_KNOWN_NAMES)
        if isinstance(names, dict):
            self._known_names = {
                str(mac).lower(): str(name) for mac, name in names.items()
            }

        ap_names = stored.get(STORE_AP_NAMES)
        if isinstance(ap_names, dict):
            # Zeitstempel bewusst nicht persistiert: der erste Poll nach einem
            # Neustart holt die Liste frisch, die gespeicherten Namen überbrücken
            # nur die Zeit bis dahin.
            self._ap_names = {
                str(mac).lower(): str(name) for mac, name in ap_names.items()
            }

        cache = stored.get(STORE_CLIENT_CACHE)
        if isinstance(cache, dict):
            self._client_cache = self._normalise_cache(cache)

        _LOGGER.debug("Persistenter Cache geladen: %s Clients", len(self._client_cache))

        self._credit_downtime()

    def _normalise_cache(self, stored: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """
        Reduziert den gespeicherten Cache auf die Whitelist und stellt sicher,
        dass jeder Client ein _seen_at hat.

        Altbestand ohne _seen_at wird aus dem früheren UniFi-Feld last_seen
        abgeleitet, sonst konservativ auf jetzt gesetzt. Damit löscht der erste
        Purge nach dem Update nichts zu früh.
        """
        now = time.time()
        out: dict[str, dict[str, Any]] = {}
        backfilled = 0

        for mac, raw in stored.items():
            if not isinstance(raw, dict):
                continue

            mac_l = str(mac).lower()
            entry: dict[str, Any] = {
                key: raw[key] for key in CLIENT_FIELDS if raw.get(key) is not None
            }
            entry["mac"] = mac_l

            seen_at = as_epoch_seconds(raw.get(FIELD_SEEN_AT))
            if seen_at is None:
                seen_at = as_epoch_seconds(raw.get("last_seen"))
                if seen_at is None:
                    seen_at = now
                backfilled += 1

            entry[FIELD_SEEN_AT] = min(seen_at, now)
            first_seen = as_epoch_seconds(raw.get(FIELD_FIRST_SEEN))
            if first_seen is not None:
                entry[FIELD_FIRST_SEEN] = min(first_seen, now)
            out[mac_l] = entry

        if backfilled:
            _LOGGER.info(
                "%s Clients ohne %s aus Altbestand übernommen",
                backfilled,
                FIELD_SEEN_AT,
            )

        return out

    def _credit_downtime(self) -> None:
        """
        Schreibt eine Lücke ohne erfolgreichen Poll allen _seen_at gut.

        Läuft beim Laden des Caches (HA-Stillstand) und vor dem Merge jedes
        erfolgreichen Polls (Controller-Ausfall). Ohne das würde der erste
        Purge nach einer langen Lücke alle Clients, die gerade nicht im Netz
        sind, gleichzeitig als stale einstufen und in einem Lauf löschen.
        """
        if self._anchor is None or not self._client_cache:
            return

        now = time.time()
        gap = now - self._anchor
        if gap <= DOWNTIME_GRACE_SECONDS:
            return

        for data in self._client_cache.values():
            seen = as_epoch_seconds(data.get(FIELD_SEEN_AT))
            data[FIELD_SEEN_AT] = now if seen is None else min(seen + gap, now)

        # Anker nachziehen, damit die gleiche Lücke nicht zweimal gutgeschrieben
        # wird, falls der nächste Poll ebenfalls fehlschlägt.
        self._anchor = now

        _LOGGER.info(
            "Kein erfolgreicher UniFi-Poll seit %.1f Stunden; Purge-Alter aller "
            "Clients um diese Zeit gutgeschrieben",
            gap / 3600,
        )
        self._schedule_save()

    # -- Migrationsflag -----------------------------------------------------

    @property
    def migration_done(self) -> bool:
        return self._migration_done

    @callback
    def mark_migration_done(self) -> None:
        """
        Merkt die erledigte Entity-ID-Migration im Store.

        Bewusst nicht in entry.options: ein Options-Write würde den
        Update-Listener und damit einen Reload während des Setups auslösen.
        """
        if not self._migration_done:
            self._migration_done = True
            self._schedule_save()

    # -- Removal-Callbacks --------------------------------------------------

    @callback
    def async_add_removal_callback(
        self, target: Callable[[str], None]
    ) -> Callable[[], None]:
        """
        Registriert einen Callback, der bei gepurgten MACs aufgerufen wird.

        Die Plattformen räumen damit ihre known-Sets auf. Ohne das bleibt eine
        zurückkehrende MAC bis zum nächsten Reload ohne Entities.
        """
        self._removal_callbacks.append(target)

        @callback
        def _remove() -> None:
            if target in self._removal_callbacks:
                self._removal_callbacks.remove(target)

        return _remove

    @callback
    def async_set_new_client_callback(
        self,
        target: Callable[[list[tuple[str, dict[str, Any]]]], Awaitable[None]] | None,
    ) -> None:
        """
        Setzt den Handler für erstmals gesehene Clients.

        Der Handler bekommt die fertigen Cache-Einträge mitgeliefert, nicht nur
        die MACs. So hängt er nicht davon ab, ob self.data zum Zeitpunkt der
        Ausführung schon aktualisiert ist.
        """
        self._new_client_callback = target

    @callback
    def async_set_contact_callback(
        self,
        target: Callable[[bool, float | None, int], Awaitable[None]] | None,
    ) -> None:
        """
        Setzt den Handler für Ausfall und Rückkehr des Controllers.

        Aufgerufen wird er nur bei einem Zustandswechsel, mit (offline,
        Dauer/Abstand in Sekunden, Zahl der Fehlversuche). Die Meldungslogik
        bleibt damit ausserhalb des Coordinators.
        """
        self._contact_callback = target

    @property
    def offline(self) -> bool:
        """True, sobald genug Abfragen hintereinander fehlgeschlagen sind."""
        return self._offline

    @callback
    def _fire_contact_callback(
        self, offline: bool, seconds: float | None, failures: int
    ) -> None:
        if self._contact_callback is None:
            return
        self.hass.async_create_task(
            self._contact_callback(offline, seconds, failures)
        )

    @property
    def auth_failed(self) -> bool:
        """True, solange der Controller den API-Key ablehnt."""
        return self._auth_failed

    # -- Anfragen an den Controller -------------------------------------------

    async def _api_get(self, path: str) -> ApiResult:
        """
        Eine GET-Anfrage, Ergebnis ohne Exception.

        Gemessen wird die Zeit bis zur vollständigen Antwort. Bei Fehlern
        werden nur Status, Art, Antwortzeit, einige Antwort-Header und der
        Fehlertext festgehalten, nie Request-Header oder der API-Key.
        """
        url = f"https://{self.host}{path}"
        headers = {"X-API-KEY": self.api_key, "Accept": "application/json"}
        result = ApiResult(ok=False, endpoint=path)
        start = time.monotonic()
        try:
            async with self.session.get(url, headers=headers, timeout=REQUEST_TIMEOUT) as resp:
                result.status = resp.status
                result.content_type = resp.headers.get("Content-Type")
                result.retry_after = resp.headers.get("Retry-After")
                result.server = resp.headers.get("Server")
                if resp.status >= 400:
                    result.kind = KIND_HTTP
                    result.text = await resp.text()
                else:
                    result.payload = await resp.json(content_type=None)
                    result.ok = True
        except asyncio.TimeoutError as err:
            result.kind, result.exc = KIND_TIMEOUT, type(err).__name__
        except ClientError as err:
            result.kind, result.exc, result.text = KIND_NETWORK, type(err).__name__, str(err)
        except ValueError as err:
            result.kind, result.exc, result.text = KIND_INVALID_JSON, type(err).__name__, str(err)
        result.ms = (time.monotonic() - start) * 1000
        return result

    async def _api_request(self, path: str, attempt: int, failures_in_row: int) -> ApiResult:
        """Anfrage stellen und ins Fehlerprotokoll schreiben (Erfolge nur zählen)."""
        result = await self._api_get(path)
        now = time.time()
        last_ok = self._api_last_ok.get(path)
        self.api_log.record(
            result,
            attempt=attempt,
            failures_in_row=failures_in_row if not result.ok else 0,
            since_success=None if last_ok is None else now - last_ok,
            now=now,
        )
        if result.ok:
            self._api_last_ok[path] = now
        else:
            _LOGGER.debug(
                "UniFi API %s Versuch %s fehlgeschlagen: %s %s nach %.0f ms",
                path,
                attempt,
                result.kind,
                result.status or result.exc,
                result.ms,
            )
        return result

    @staticmethod
    def _describe(result: ApiResult) -> str:
        if result.kind == KIND_HTTP:
            return f"HTTP {result.status}"
        if result.kind == KIND_TIMEOUT:
            return "Timeout"
        if result.kind == KIND_INVALID_JSON:
            return "ungültiges JSON"
        return f"Netzwerkfehler ({result.exc})"

    def _log_poll_failure(self, result: ApiResult, failures_in_row: int) -> None:
        """
        Warnung erst ab dem WARN_AFTER_FAILURES-ten Fehlversuch in Folge,
        einmal pro Störung; davor und danach nur Debug.
        """
        if failures_in_row == 1:
            self._failure_started_at = time.time()
        if self._poll_warned or failures_in_row < WARN_AFTER_FAILURES:
            return
        self._poll_warned = True
        _LOGGER.warning(
            "UniFi API %s: %s, %s. Abfrage in Folge fehlgeschlagen (Antwort nach "
            "%.0f ms), verwende bestehenden Cache weiter: %s",
            result.endpoint,
            self._describe(result),
            failures_in_row,
            result.ms,
            clean_text(result.text, result.content_type) or "-",
        )

    def _log_poll_recovered(self, was_offline: bool, failures: int) -> None:
        """Info zur Erholung, wenn vorher gewarnt wurde."""
        started = self._failure_started_at
        self._failure_started_at = None
        self._auth_warned = False
        if not self._poll_warned:
            return
        self._poll_warned = False
        # War der Controller schon als ausgefallen gemeldet, schreibt
        # _register_success die Erholung selbst ins Log.
        if was_offline:
            return
        _LOGGER.info(
            "UniFi API %s antwortet wieder, nach %.0f s und %s fehlgeschlagenen "
            "Abfragen",
            CLIENTS_PATH.format(site=self.site),
            0.0 if started is None else time.time() - started,
            failures,
        )

    def _register_failure(self, reason: str) -> None:
        """
        Zählt eine fehlgeschlagene Abfrage und meldet beim Erreichen der
        Schwelle.

        Gezählt wird nicht die Zeit, sondern die Zahl der Versuche: Bei 15
        Sekunden Abfrageintervall bedeuten 30 Versuche 7,5 Minuten, bei 60
        Sekunden eine halbe Stunde. Der Nutzer bestimmt die Empfindlichkeit
        damit in der Einheit, die er auch beim Intervall sieht.
        """
        self._failures += 1

        threshold = max(
            1,
            _get_int_option(
                self.entry,
                CONF_OFFLINE_AFTER_FAILURES,
                DEFAULT_OFFLINE_AFTER_FAILURES,
            ),
        )

        if self._offline or self._failures < threshold:
            _LOGGER.debug(
                "Abfrage fehlgeschlagen (%s), %s von %s", reason, self._failures, threshold
            )
            return

        self._offline = True
        self._offline_since = self._anchor
        self.hass.data.setdefault(OFFLINE_STATE_KEY, {})[
            self.entry.entry_id
        ] = self._offline_since
        # Ohne Controller ist der Zustand der Clients unbekannt; der Controller
        # selbst gilt ab dem letzten erfolgreichen Poll als nicht erreichbar.
        at = max(self._anchor or 0.0, self._started_at)
        self._avail_mark_all(None, at)
        self._avail_append(AVAIL_CONTROLLER, at, 0)
        self._schedule_avail_save()
        gap = None if self._anchor is None else time.time() - self._anchor

        _LOGGER.warning(
            "UniFi-Controller %s gilt als ausgefallen: %s Abfragen in Folge "
            "fehlgeschlagen (%s)",
            self.host,
            self._failures,
            reason,
        )
        self._fire_contact_callback(True, gap, self._failures)

    def _register_success(self) -> None:
        """Setzt den Zähler zurück und gibt bei Bedarf sofort Entwarnung."""
        failures = self._failures
        self._failures = 0

        if not self._offline:
            return

        self._offline = False
        self.hass.data.get(OFFLINE_STATE_KEY, {}).pop(self.entry.entry_id, None)
        outage = (
            None
            if self._offline_since is None
            else max(time.time() - self._offline_since, 0.0)
        )
        self._offline_since = None

        _LOGGER.info(
            "UniFi-Controller %s antwortet wieder, nach %s fehlgeschlagenen "
            "Abfragen",
            self.host,
            failures,
        )
        self._fire_contact_callback(False, outage, failures)

    @callback
    def _notify_removed(self, mac: str) -> None:
        self.signal.forget(mac)
        for target in list(self._removal_callbacks):
            try:
                target(mac)
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Removal-Callback fehlgeschlagen: %s", err)

    # -- Cache-Zugriff für Entities ----------------------------------------

    def client_data(self, mac: str) -> dict[str, Any]:
        return (self.data or {}).get(mac, {})

    def access_point_name(self, ap_mac: Any) -> str | None:
        """Name des Access Points, sonst dessen MAC, sonst None."""
        key = str(ap_mac or "").strip().lower()
        if not key:
            return None
        return self._ap_names.get(key) or key

    def client_snapshot(self, mac: str) -> dict[str, Any]:
        """
        Kopie des Cache-Eintrags plus aufgelöstem AP-Namen.

        Liest bewusst aus dem Cache und nicht aus self.data, damit sie auch
        während eines laufenden Updates korrekte Werte liefert.
        """
        data = dict(self._client_cache.get(mac.lower(), {}))
        if not data:
            return data

        ap_name = self.access_point_name(data.get("ap_mac"))
        if ap_name:
            data[FIELD_AP_NAME] = ap_name
        return data

    def seen_at(self, mac: str) -> float | None:
        return as_epoch_seconds(self.client_data(mac).get(FIELD_SEEN_AT))

    def is_client_online(self, mac: str) -> bool:
        """
        Online, wenn der Client beim letzten erfolgreichen Poll gesehen wurde.

        Referenz ist bewusst der letzte erfolgreiche Poll, nicht die Wanduhr:
        bei einem Controller-Ausfall friert der Zustand ein, statt alle Clients
        nach einer Minute auf offline zu kippen.
        """
        seen = self.seen_at(mac)
        if seen is None:
            return False

        reference = self._anchor if self._anchor is not None else time.time()
        return (reference - seen) <= self.offline_after

    @property
    def offline_after(self) -> float:
        """
        Sekunden ohne Sichtung, ab denen ein Client offline ist: mindestens
        OFFLINE_AFTER_SECONDS, sonst OFFLINE_AFTER_INTERVALS Abfrageintervalle.
        """
        interval = self.update_interval.total_seconds() if self.update_interval else 0
        return max(OFFLINE_AFTER_SECONDS, OFFLINE_AFTER_INTERVALS * interval)

    @callback
    def _update_reported(self) -> None:
        """
        Gemeldeten Stand (zuletzt gesehen, RSSI) für die Entitäten nachführen.

        Online: nur, wenn seit dem gemeldeten Wert LAST_SEEN_STEP_SECONDS
        vergangen sind. Offline: sofort der genaue letzte Kontakt. Grundlage
        sind Cache und letzter erfolgreicher Poll, nicht self.data - das ist
        während des Updates noch der vorige Stand.
        """
        reference = self._anchor if self._anchor is not None else time.time()
        limit = self.offline_after
        for mac, data in self._client_cache.items():
            seen = as_epoch_seconds(data.get(FIELD_SEEN_AT))
            if seen is None:
                continue
            rssi = data.get("rssi")
            prev = self._reported.get(mac)
            online = (reference - seen) <= limit
            if online and prev is not None and seen - prev[0] < LAST_SEEN_STEP_SECONDS:
                continue
            self._reported[mac] = (seen, rssi)

    def reported_seen_at(self, mac: str) -> float | None:
        """Zuletzt gesehen für die Entitäten (siehe _update_reported)."""
        reported = self._reported.get(mac.lower())
        return reported[0] if reported is not None else self.seen_at(mac)

    def reported_rssi(self, mac: str) -> Any:
        """RSSI im selben Takt wie reported_seen_at."""
        reported = self._reported.get(mac.lower())
        return reported[1] if reported is not None else self.client_data(mac).get("rssi")

    @property
    def client_count(self) -> int:
        """Anzahl der Zeilen von panel_clients() (eine pro Cache-Eintrag), ohne sie zu bauen."""
        return len(self._client_cache)

    def panel_clients(self) -> list[dict[str, Any]]:
        """
        Eine Zeile pro Client dieses Hosts, für das Panel.

        Absichtlich eine eigene, flache Struktur statt des rohen Cache-
        Eintrags: das Panel soll sich nicht um interne Feldnamen kümmern
        müssen, und ein künftig geändertes Cache-Format bricht die Tabelle
        nicht mit.
        """
        rows: list[dict[str, Any]] = []
        for mac in list(self._client_cache):
            data = self.client_snapshot(mac)
            rows.append(
                {
                    "mac": mac,
                    "name": preferred_client_name(data, mac),
                    "ip": data.get("ip"),
                    "essid": data.get("essid"),
                    "hostname": data.get("hostname"),
                    "ap_name": data.get(FIELD_AP_NAME),
                    "is_wired": data.get("is_wired"),
                    "rssi": data.get("rssi"),
                    "signal": data.get("signal"),
                    "seen_at": data.get(FIELD_SEEN_AT),
                    "first_seen": _first_seen(data),
                    "online": self.is_client_online(mac),
                }
            )
        return rows

    # -- Verknüpfte HA-Geräte ---------------------------------------------------

    def linked_device_id(self, mac: str) -> str | None:
        return self._device_links.get(mac.lower())

    @callback
    def set_device_link(self, mac: str, device_id: str | None) -> bool:
        """
        Setzt oder entfernt die Verknüpfung eines Clients mit einem HA-Gerät.

        Nur für Clients im Cache: eine Verknüpfung ohne Client wäre nirgends
        sichtbar und würde nie aufgeräumt. Gibt zurück, ob sich etwas
        geändert hat.
        """
        mac_l = mac.lower()
        if mac_l not in self._client_cache:
            return False
        current = self._device_links.get(mac_l)
        if device_id:
            if current == device_id:
                return False
            self._device_links[mac_l] = device_id
        else:
            if current is None:
                return False
            self._device_links.pop(mac_l)
        self._schedule_save()
        return True

    # -- Update -------------------------------------------------------------

    def _merge_client(self, mac: str, new: dict[str, Any], now: float) -> None:
        mac_l = mac.lower()
        current = self._client_cache.setdefault(mac_l, {"mac": mac_l})

        for key in CLIENT_FIELDS:
            value = new.get(key)
            if value is None:
                continue
            current[key] = value

        current["mac"] = mac_l
        current[FIELD_SEEN_AT] = now

    def _log_name_changes(self, fresh: dict[str, dict[str, Any]]) -> None:
        for mac, data in fresh.items():
            mac_l = mac.lower()
            new_name = preferred_client_name(data, mac_l)
            old_name = self._known_names.get(mac_l)

            if old_name is not None and old_name != new_name:
                _LOGGER.info(
                    "Client-Name geändert: %s -> %s (%s)", old_name, new_name, mac_l
                )

            self._known_names[mac_l] = new_name

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """
        Holt die aktive Clientliste.

        Netzwerkfehler sind hier nicht fatal: der bestehende Cache wird
        weitergegeben. Der Purge läuft bewusst NICHT hier, sondern nur
        zeitgesteuert aus __init__.py, damit Purge-Fehler nicht als API-Fehler
        getarnt werden.
        """
        self._avail_tick = time.time()
        self.data_generation += 1
        path = CLIENTS_PATH.format(site=self.site)
        failures_in_row = self._failures + 1

        result = await self._api_request(path, 1, failures_in_row)
        # Kurzer Serverfehler: einmal wiederholen. Beide Versuche stehen im
        # Fehlerprotokoll, zusammen zählen sie als EIN Fehlversuch, damit
        # offline_after_failures seine Bedeutung behält.
        if not result.ok and result.kind == KIND_HTTP and result.status in RETRY_STATUSES:
            delay = retry_delay(result.retry_after)
            if delay is not None:
                await asyncio.sleep(delay)
                result = await self._api_request(path, 2, failures_in_row)

        if not result.ok:
            if result.kind == KIND_HTTP and result.status in (401, 403):
                # Der Controller antwortet, lehnt aber den Key ab: das ist
                # kein Ausfall. Home Assistant zeigt die Neuanmeldung an; eine
                # Meldung "nicht erreichbar" und Lücken im Controller-Protokoll
                # wären falsch. Sofort eine Warnung, einmal pro Störung.
                if not self._auth_warned:
                    self._auth_warned = True
                    _LOGGER.warning(
                        "UniFi API %s: HTTP %s, der Controller lehnt den API-Key "
                        "ab, verwende bestehenden Cache weiter: %s",
                        path,
                        result.status,
                        clean_text(result.text, result.content_type) or "-",
                    )
                if not self._auth_failed:
                    self._auth_failed = True
                    self.entry.async_start_reauth(self.hass)
                return dict(self._client_cache)
            self._log_poll_failure(result, failures_in_row)
            self._register_failure(self._describe(result).split(" (")[0])
            return dict(self._client_cache)

        payload = result.payload

        # Ab hier bewusst ohne try: Fehler in der eigenen Verarbeitung sollen
        # als echter Coordinator-Fehler sichtbar werden, nicht als API-Problem.
        fresh = _extract_clients(payload)
        now = time.time()

        # Erstbefüllung erkennen, bevor gemerged wird. Ohne diese Prüfung würde
        # eine Neuinstallation eine Meldung pro bereits vorhandenem Client
        # auslösen.
        first_fill = not self._client_cache
        new_macs = [mac for mac in fresh if mac not in self._client_cache]

        # Erster Erfolg nach einer langen Lücke ohne Kontakt zum Controller:
        # die Lücke wie bei einem HA-Stillstand gutschreiben, bevor gemerged
        # wird. Sonst zählte die ganze Ausfallzeit zum Purge-Alter der Clients,
        # die gerade nicht im Netz sind, und der nächste Purge entfernte sie.
        # Nur nach Fehlversuchen: bei einem Abfrageintervall nahe der Grenze
        # (bis 3600 s) läge sonst schon die normale Pause darüber, und kein
        # Client würde je altern.
        if self._failures or self._auth_failed:
            self._credit_downtime()

        self._log_name_changes(fresh)

        for mac, data in fresh.items():
            self._merge_client(mac, data, now)

        # WLAN-Verlauf: nur Clients, die gerade im WLAN gesehen wurden.
        recorded = False
        for mac, data in fresh.items():
            dbm = (data or {}).get("signal")
            if not (data or {}).get("is_wired") and isinstance(dbm, (int, float)) and not isinstance(dbm, bool):
                self.signal.record(mac, dbm, (data or {}).get("ap_mac"), now)
                recorded = True
        if recorded:
            self.signal.prune(now)
            self.signal.schedule_save()

        # Eigener Erstkontakt als Ersatz für ein fehlendes "first_seen" des
        # Controllers. Nicht bei der Erstbefüllung: dort wäre es nur der
        # Installationszeitpunkt, nicht der erste Kontakt des Clients.
        if not first_fill:
            for mac in new_macs:
                self._client_cache[mac.lower()][FIELD_FIRST_SEEN] = now

        self._anchor = now
        self._auth_failed = False

        # Erst nach dem Merge: Die Entwarnung soll nicht rausgehen, bevor die
        # frischen Daten im Cache stehen. Setzt den Fehlerzähler zurück.
        was_offline = self._offline
        failures = self._failures
        self._register_success()
        self._log_poll_recovered(was_offline, failures)
        self._avail_record(now)
        self._update_reported()

        # Vor der Meldung über neue Clients, damit dort der AP-Name steht.
        refreshed = False
        if self._needs_ap_refresh():
            await self._async_refresh_ap_names()
            refreshed = True

        # Hängt ein erstmals gesehener Client an einer unbekannten AP-MAC, wird
        # die Geräteliste sofort nachgeladen, ohne die Sperrfrist abzuwarten.
        # Betrifft nur den Erstkontakt und ist damit selten.
        if new_macs and not first_fill and not refreshed and self._has_unknown_ap(new_macs):
            await self._async_refresh_ap_names()

        self._schedule_save()

        if new_macs:
            self._handle_new_clients(new_macs, first_fill)

        return dict(self._client_cache)

    @callback
    def _handle_new_clients(self, new_macs: list[str], first_fill: bool) -> None:
        """Loggt erstmals gesehene Clients und stösst die Meldung an."""
        if first_fill:
            _LOGGER.info(
                "Erstbefüllung des Caches mit %s Clients, keine Meldung über "
                "neue Geräte",
                len(new_macs),
            )
            return

        clients: list[tuple[str, dict[str, Any]]] = []
        for mac in new_macs:
            data = self.client_snapshot(mac)

            _LOGGER.info(
                "Neuer Client erkannt: %s (%s)",
                preferred_client_name(data, mac),
                mac,
            )
            clients.append((mac, data))

        if self._new_client_callback is not None and clients:
            self.hass.async_create_task(self._new_client_callback(clients))

    # -- AP-Namen -----------------------------------------------------------

    def _needs_ap_refresh(self) -> bool:
        if self._ap_names_updated is None:
            return True

        age = time.time() - self._ap_names_updated
        if age >= AP_NAMES_TTL:
            return True

        if age < AP_NAMES_RETRY:
            return False

        # Ein Client hängt an einem AP, dessen MAC wir nicht kennen.
        return any(
            str(data.get("ap_mac") or "").lower() not in self._ap_names
            for data in self._client_cache.values()
            if data.get("ap_mac")
        )

    def _has_unknown_ap(self, macs: list[str]) -> bool:
        """True, wenn einer der Clients an einem unbekannten AP hängt."""
        for mac in macs:
            ap_mac = str(self._client_cache.get(mac, {}).get("ap_mac") or "").lower()
            if ap_mac and ap_mac not in self._ap_names:
                return True
        return False

    async def _async_refresh_ap_names(self) -> None:
        """
        Holt die UniFi-Geräteliste, um AP-MACs auf Namen abzubilden.

        Rein kosmetisch: schlägt der Aufruf fehl, zeigen die Sensoren die
        AP-MAC statt des Namens. Der Client-Poll bleibt davon unberührt.
        """
        path = DEVICES_PATH.format(site=self.site)
        result = await self._api_request(path, 1, self._ap_failures + 1)
        if not result.ok:
            self._ap_failures += 1
            self._log_ap_problem(
                self._describe(result)
                if result.kind == KIND_HTTP
                else clean_text(result.text) or self._describe(result)
            )
            return
        self._ap_failures = 0
        payload = result.payload

        entries = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            self._log_ap_problem("unerwartetes Antwortformat")
            return

        names: dict[str, str] = {}
        for device in entries:
            if not isinstance(device, dict):
                continue
            mac = str(device.get("mac") or "").strip().lower()
            if not mac:
                continue
            names[mac] = str(device.get("name") or device.get("model") or mac)

        self._ap_names_updated = time.time()

        if not names:
            self._log_ap_problem("keine Geräte in der Antwort")
            return

        if names != self._ap_names:
            self._ap_names = names
            self._schedule_save()

        self._ap_names_warned = False
        _LOGGER.debug("AP-Namen aktualisiert: %s UniFi-Geräte", len(names))

    def _log_ap_problem(self, reason: str) -> None:
        """Einmal deutlich warnen, danach nur noch Debug."""
        self._ap_names_updated = time.time()

        if self._ap_names_warned:
            _LOGGER.debug("AP-Namen konnten nicht geladen werden: %s", reason)
            return

        self._ap_names_warned = True
        _LOGGER.warning(
            "AP-Namen konnten nicht von %s geladen werden (%s). Die Sensoren "
            "zeigen bis auf Weiteres die AP-MAC statt des Namens.",
            DEVICES_PATH.format(site=self.site),
            reason,
        )

    # -- Purge --------------------------------------------------------------

    async def async_purge_stale(self, dry_run: bool = False) -> PurgeResult:
        """
        Entfernt Clients, die seit purge_days nicht mehr gesehen wurden.

        Grundlage ist ausschliesslich das selbst gesetzte _seen_at, gemessen
        gegen den letzten erfolgreichen Poll. Liegt dieser länger als
        DOWNTIME_GRACE_SECONDS zurück, setzt der Lauf aus: ein nicht
        erreichbarer Controller darf keinen Bestand löschen. Mit dry_run=True
        wird nur ermittelt, was entfernt würde; es wird nichts verändert.
        """
        purge_days = _get_int_option(self.entry, CONF_PURGE_DAYS, DEFAULT_PURGE_DAYS)
        result = PurgeResult(
            purge_days=purge_days,
            cache_size=len(self._client_cache),
            dry_run=dry_run,
        )

        if purge_days <= 0:
            result.skipped = True
            result.skip_reason = PURGE_SKIP_DISABLED
            _LOGGER.debug("Purge deaktiviert (purge_days=%s)", purge_days)
            return result

        now = time.time()

        # Referenz ist der letzte erfolgreiche Poll, nicht die Wanduhr. Sonst
        # altern die Zeitstempel weiter, während der Controller nicht
        # erreichbar ist, und nach purge_days wäre der gesamte Bestand fällig -
        # obwohl kein einziger Client tatsächlich verschwunden ist. Dieselbe
        # Referenz nutzt is_client_online.
        reference = self._anchor
        gap = None if reference is None else now - reference

        if reference is None or gap > DOWNTIME_GRACE_SECONDS:
            result.skipped = True
            result.skip_reason = PURGE_SKIP_NO_CONTACT
            result.contact_gap = gap
            _LOGGER.warning(
                "Purge ausgesetzt: %s. %s Clients im Cache bleiben unangetastet",
                "noch kein erfolgreicher Poll"
                if gap is None
                else f"letzter erfolgreicher Poll vor {gap / 3600:.1f} Stunden",
                len(self._client_cache),
            )
            return result

        dev_reg = dr.async_get(self.hass)
        ent_reg = er.async_get(self.hass)
        entries = er.async_entries_for_config_entry(ent_reg, self.entry.entry_id)

        excluded = get_excluded_macs(self.entry)
        threshold = purge_days * 86400
        stale: list[tuple[str, float]] = []

        for mac, data in list(self._client_cache.items()):
            if mac in excluded:
                result.protected += 1
                continue

            seen = as_epoch_seconds(data.get(FIELD_SEEN_AT))
            if seen is None:
                # Darf nach _normalise_cache nicht vorkommen. Defensiv
                # nachziehen statt löschen.
                if not dry_run:
                    data[FIELD_SEEN_AT] = now
                _LOGGER.warning(
                    "Client %s ohne %s, Zeitstempel neu gesetzt", mac, FIELD_SEEN_AT
                )
                continue

            if reference - seen >= threshold:
                stale.append((mac, seen))

        for mac, seen in stale:
            client_entries = self._entity_entries_for_mac(entries, mac)
            client = PurgedClient(
                mac=mac,
                name=self._known_names.get(mac)
                or preferred_client_name(self._client_cache.get(mac, {}), mac),
                seen_at=seen,
                age_seconds=reference - seen,
                entities=len(client_entries),
            )
            result.clients.append(client)
            result.removed_entities += client.entities

            _LOGGER.info(
                "Purge %s Client %s (%s), %.1f Tage nicht gesehen, %s Entitäten",
                "ermittelt" if dry_run else "entfernt",
                client.name,
                mac,
                client.age_days,
                client.entities,
            )

            device = get_client_device(dev_reg, self.entry.entry_id, mac)

            if dry_run:
                if device is not None:
                    result.removed_devices += self._detach_client_device(
                        dev_reg, device, dry_run=True
                    )
                continue

            _, removed_devices = self._remove_client_records(
                mac, dev_reg, ent_reg, entries
            )
            result.removed_devices += removed_devices

        if stale and not dry_run:
            self._schedule_save()

        result.orphan_devices = self._purge_orphan_devices(
            dev_reg, ent_reg, dry_run, excluded
        )
        result.removed_devices += result.orphan_devices

        if result.changed:
            _LOGGER.info(
                "Purge abgeschlossen%s: %s Clients (>%s Tage nicht gesehen), "
                "%s Entitäten, %s Geräte (davon %s leere Geräte)",
                " (Testlauf)" if dry_run else "",
                result.removed_clients,
                purge_days,
                result.removed_entities,
                result.removed_devices,
                result.orphan_devices,
            )
            if result.protected:
                _LOGGER.info(
                    "Purge: %s Clients sind vom Entfernen ausgenommen",
                    result.protected,
                )
        else:
            _LOGGER.debug(
                "Purge abgeschlossen%s: nichts zu entfernen (%s Clients im Cache, "
                "Schwelle %s Tage)",
                " (Testlauf)" if dry_run else "",
                result.cache_size,
                purge_days,
            )

        return result

    @callback
    def _remove_client_records(
        self,
        mac: str,
        dev_reg: dr.DeviceRegistry,
        ent_reg: er.EntityRegistry,
        entries: list[er.RegistryEntry],
    ) -> tuple[int, int]:
        """
        Entfernt Entitäten, Gerät und Cache-Eintrag eines Clients.

        Gemeinsame Grundlage für den Purge-Lauf und das Entfernen von Hand.
        Gibt die Zahl entfernter Entitäten und Geräte zurück.
        """
        client_entries = self._entity_entries_for_mac(entries, mac)
        # Zuerst die Langzeitstatistiken (Ping-Sensoren), sonst bleiben sie als
        # "verwaist" in der Datenbank.
        statistics_cleanup.async_clear_statistics(
            self.hass, (ent.entity_id for ent in client_entries if ent.domain == "sensor")
        )
        for ent in client_entries:
            ent_reg.async_remove(ent.entity_id)

        removed_devices = 0
        device = get_client_device(dev_reg, self.entry.entry_id, mac)
        if device is not None:
            removed_devices = self._detach_client_device(dev_reg, device)

        self._client_cache.pop(mac, None)
        self._known_names.pop(mac, None)
        self.panel_stats_cache.pop(mac, None)
        # Die Verknüpfung gehört zum Client: wird er gelöscht, geht sie mit.
        # Ein später neu angelegter Client wird bewusst nicht automatisch
        # wieder verknüpft.
        self._device_links.pop(mac, None)
        self._reported.pop(mac, None)
        if self._avail.pop(mac, None) is not None:
            self._schedule_avail_save()

        # Auch aus dem aktuellen Snapshot entfernen, sonst könnte die MAC vor
        # dem nächsten Poll erneut angelegt werden.
        if self.data:
            self.data.pop(mac, None)

        self._notify_removed(mac)
        return len(client_entries), removed_devices

    @callback
    def remove_client_now(self, mac: str) -> tuple[int, int] | None:
        """
        Entfernt einen Client sofort, ohne Rücksicht auf purge_days.

        Für die Meldungsaktion "Jetzt entfernen" und den gleichnamigen Service
        gedacht. Die Ausnahmeliste wird bewusst übergangen: Der Befehl kommt
        direkt vom Nutzer und ist eindeutiger als eine frühere Einstellung.
        Ist der Client noch online, legt ihn der nächste Poll wieder an und
        meldet ihn regulär als neu - er ist aus Sicht des Caches dann auch
        neu.

        Gibt None zurück, wenn zu der MAC nichts bekannt ist.
        """
        mac_l = mac.lower()
        dev_reg = dr.async_get(self.hass)
        ent_reg = er.async_get(self.hass)
        entries = er.async_entries_for_config_entry(ent_reg, self.entry.entry_id)

        known = (
            mac_l in self._client_cache
            or get_client_device(dev_reg, self.entry.entry_id, mac_l) is not None
            or bool(self._entity_entries_for_mac(entries, mac_l))
        )
        if not known:
            return None

        name = self._known_names.get(mac_l) or preferred_client_name(
            self._client_cache.get(mac_l, {}), mac_l
        )

        removed = self._remove_client_records(mac_l, dev_reg, ent_reg, entries)
        self._schedule_save()

        _LOGGER.info(
            "Client %s (%s) von Hand entfernt: %s Entitäten, %s Geräte",
            name,
            mac_l,
            removed[0],
            removed[1],
        )
        return removed

    def _entity_entries_for_mac(
        self, entries: list[er.RegistryEntry], mac: str
    ) -> list[er.RegistryEntry]:
        mac_l = mac.lower()
        prefix = f"{DOMAIN}.{self.entry.entry_id}."
        return [
            ent
            for ent in entries
            if ent.unique_id
            and ent.unique_id.startswith(prefix)
            and ent.unique_id.endswith(f".{mac_l}")
        ]

    @callback
    def _detach_client_device(
        self, dev_reg: dr.DeviceRegistry, device: dr.DeviceEntry, dry_run: bool = False
    ) -> int:
        """
        Löst das Gerät eines Clients von diesem Hub und gibt 1 zurück, wenn
        es dabei ganz entfernt wurde.

        Vor Home Assistant 2026.8 sind Device-Identifier global: sehen zwei
        Hubs dieselbe MAC, teilen sie sich ein Gerät mit beiden Config
        Entries. async_remove_device löschte dann auch Gerät und Entitäten
        des anderen Hubs. Deshalb wird dort nur dieser Entry abgehängt; HA
        entfernt das Gerät selbst, sobald kein Entry mehr daran hängt.
        Ab 2026.8 gehört jedes Gerät genau einem Entry, dort bleibt der
        direkte Aufruf (remove_config_entry_id meldet dort eine Deprecation).
        Mit dry_run wird nur gezählt (Testlauf des Purge).
        """
        if _HAS_DEVICE_BY_IDENTIFIER:
            if not dry_run:
                dev_reg.async_remove_device(device.id)
            return 1
        entry_id = self.entry.entry_id
        entry_ids = device_entry_ids(device)
        if entry_id not in entry_ids:
            return 0
        if entry_ids == {entry_id}:
            if not dry_run:
                dev_reg.async_remove_device(device.id)
            return 1
        if not dry_run:
            dev_reg.async_update_device(device.id, remove_config_entry_id=entry_id)
        return 0

    def _purge_orphan_devices(
        self,
        dev_reg: dr.DeviceRegistry,
        ent_reg: er.EntityRegistry,
        dry_run: bool = False,
        excluded: set[str] | None = None,
    ) -> int:
        """
        Entfernt Geräte dieser Integration, die keine Entities mehr haben.

        er.async_entries_for_device liefert Entities aller Integrationen, ein
        mit einer anderen Integration verschmolzenes Gerät ist also geschützt.
        Ausgenommene MACs bleiben ebenfalls stehen, auch wenn ihre Entities
        ausserhalb der Integration entfernt wurden.
        """
        protected = excluded or set()
        removed = 0

        for device in list(
            dr.async_entries_for_config_entry(dev_reg, self.entry.entry_id)
        ):
            domain_macs = [
                identifier[1]
                for identifier in (device.identifiers or set())
                if len(identifier) == 2 and identifier[0] == DOMAIN
            ]
            if not domain_macs:
                continue

            if any(str(mac).lower() in protected for mac in domain_macs):
                continue

            if er.async_entries_for_device(
                ent_reg, device.id, include_disabled_entities=True
            ):
                continue

            _LOGGER.info(
                "Purge %s leeres Gerät %s (%s)",
                "ermittelt:" if dry_run else "entfernt",
                device.id,
                domain_macs,
            )
            if not dry_run:
                dev_reg.async_remove_device(device.id)
            removed += 1

        return removed

    # -- Teardown -----------------------------------------------------------

    async def async_close(self) -> None:
        """Finaler, nicht entprellter Save. Die Session ist geteilt und bleibt."""
        await self.async_save_now()
