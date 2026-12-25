"""Integration "UniFi Dynamic Clients"."""

from __future__ import annotations

import asyncio
import inspect
import logging

from datetime import time as dt_time
from pathlib import Path
import time
from time import monotonic
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import (
    Context,
    Event,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import Unauthorized, UnknownUser
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import (
    api_log,
    connection as conn_api,
    options_api,
    ping as ping_mod,
    signal_log,
    statistics_cleanup,
    update_check,
)
from .const import (
    AVAIL_STORE_SUFFIX,
    CACHE_STORE_SUFFIX,
    PING_STORE_SUFFIX,
    STORAGE_VERSION,
    ACTION_EXCLUDE,
    CONF_API_KEY,
    CONF_HOST,
    CONF_SITE_NAME,
    CONF_VERIFY_SSL,
    CONF_PING_ENTITIES,
    DEFAULT_VERIFY_SSL,
    PING_HOUR_SECONDS,
    PING_RANGES,
    PING_RECORDER_KEEP_DAYS,
    ATTR_DEVICE_ID,
    ATTR_DRY_RUN,
    ATTR_ENTRY_ID,
    ATTR_MAC,
    AVAIL_CONTROLLER,
    BRAND_DIR,
    CONF_NOTIFY_SERVICE,
    CONF_PURGE_EXCLUDE,
    CONF_PURGE_TIME,
    CONF_SCAN_INTERVAL,
    DATA_PANEL_REGISTERED,
    DATA_PUSH_IMAGE,
    DATA_WS_REGISTERED,
    DEFAULT_PURGE_TIME,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EVENT_NOTIFICATION_ACTION,
    NEW_CLIENT_WAIT_INTERVAL,
    NEW_CLIENT_WAIT_TIMEOUT,
    PANEL_DIR,
    PANEL_ELEMENT,
    PANEL_HTML_FILE,
    PANEL_ICON,
    PANEL_MODULE_URL,
    PANEL_PAGE_URL,
    PANEL_STATIC_URL_PATH,
    PANEL_TITLE,
    PANEL_URL_PATH,
    PURGE_STARTUP_DELAY,
    PUSH_IMAGE_FILE,
    PUSH_IMAGE_URL,
    SERVICE_PURGE_NOW,
    SERVICE_REMOVE_CLIENT,
    STATIC_URL_PATH,
    WS_TYPE_AVAILABILITY,
    WS_TYPE_EXCLUDE_CLIENT,
    WS_TYPE_GET_OPTIONS,
    WS_TYPE_LIST_HUBS,
    WS_TYPE_SET_CONNECTION,
    WS_TYPE_PING_HISTORY,
    WS_TYPE_SIGNAL_HISTORY,
    WS_TYPE_SET_PANEL,
    WS_TYPE_SET_OPTIONS,
    WS_TYPE_VERSION,
    WS_TYPE_LIST_CLIENTS,
    WS_TYPE_REMOVE_CLIENT,
    WS_TYPE_LINK_DEVICE,
    WS_TYPE_LIST_DEVICES,
    WS_TYPE_UNEXCLUDE_CLIENT,
)
from .coordinator import (
    OFFLINE_STATE_KEY,
    PurgeResult,
    UnifiDynamicCoordinator,
    client_slug,
    device_entry_ids,
    get_client_device,
    get_excluded_macs,
    normalize_mac_list,
    preferred_client_name,
)
from .notification import (
    MAC_HEX,
    async_send_controller_offline,
    async_send_controller_recovered,
    async_send_exclusion_notice,
    async_send_new_clients_report,
    async_send_purge_report,
    async_send_removal_notice,
    message_fields,
    missing_message_fields,
    parse_client_action,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]

# kind aus der unique_id -> Suffix in der entity_id
_KIND_SUFFIX = {
    "client_online": "online",
    "ip": "ip",
    "ssid": "ssid",
    "connection": "connection",
    "last_seen": "last_seen",
    "mac": "mac",
}


# ---------------------------------------------------------------------------
# Setup / Unload
# ---------------------------------------------------------------------------


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await _async_register_brand_path(hass)
    await _async_register_panel(hass)
    await update_check.async_load_panel_settings(hass)
    _async_register_websocket_commands(hass)

    coordinator = UnifiDynamicCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Cache laden, BEVOR die erste Abfrage läuft. Sonst verlieren gerade
    # offline Clients ihre zuletzt bekannten Werte und ihr _seen_at.
    _register_new_client_handler(hass, entry, coordinator)
    # Vor dem ersten Refresh: Schlägt schon der fehl, soll er mitgezählt
    # werden und eine spätere Störungsmeldung auslösen können.
    _register_contact_handler(hass, entry, coordinator)

    try:
        await coordinator.async_load_cache()
        await coordinator.async_config_entry_first_refresh()
    except BaseException:
        # Scheitert das Setup hier (etwa ConfigEntryNotReady), ruft Home
        # Assistant async_unload_entry nicht auf. Ohne Aufräumen bliebe der
        # Coordinator in hass.data, und Panel, WebSocket-Befehle und Dienste
        # arbeiteten mit einem nicht geladenen Hub weiter.
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise
    coordinator.ping = ping_mod.PingMonitor(hass, coordinator)

    # Migration vor dem Plattform-Setup, damit HA direkt die neuen IDs nutzt.
    _migrate_entity_ids(hass, entry, coordinator)

    # Ebenfalls vor dem Plattform-Setup, sonst würde die Entity erst angelegt
    # und gleich wieder entfernt.
    _cleanup_wireless_only_entities(hass, entry, coordinator)
    _cleanup_ping_entities(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _sync_device_names(hass, coordinator)

    # Nach dem Plattform-Setup: die Ping-Entitäten hören auf die Messung.
    await coordinator.ping.async_start()

    @callback
    def _handle_coordinator_update() -> None:
        _sync_device_names(hass, coordinator)

    entry.async_on_unload(coordinator.async_add_listener(_handle_coordinator_update))

    # Options-Änderungen wirksam machen. Ohne diesen Listener ruft Home
    # Assistant async_reload_entry NICHT auf; das Abfrageintervall und die
    # Purge-Zeit würden erst nach einem Neustart greifen. Nur diese beiden
    # Werte werden beim Setup eingefroren, alles andere liest der Code bei
    # jedem Lauf frisch aus dem Entry. Deshalb wird auch nur für sie neu
    # geladen: die Ausnahmeliste per Meldungsaktion zu ergänzen würde sonst
    # jedes Mal sämtliche Entitäten neu aufbauen.
    signature = _reload_signature(entry)

    async def _options_updated(
        _hass: HomeAssistant, updated: ConfigEntry
    ) -> None:
        nonlocal signature

        # Tägliche Prüfung ein-/ausgeschaltet: Meldung sofort nachführen.
        hass.async_create_task(update_check.async_refresh_issue(hass))

        current = _reload_signature(updated)
        if current == signature:
            _LOGGER.debug(
                "Options geändert, ohne Reload wirksam: %s", updated.options
            )
            return

        signature = current
        await hass.config_entries.async_reload(updated.entry_id)

    entry.async_on_unload(entry.add_update_listener(_options_updated))
    update_check.async_start_daily(hass)
    statistics_cleanup.async_schedule_orphan_cleanup(hass)

    _register_notification_action_handler(hass, entry, coordinator)

    async def _run_startup_purge(_now=None) -> None:
        # Beim Start nur melden, wenn tatsächlich etwas entfernt wurde. Sonst
        # gäbe es nach jedem Neustart eine Meldung.
        await _async_run_purge(hass, entry, report_empty=False)
        await _async_purge_ping_recorder(hass, entry)

    async def _run_daily_purge(_now=None) -> None:
        await _async_run_purge(hass, entry, report_empty=True)
        await _async_purge_ping_recorder(hass, entry)

    # Einmal verzögert nach dem Start: Plattform-Setup und Restore-States von
    # Home Assistant sind dann sicher durch.
    entry.async_on_unload(
        async_call_later(hass, PURGE_STARTUP_DELAY, _run_startup_purge)
    )

    # Danach täglich. Bewusst immer geplant; ob gepurged wird, entscheidet
    # purge_days innerhalb von async_purge_stale.
    purge_time = _purge_time(entry)
    _LOGGER.debug(
        "Täglicher Purge geplant für %s (lokale Zeit)", purge_time.strftime("%H:%M:%S")
    )
    entry.async_on_unload(
        async_track_time_change(
            hass,
            _run_daily_purge,
            hour=purge_time.hour,
            minute=purge_time.minute,
            second=purge_time.second,
        )
    )

    _async_register_services(hass)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).pop(
            entry.entry_id, None
        )
        if coordinator is not None:
            if coordinator.ping is not None:
                await coordinator.ping.async_stop()
            await coordinator.async_close()

        if not hass.data.get(DOMAIN):
            update_check.async_stop_daily(hass)
            statistics_cleanup.async_cancel_orphan_cleanup(hass)
            hass.services.async_remove(DOMAIN, SERVICE_PURGE_NOW)
            hass.services.async_remove(DOMAIN, SERVICE_REMOVE_CLIENT)

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """
    Hub wird entfernt: Langzeitstatistiken, Store-Dateien und mit dem
    letzten Hub auch das Panel entfernen.

    Läuft, bevor Home Assistant die Registry-Einträge löscht, die Entitäten
    sind hier also noch auffindbar.
    """
    statistics_cleanup.async_clear_entry_statistics(hass, entry.entry_id)
    hass.data.get(OFFLINE_STATE_KEY, {}).pop(entry.entry_id, None)

    # Die Dateien tragen die Entry-ID im Namen (seit 2.25.0 auch das
    # Fehlerprotokoll). Ein neu angelegter Hub
    # bekommt eine neue ID und läse sie nie wieder.
    for suffix in (
        CACHE_STORE_SUFFIX,
        AVAIL_STORE_SUFFIX,
        signal_log.STORE_SUFFIX,
        PING_STORE_SUFFIX,
        api_log.STORE_SUFFIX,
    ):
        store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}_{suffix}"
        )
        try:
            await store.async_remove()
        except OSError as err:
            _LOGGER.warning("Store %s konnte nicht gelöscht werden: %s", suffix, err)

    # Bewusst erst beim Entfernen, nicht beim Entladen: ein Reload des
    # einzigen Hubs (etwa nach einer Änderung in den Einstellungen) nähme
    # sonst das gerade offene Panel weg.
    others = [
        other
        for other in hass.config_entries.async_entries(DOMAIN)
        if other.entry_id != entry.entry_id
    ]
    if not others and hass.data.pop(DATA_PANEL_REGISTERED, None):
        try:
            frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)
        except Exception as err:  # noqa: BLE001 - Panel ist bestmöglich
            _LOGGER.debug("Panel konnte nicht entfernt werden: %s", err)


@callback
def _cleanup_ping_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """
    Ping-Entitäten gibt es für jeden Client, solange Ping eingeschaltet ist.
    Ist es aus, verschwinden sie aus der Registry, statt als "nicht
    verfügbar" liegen zu bleiben. Dazu die Auswahl aus 2.14.x/2.15.0
    (einzelne Clients) aus den Options entfernen: sie gilt nicht mehr.
    """
    if CONF_PING_ENTITIES in entry.options:
        options = dict(entry.options)
        options.pop(CONF_PING_ENTITIES)
        hass.config_entries.async_update_entry(entry, options=options)
    if ping_mod.ping_enabled(entry):
        return
    ent_reg = er.async_get(hass)
    prefixes = tuple(f"{DOMAIN}.{entry.entry_id}.{kind}." for kind in ping_mod.PING_ENTITY_KINDS)
    for reg_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if reg_entry.domain == "sensor" and str(reg_entry.unique_id).startswith(prefixes):
            statistics_cleanup.async_clear_statistics(hass, [reg_entry.entity_id])
            ent_reg.async_remove(reg_entry.entity_id)


async def _async_purge_ping_recorder(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """
    Recorder-Verlauf der Ping-Entitäten auf 30 Tage begrenzen.

    Unabhängig von purge_keep_days des Recorders: wer diesen länger stellt,
    soll durch die Ping-Werte nicht unnötig viele Daten ansammeln. Ist er
    kürzer, räumt der Recorder selbst früher auf und hier passiert nichts.
    Die Langzeitstatistik (Stundenwerte) bleibt unberührt.
    """
    if not ping_mod.ping_enabled(entry):
        return
    if not hass.services.has_service("recorder", "purge_entities"):
        return
    prefixes = tuple(f"{DOMAIN}.{entry.entry_id}.{kind}." for kind in ping_mod.PING_ENTITY_KINDS)
    entity_ids = [
        reg_entry.entity_id
        for reg_entry in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if reg_entry.domain == "sensor" and str(reg_entry.unique_id).startswith(prefixes)
    ]
    if not entity_ids:
        return
    try:
        await hass.services.async_call(
            "recorder",
            "purge_entities",
            {"entity_id": entity_ids, "keep_days": PING_RECORDER_KEEP_DAYS},
            blocking=False,
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Recorder-Bereinigung der Ping-Entitäten fehlgeschlagen: %s", err)


def _reload_signature(entry: ConfigEntry) -> tuple[int, str, bool, int]:
    """
    Die Options, die einen Reload erfordern.

    Abfrageintervall und Purge-Zeit werden beim Setup in den Coordinator bzw.
    in async_track_time_change übernommen und ändern sich sonst nicht mehr.
    Alle übrigen Options - Schwelle, Ausnahmeliste, Meldungsziel und -inhalt -
    werden bei jeder Verwendung frisch aus dem Entry gelesen und brauchen
    keinen Reload. Ebenfalls mit Reload: Ping ein/aus und das Ping-Intervall
    (Zeitplan der Messung). Ping-Entitäten gibt es für jeden Client, solange
    Ping eingeschaltet ist (sensor.py); eine eigene Auswahl gibt es nicht mehr.
    """
    raw = entry.options.get(
        CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )
    try:
        scan_interval = int(raw)
    except (TypeError, ValueError):
        scan_interval = DEFAULT_SCAN_INTERVAL

    return (
        scan_interval,
        _purge_time(entry).isoformat(),
        ping_mod.ping_enabled(entry),
        ping_mod.ping_interval(entry),
    )


@callback
def _register_notification_action_handler(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: UnifiDynamicCoordinator
) -> None:
    """
    Nimmt die Tastendrücke "Nie entfernen" und "Jetzt entfernen" aus einer
    Push-Meldung entgegen.

    Der Event-Bus ist global: es kommen auch Aktionen anderer Integrationen
    und anderer UniFi-Hosts an. Gefiltert wird deshalb über den Aktions-Key,
    der die Entry-ID mitführt.
    """
    lock = asyncio.Lock()

    async def _handle(event: Event) -> None:
        parsed = parse_client_action(str(event.data.get("action") or ""))
        if parsed is None:
            return

        kind, entry_id, mac = parsed
        if entry_id != entry.entry_id:
            return

        # Bestätigt im Log, dass die Aktion überhaupt ankommt. Ohne diese
        # Zeile liesse sich ein Tastendruck, der gar nicht erst bei Home
        # Assistant eintrifft (App/Telefon-Seite), nicht von einem Fehler
        # hier im Code unterscheiden.
        _LOGGER.debug("Meldungsaktion %s für %s empfangen", kind, mac)

        # Die Companion-App feuert das Event im Namen des Benutzers, dem sie
        # gehört; über ihren Webhook kann jede registrierte App beliebige
        # Events feuern. Wie Dienste und Panel nur für Administratoren.
        try:
            await _async_require_admin(hass, event.context)
        except (Unauthorized, UnknownUser):
            _LOGGER.warning(
                "Meldungsaktion %s für %s abgelehnt: Benutzer ist kein "
                "Administrator",
                kind,
                mac,
            )
            return

        try:
            # Name vor dem Entfernen bestimmen, danach ist er aus dem Cache
            # weg. Bewusst innerhalb des try: ein Fehler beim Entfernen
            # selbst darf nicht stillschweigend ohne jede Rückmeldung und
            # ohne Logeintrag verschwinden, wie es vorher der Fall war, weil
            # dieser Teil ausserhalb der Fehlerbehandlung lag.
            name = preferred_client_name(coordinator.client_data(mac), mac)

            # Serialisiert, damit zwei schnell hintereinander getippte
            # Buttons nicht beide vom selben Ausgangsstand lesen und einer
            # davon verloren geht.
            async with lock:
                if kind == ACTION_EXCLUDE:
                    changed = _exclude_mac(hass, entry, mac)
                else:
                    changed = coordinator.remove_client_now(mac) is not None

            if kind == ACTION_EXCLUDE:
                if changed:
                    _LOGGER.info(
                        "Client %s (%s) per Meldungsaktion vom Entfernen "
                        "ausgenommen",
                        name,
                        mac,
                    )
                else:
                    _LOGGER.debug(
                        "Client %s (%s) stand bereits auf der Ausnahmeliste",
                        name,
                        mac,
                    )
                # Auch beim zweiten Tippen bestätigen: der Zustand stimmt dann
                # ja bereits.
                await async_send_exclusion_notice(hass, entry, mac, name)
            else:
                await async_send_removal_notice(
                    hass, entry, mac, name, removed=changed
                )
        except Exception:  # Meldungsaktion darf den Event-Bus nie kippen
            _LOGGER.exception(
                "Meldungsaktion %s für %s (Entry %s) fehlgeschlagen",
                kind,
                mac,
                entry_id,
            )

    entry.async_on_unload(
        hass.bus.async_listen(EVENT_NOTIFICATION_ACTION, _handle)
    )


@callback
def _register_contact_handler(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: UnifiDynamicCoordinator
) -> None:
    """
    Meldet Ausfall und Rückkehr des Controllers.

    Der Coordinator entscheidet anhand der fehlgeschlagenen Abfragen, wann ein
    Zustandswechsel vorliegt, und ruft hier genau einmal je Wechsel an. Damit
    hängt die Meldung direkt am Abfragezyklus: Die Störung kommt beim
    Erreichen der eingestellten Zahl an Fehlversuchen, die Entwarnung mit der
    ersten geglückten Abfrage.
    """

    async def _handle(offline: bool, seconds: float | None, failures: int) -> None:
        try:
            if offline:
                await async_send_controller_offline(
                    hass, entry, coordinator.host, seconds, failures
                )
            else:
                await async_send_controller_recovered(
                    hass, entry, coordinator.host, seconds
                )
        except Exception:  # Meldung darf den Abfragezyklus nie kippen
            _LOGGER.exception(
                "Meldung zur Controller-Erreichbarkeit fehlgeschlagen"
            )

    coordinator.async_set_contact_callback(_handle)
    entry.async_on_unload(lambda: coordinator.async_set_contact_callback(None))


@callback
def _exclude_mac(hass: HomeAssistant, entry: ConfigEntry, mac: str) -> bool:
    """
    Ergänzt die MAC in der Ausnahmeliste der Options.

    Bewusst dieselbe Liste wie im Optionsdialog, nicht ein zweiter Speicher:
    So bleibt der Eintrag dort sichtbar und lässt sich auch wieder entfernen.
    Gibt False zurück, wenn die MAC schon drinstand.
    """
    current = normalize_mac_list(entry.options.get(CONF_PURGE_EXCLUDE))

    if mac in current:
        return False

    hass.config_entries.async_update_entry(
        entry,
        options={**entry.options, CONF_PURGE_EXCLUDE: [*current, mac]},
    )
    return True


@callback
def _unexclude_mac(hass: HomeAssistant, entry: ConfigEntry, mac: str) -> bool:
    """
    Entfernt die MAC wieder aus der Ausnahmeliste der Options.

    Gegenstück zu _exclude_mac, dieselbe Liste. Gibt False zurück, wenn die
    MAC gar nicht drinstand.
    """
    current = normalize_mac_list(entry.options.get(CONF_PURGE_EXCLUDE))

    if mac not in current:
        return False

    hass.config_entries.async_update_entry(
        entry,
        options={
            **entry.options,
            CONF_PURGE_EXCLUDE: [item for item in current if item != mac],
        },
    )
    return True


@callback
def _register_new_client_handler(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: UnifiDynamicCoordinator
) -> None:
    """
    Hängt die Meldung über erstmals gesehene Clients an den Coordinator.

    Wird bewusst vor dem ersten Refresh registriert, damit auch Clients gemeldet
    werden, die während einer HA-Auszeit dazugekommen sind.
    """

    async def _send(clients: list[tuple[str, dict]]) -> None:
        try:
            await async_send_new_clients_report(hass, entry, clients)
        except Exception:
            _LOGGER.exception("Meldung über neue Clients fehlgeschlagen")

    async def _send_when_started(clients: list[tuple[str, dict]]) -> None:
        if hass.is_running:
            await _send(clients)
            return

        # Während des HA-Starts ist der Notify-Service oft noch nicht
        # registriert. Die Meldung wartet dann bis zum fertigen Start.
        async def _after_start(_event: Event) -> None:
            await _send(clients)

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _after_start)

    def _incomplete(
        clients: list[tuple[str, dict]]
    ) -> dict[str, list[str]]:
        """
        MAC -> noch fehlende Angaben, nur für unvollständige Clients.

        Neben den gewünschten Inhalten wird auch das Gerät abgewartet: Der
        Klick auf die Meldung soll auf dessen Seite führen, und die Registry
        kennt es erst, wenn die Plattformen die Entitäten angelegt haben.
        """
        fields = message_fields(entry)
        dev_reg = dr.async_get(hass)
        out: dict[str, list[str]] = {}

        for mac, data in clients:
            missing = missing_message_fields(mac, data, fields)
            if get_client_device(dev_reg, entry.entry_id, mac) is None:
                missing.append("device")
            if missing:
                out[mac] = missing

        return out

    def _refresh(clients: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
        return [
            (mac, coordinator.client_snapshot(mac) or snapshot)
            for mac, snapshot in clients
        ]

    async def _wait_then_send(clients: list[tuple[str, dict]]) -> None:
        """
        Meldung zurückhalten, bis alle gewünschten Angaben vorliegen.

        Die Werte stammen vom Controller, nicht von Home Assistant: Hostname
        und IP brauchen die DHCP-Lease, der AP-Name die Geräteliste. Die Gruppe
        wartet gemeinsam, damit die Sammelmeldung ab mehreren neuen Clients
        erhalten bleibt. Nach Ablauf der Grenze wird mit dem gesendet, was da
        ist; die Meldung fällt also nie aus.
        """
        deadline = monotonic() + NEW_CLIENT_WAIT_TIMEOUT

        while True:
            clients = _refresh(clients)
            incomplete = _incomplete(clients)

            if not incomplete:
                break

            if monotonic() >= deadline:
                _LOGGER.debug(
                    "Wartezeit von %s s abgelaufen, Meldung wird unvollständig "
                    "gesendet: %s",
                    NEW_CLIENT_WAIT_TIMEOUT,
                    incomplete,
                )
                break

            await asyncio.sleep(NEW_CLIENT_WAIT_INTERVAL)

        await _send_when_started(clients)

    async def _handle(clients: list[tuple[str, dict]]) -> None:
        incomplete = _incomplete(clients)

        if not incomplete:
            await _send_when_started(clients)
            return

        _LOGGER.debug(
            "Meldung über %s neue Client(s) wartet auf fehlende Angaben (%s), "
            "höchstens %s s",
            len(clients),
            incomplete,
            NEW_CLIENT_WAIT_TIMEOUT,
        )
        entry.async_create_background_task(
            hass,
            _wait_then_send(clients),
            f"{DOMAIN}_new_client_wait",
            eager_start=True,
        )

    coordinator.async_set_new_client_callback(_handle)
    entry.async_on_unload(lambda: coordinator.async_set_new_client_callback(None))


def _purge_time(entry: ConfigEntry) -> dt_time:
    """Konfigurierte tägliche Purge-Zeit, mit Fallback auf den Standard."""
    raw = entry.options.get(
        CONF_PURGE_TIME, entry.data.get(CONF_PURGE_TIME, DEFAULT_PURGE_TIME)
    )

    parsed = dt_util.parse_time(str(raw)) if raw else None
    if parsed is None:
        _LOGGER.warning(
            "Ungültige Purge-Zeit '%s', verwende %s", raw, DEFAULT_PURGE_TIME
        )
        parsed = dt_util.parse_time(DEFAULT_PURGE_TIME)

    return parsed


# ---------------------------------------------------------------------------
# Mitgeliefertes Bild für Push-Meldungen
# ---------------------------------------------------------------------------


async def _async_register_brand_path(hass: HomeAssistant) -> None:
    """
    Macht den Ordner brand/ unter STATIC_URL_PATH abrufbar.

    Statische Pfade werden ohne Authentifizierung ausgeliefert, genau wie
    /local/. Nur so kann die Companion-App das Bild laden. Läuft einmal pro
    Home-Assistant-Instanz, nicht pro Config-Entry.
    """
    if DATA_PUSH_IMAGE in hass.data:
        return

    brand_path = Path(__file__).parent / BRAND_DIR
    image_path = brand_path / PUSH_IMAGE_FILE

    exists = await hass.async_add_executor_job(image_path.is_file)
    if not exists:
        hass.data[DATA_PUSH_IMAGE] = None
        _LOGGER.debug(
            "%s nicht gefunden, Push-Meldungen werden ohne Bild gesendet",
            image_path,
        )
        return

    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL_PATH, str(brand_path), True)]
        )
    except Exception as err:  # noqa: BLE001 - Bild ist nur Kosmetik
        hass.data[DATA_PUSH_IMAGE] = None
        _LOGGER.warning(
            "Statischer Pfad %s konnte nicht registriert werden (%s), "
            "Push-Meldungen werden ohne Bild gesendet",
            STATIC_URL_PATH,
            err,
        )
        return

    hass.data[DATA_PUSH_IMAGE] = PUSH_IMAGE_URL
    _LOGGER.debug("Bild für Push-Meldungen bereitgestellt unter %s", PUSH_IMAGE_URL)


# ---------------------------------------------------------------------------
# Panel: Tabelle aller Clients im Menü
# ---------------------------------------------------------------------------


_PANEL_STATIC_REGISTERED = f"{DOMAIN}_panel_static_registered"


async def _async_register_panel(hass: HomeAssistant) -> None:
    """
    Registriert das Panel im Menü, einmal pro Home-Assistant-Instanz.

    Bei mehreren UniFi-Hosts (mehrere Config-Entries) erscheint trotzdem nur
    ein Menüeintrag; die Tabelle im Panel zeigt Clients aller Hosts, über
    den WebSocket-Befehl list_clients. Fehlschläge sind nicht fatal: ohne
    Panel funktioniert die Integration wie zuvor über Entitäten, Services
    und Push-Aktionen weiter.
    """
    if DATA_PANEL_REGISTERED in hass.data:
        return
    hass.data[DATA_PANEL_REGISTERED] = True

    panel_dir = Path(__file__).parent / PANEL_DIR
    html_path = panel_dir / PANEL_HTML_FILE

    exists = await hass.async_add_executor_job(html_path.is_file)
    if not exists:
        _LOGGER.warning("%s nicht gefunden, Panel wird nicht registriert", html_path)
        return

    own = handles_safe_area()
    # Der statische Pfad lässt sich nicht abmelden und kein zweites Mal
    # anmelden. Er bleibt deshalb auch, wenn das Panel mit dem letzten Hub
    # entfernt und später für einen neuen Hub wieder angemeldet wird.
    if _PANEL_STATIC_REGISTERED not in hass.data:
        try:
            await hass.http.async_register_static_paths(
                [StaticPathConfig(PANEL_STATIC_URL_PATH, str(panel_dir), True)]
            )
        except Exception as err:  # noqa: BLE001 - Panel ist optional, Setup darf nicht kippen
            _LOGGER.warning("Panel konnte nicht registriert werden: %s", err)
            return
        hass.data[_PANEL_STATIC_REGISTERED] = True

    # require_admin in beiden Fällen: konsistent mit den WebSocket-Befehlen,
    # die alle @websocket_api.require_admin tragen (löschen und Ausnahmeliste
    # sind destruktive Aktionen). Ohne dieses Flag sähe ein Nicht-Admin-
    # Nutzer das Panel im Menü, bekäme aber bei jedem Aufruf - auch nur zum
    # Anzeigen der Liste - einen Berechtigungsfehler.
    if own:
        # Eigenes Panel (seit 2.21.0, ab HA 2026.9): Ein iframe-Panel lässt
        # HA seit 2026.8 absichtlich über dem Home-Balken enden; mit
        # handle_safe_area reicht das Panel bis an den unteren Rand, hält die
        # Abstände selbst frei und zeichnet seinen Menüknopf selbst.
        # embed_iframe: das Panel läuft wie bisher in einem eigenen Dokument
        # (eigene Stile, eigenes Scrollen); HA schreibt die Abstände als
        # --safe-area-inset-* hinein und erzeugt das Element, sobald entry.js
        # geladen ist.
        try:
            await panel_custom.async_register_panel(
                hass,
                frontend_url_path=PANEL_URL_PATH,
                webcomponent_name=PANEL_ELEMENT,
                sidebar_title=PANEL_TITLE,
                sidebar_icon=PANEL_ICON,
                module_url=PANEL_MODULE_URL,
                embed_iframe=True,
                require_admin=True,
                handle_safe_area=True,
            )
        except Exception as err:  # noqa: BLE001 - dann das iframe-Panel
            # Seit 2.23.1: lehnt HA das eigene Panel ab (z.B. eine Version,
            # die handle_safe_area kennt, aber nicht mit embed_iframe), kommt
            # das iframe-Panel wie bis 2.20.x statt gar kein Menüeintrag.
            _LOGGER.warning(
                "Eigenes Panel nicht möglich (%s), nutze das iframe-Panel", err
            )
            own = False

    if not own:
        # HA vor 2026.9 (oder eigenes Panel abgelehnt): eingebautes iframe-
        # Panel wie bis 2.20.x. HA rendert darum herum seine eigene Kopfzeile
        # (hass-subpage) mit dem echten Menü-Button inkl. Mitteilungs-Punkt
        # und Safe-Area-Abstand, und das iframe füllt genau den Platz darunter.
        try:
            frontend.async_register_built_in_panel(
                hass,
                component_name="iframe",
                sidebar_title=PANEL_TITLE,
                sidebar_icon=PANEL_ICON,
                frontend_url_path=PANEL_URL_PATH,
                config={"url": PANEL_PAGE_URL},
                require_admin=True,
            )
        except Exception as err:  # noqa: BLE001 - Panel ist optional, Setup darf nicht kippen
            _LOGGER.warning("Panel konnte nicht registriert werden: %s", err)
            return

    _LOGGER.debug(
        "Panel unter /%s registriert (%s)",
        PANEL_URL_PATH,
        "eigenes Panel" if own else "iframe-Panel",
    )


def handles_safe_area() -> bool:
    """
    Kennt diese Version von HA eigene Panels, die die Abstände selbst
    freihalten (handle_safe_area, ab 2026.9)?

    Im Zweifel nein: dann das eingebaute iframe-Panel wie bis 2.20.x.
    """
    try:
        return "handle_safe_area" in inspect.signature(
            panel_custom.async_register_panel
        ).parameters
    except (TypeError, ValueError):
        return False


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_LIST_CLIENTS})
@websocket_api.require_admin
@callback
def _ws_list_clients(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Alle Clients aller Hosts für die Panel-Tabelle."""
    dev_reg = dr.async_get(hass)
    clients: list[dict[str, Any]] = []

    area_reg = ar.async_get(hass)

    for entry_id, coordinator in hass.data.get(DOMAIN, {}).items():
        excluded = get_excluded_macs(coordinator.entry)
        for row in coordinator.panel_clients():
            device = get_client_device(dev_reg, entry_id, row["mac"])
            linked = None
            linked_id = coordinator.linked_device_id(row["mac"])
            if linked_id:
                linked_device = dev_reg.async_get(linked_id)
                if linked_device is None or not _is_linkable(hass, linked_device):
                    # Verknüpftes Gerät wurde in HA gelöscht, oder es ist nicht
                    # (mehr) verknüpfbar - etwa eine Verknüpfung auf ein
                    # UniFi-Network-Gerät aus 2.2.0: Verknüpfung aufräumen
                    # statt einen toten oder unerwünschten Eintrag anzuzeigen.
                    coordinator.set_device_link(row["mac"], None)
                else:
                    linked = _device_summary(linked_device, area_reg)
            clients.append(
                {
                    **row,
                    "entry_id": entry_id,
                    "host": coordinator.host,
                    "excluded": row["mac"] in excluded,
                    "device_id": device.id if device is not None else None,
                    "linked_device": linked,
                    **_cached_rows(coordinator, row["mac"]),
                }
            )

    connection.send_result(msg["id"], {"clients": clients})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_REMOVE_CLIENT,
        vol.Required("entry_id"): str,
        vol.Required(ATTR_MAC): str,
    }
)
@websocket_api.require_admin
@callback
def _ws_remove_client(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Löscht einen Client sofort, derselbe Weg wie Meldungsaktion und Service."""
    coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).get(
        msg["entry_id"]
    )
    if coordinator is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return

    removed = coordinator.remove_client_now(msg[ATTR_MAC])
    connection.send_result(msg["id"], {"removed": removed is not None})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_EXCLUDE_CLIENT,
        vol.Required("entry_id"): str,
        vol.Required(ATTR_MAC): str,
    }
)
@websocket_api.require_admin
@callback
def _ws_exclude_client(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Setzt einen Client auf die Ausnahmeliste, derselbe Weg wie die Meldungsaktion."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return

    changed = _exclude_mac(hass, entry, str(msg[ATTR_MAC]).strip().lower())
    connection.send_result(msg["id"], {"changed": changed})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_UNEXCLUDE_CLIENT,
        vol.Required("entry_id"): str,
        vol.Required(ATTR_MAC): str,
    }
)
@websocket_api.require_admin
@callback
def _ws_unexclude_client(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Entfernt einen Client wieder von der Ausnahmeliste."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return

    changed = _unexclude_mac(hass, entry, str(msg[ATTR_MAC]).strip().lower())
    connection.send_result(msg["id"], {"changed": changed})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_AVAILABILITY,
        vol.Required("entry_id"): str,
        vol.Required(ATTR_MAC): str,
        vol.Required("start"): vol.Coerce(float),
    }
)
@websocket_api.require_admin
@callback
def _ws_availability(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Verfügbarkeitsprotokoll eines Clients ab start (Epoch-Sekunden)."""
    coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).get(
        msg["entry_id"]
    )
    if coordinator is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return
    connection.send_result(
        msg["id"], coordinator.availability(msg[ATTR_MAC], msg["start"])
    )


def _hub_summary(coordinator: UnifiDynamicCoordinator) -> dict[str, Any]:
    entry = coordinator.entry
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "host": coordinator.host,
        "clients": coordinator.client_count,
        "ping": coordinator.ping.status if coordinator.ping is not None else "disabled",
    }


def _cached_rows(coordinator: UnifiDynamicCoordinator, mac: str) -> dict[str, Any]:
    """
    Ping und Kachelwerte (letzte 24 Stunden) für list_clients.

    Neu gerechnet wird nur nach einer neuen Abfrage oder Ping-Runde: das
    Panel fragt alle 10 s, jedes offene Panel einzeln, und die Werte bauen
    pro Client die Historie neu auf. Zwischen zwei Abfragen verschiebt sich
    nur das gleitende 24-Stunden-Fenster um Sekunden.
    """
    monitor = coordinator.ping
    key = (
        coordinator.data_generation,
        monitor.generation if monitor is not None else None,
        monitor.status if monitor is not None else None,
    )
    cached = coordinator.panel_stats_cache.get(mac)
    if cached is None or cached[0] != key:
        cached = (key, _stats_row(coordinator, mac), _ping_row(coordinator, mac))
        coordinator.panel_stats_cache[mac] = cached
    return {"ping": cached[2], "stats": cached[1]}


def _stats_row(coordinator: UnifiDynamicCoordinator, mac: str) -> dict[str, Any]:
    """Verfügbarkeit und WLAN-Median der letzten 24 Stunden, ohne Verlauf."""
    signal = coordinator.signal.summary(mac, "24h")
    return {
        "avail": coordinator.availability_summary(mac, 86400),
        "signal": {"median": signal["median"]} if signal else None,
    }


def _ping_row(coordinator: UnifiDynamicCoordinator, mac: str) -> dict[str, Any] | None:
    """Kurzfassung für die Tabelle; None, solange Ping aus ist."""
    monitor = coordinator.ping
    if monitor is None or monitor.status != ping_mod.STATUS_OK:
        return None
    summary = monitor.summary(mac)
    return {
        "median": summary["median"] if summary else None,
        "loss": summary["loss"] if summary else None,
        "status": summary["status"] if summary else None,
    }


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_LIST_HUBS})
@websocket_api.require_admin
@callback
def _ws_list_hubs(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Alle eingerichteten Hubs für die Hub-Auswahl im Panel."""
    hubs = [_hub_summary(c) for c in hass.data.get(DOMAIN, {}).values()]
    hubs.sort(key=lambda h: str(h["title"]).lower())
    connection.send_result(msg["id"], {"hubs": hubs})


@websocket_api.websocket_command(
    {vol.Required("type"): WS_TYPE_GET_OPTIONS, vol.Required("entry_id"): str}
)
@websocket_api.require_admin
@callback
def _ws_get_options(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Einstellungen eines Hubs, dieselben Werte wie im Optionsdialog."""
    coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).get(
        msg["entry_id"]
    )
    if coordinator is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return
    values = options_api.current_values(coordinator.entry)
    connection.send_result(
        msg["id"],
        {
            "hub": _hub_summary(coordinator),
            "values": values,
            "notify_targets": options_api.notify_targets(
                hass, values[CONF_NOTIFY_SERVICE]
            ),
            "protected": options_api.protected_clients(
                hass, coordinator.entry, values[CONF_PURGE_EXCLUDE]
            ),
            # Für den Recorder-Verlauf; None, solange die Entität fehlt.
            "controller_entity_id": er.async_get(hass).async_get_entity_id(
                "binary_sensor",
                DOMAIN,
                f"{DOMAIN}.{coordinator.entry.entry_id}.{AVAIL_CONTROLLER}",
            ),
            # Verbindungsdaten ohne den API-Key selbst: nur ob einer hinterlegt ist.
            "connection": {
                "host": str(coordinator.entry.data.get(CONF_HOST, "")),
                # Site: interne Bezeichnung und Anzeigename ("default" bei
                # Hubs von vor 2.16.0).
                "site": coordinator.site,
                "site_name": str(coordinator.entry.data.get(CONF_SITE_NAME) or coordinator.site),
                "verify_ssl": bool(coordinator.entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)),
                "has_key": bool(coordinator.entry.data.get(CONF_API_KEY)),
                "status": (
                    "auth_failed"
                    if coordinator.auth_failed
                    else "offline" if coordinator.offline else "ok"
                ),
            },
            "limits": {
                "scan_interval": options_api.SCAN_INTERVAL_RANGE,
                "offline_after_failures": options_api.OFFLINE_AFTER_RANGE,
                "purge_days": options_api.PURGE_DAYS_RANGE,
                "ping_interval": ping_mod.PING_INTERVAL_RANGE,
            },
            "ping_status": coordinator.ping.status if coordinator.ping is not None else "disabled",
            # Gemeinsam für die ganze Instanz (Vorabversionen).
            "panel": update_check.panel_settings(hass),
            # Kachel "Controller-Verfügbarkeit" (letzte 24 Stunden).
            "controller_avail": coordinator.availability_summary(AVAIL_CONTROLLER, 86400),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_SET_OPTIONS,
        vol.Required("entry_id"): str,
        vol.Required("values"): dict,
    }
)
@websocket_api.require_admin
@callback
def _ws_set_options(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Speichert Einstellungen aus dem Panel in die Options des Hubs."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return
    before = _reload_signature(entry)
    try:
        changed = options_api.apply_values(hass, entry, msg["values"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    connection.send_result(
        msg["id"],
        {"changed": changed, "reload": changed and _reload_signature(entry) != before},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_PING_HISTORY,
        vol.Required("entry_id"): str,
        vol.Required("mac"): str,
        vol.Optional("range", default="24h"): vol.In(list(PING_RANGES)),
    }
)
@websocket_api.require_admin
@callback
def _ws_ping_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """
    Ping-Verlauf eines Clients: 24 Stunden in 5-Minuten-Blöcken, 7 und 30
    Tage in Stunden-Blöcken. Kennzahlen über denselben Zeitraum.
    """
    coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).get(
        msg["entry_id"]
    )
    if coordinator is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return
    monitor = coordinator.ping
    mac = msg["mac"].lower()
    status = monitor.status if monitor is not None else ping_mod.STATUS_DISABLED
    ok = status == ping_mod.STATUS_OK
    span = msg["range"]
    connection.send_result(
        msg["id"],
        {
            "status": status,
            "interval": ping_mod.ping_interval(coordinator.entry),
            "range": span,
            "span": PING_RANGES[span],
            "bucket": ping_mod.PING_BUCKET_SECONDS if span == "24h" else PING_HOUR_SECONDS,
            "buckets": monitor.history(mac, span) if ok else [],
            "summary": monitor.summary(mac, span) if ok else None,
            "last": monitor.last(mac) if ok else None,
            "now": time.time(),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_SIGNAL_HISTORY,
        vol.Required("entry_id"): str,
        vol.Required("mac"): str,
        vol.Optional("range", default="24h"): vol.In(list(PING_RANGES)),
    }
)
@websocket_api.require_admin
@callback
def _ws_signal_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """
    WLAN-Signalstärke eines Clients: 24 Stunden in 5-Minuten-Blöcken, 7 und 30
    Tage in Stunden-Blöcken, dazu Median, bester/schlechtester Wert und die
    Access Points mit ihrem Anteil.
    """
    coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).get(
        msg["entry_id"]
    )
    if coordinator is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return
    span = msg["range"]
    mac = msg["mac"].lower()
    summary = coordinator.signal.summary(mac, span)
    if summary:
        for ap in summary["aps"]:
            ap["name"] = coordinator.access_point_name(ap["ap_mac"]) or ap["ap_mac"]
    connection.send_result(
        msg["id"],
        {
            "range": span,
            "span": PING_RANGES[span],
            "bucket": ping_mod.PING_BUCKET_SECONDS if span == "24h" else PING_HOUR_SECONDS,
            "buckets": coordinator.signal.history(mac, span),
            "summary": summary,
            "now": time.time(),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_SET_CONNECTION,
        vol.Required("entry_id"): str,
        vol.Required("host"): str,
        vol.Optional("api_key"): str,
        vol.Required("verify_ssl"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _ws_set_connection(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """
    Neue Verbindungsdaten aus dem Panel: erst testen, dann speichern und neu
    laden. Bei einem Fehler bleibt alles unverändert.
    """
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return
    error = await conn_api.async_apply(
        hass, entry, msg["host"], msg.get("api_key"), msg["verify_ssl"]
    )
    connection.send_result(msg["id"], {"ok": error is None, "error": error})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_VERSION,
        vol.Optional("force", default=False): bool,
        vol.Optional("prerelease", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _ws_version(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """
    Installierte und neueste veröffentlichte Version (GitHub). Mit
    prerelease auch die neueste Vorabversion, sofern sie neuer ist als das
    stabile Release und die installierte Version.
    """
    installed = await update_check.async_installed_version(hass)
    release = await update_check.async_latest_release(hass, force=msg["force"])
    # Meldung unter "Reparaturen" gleich mitziehen (z.B. nach dem Update weg).
    await update_check.async_refresh_issue(hass, release)
    result: dict[str, Any] = {
        "installed": installed,
        **release,
        "prerelease": None,
        "prerelease_url": None,
        "panel": update_check.panel_settings(hass),
    }
    if msg["prerelease"]:
        pre = await update_check.async_latest_prerelease(hass, force=msg["force"])
        candidate = pre.get("prerelease")
        if (
            candidate
            and update_check.compare_versions(candidate, release.get("latest")) > 0
            and update_check.compare_versions(candidate, installed) > 0
        ):
            result["prerelease"] = candidate
            result["prerelease_url"] = pre.get("prerelease_url")
        if pre.get("error") and not result.get("error"):
            result["error"] = pre["error"]
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_SET_PANEL,
        vol.Optional("prerelease"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _ws_set_panel(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Gemeinsame Panel-Einstellungen der Instanz speichern (Vorabversionen)."""
    values = {k: msg[k] for k in ("prerelease",) if k in msg}
    connection.send_result(msg["id"], await update_check.async_set_panel_settings(hass, values))


def _is_own_device(device: dr.DeviceEntry) -> bool:
    """Gerät dieser Integration (ein UniFi-Client), nicht verknüpfbar."""
    return any(domain == DOMAIN for domain, *_ in device.identifiers)


# Integrationen, deren Geräte nicht verknüpfbar sind: diese hier und die
# offizielle UniFi-Network-Integration ("unifi"). Letztere legt für dieselben
# Clients eigene Geräte an (Device-Tracker) sowie Geräte für Access Points und
# Switches - als Verknüpfungsziel wären das nur Doppelungen desselben Clients.
NOT_LINKABLE_DOMAINS = frozenset({DOMAIN, "unifi"})


def _is_linkable(hass: HomeAssistant, device: dr.DeviceEntry) -> bool:
    """
    Darf dieses HA-Gerät mit einem Client verknüpft werden?

    Massgeblich sind die Config-Entries des Geräts: Gehört es ausschliesslich
    zu nicht verknüpfbaren Integrationen, fällt es weg. Teilt es sich ein
    Gerät mit einer anderen Integration (z.B. Shelly und UniFi Network am
    selben Registry-Eintrag), bleibt es wählbar - es ist dann das Shelly-
    Gerät. Ohne Config-Entry entscheiden die Identifier.
    """
    if _is_own_device(device):
        return False
    domains = set()
    for entry_id in device_entry_ids(device):
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is not None:
            domains.add(entry.domain)
    if not domains:
        domains = {domain for domain, *_ in device.identifiers}
    return not domains or not domains <= NOT_LINKABLE_DOMAINS


def _device_summary(device: dr.DeviceEntry, area_reg: ar.AreaRegistry) -> dict[str, Any]:
    """Anzeige-Daten eines HA-Geräts für Tabelle, Dialog und Auswahlliste."""
    area = area_reg.async_get_area(device.area_id) if device.area_id else None
    return {
        "id": device.id,
        "name": device.name_by_user or device.name or device.id,
        "area": area.name if area is not None else None,
        "manufacturer": device.manufacturer,
        "model": device.model,
        # Für den Vorschlag "passt zur MAC" im Panel; nur lesend genutzt.
        "macs": sorted(
            str(value).lower()
            for kind, value in device.connections
            if kind == dr.CONNECTION_NETWORK_MAC
        ),
    }


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_LIST_DEVICES})
@websocket_api.require_admin
@callback
def _ws_list_devices(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Alle verknüpfbaren HA-Geräte (siehe _is_linkable) für die Auswahl im Panel."""
    dev_reg = dr.async_get(hass)
    area_reg = ar.async_get(hass)
    devices = [
        _device_summary(device, area_reg)
        for device in dev_reg.devices.values()
        if _is_linkable(hass, device)
    ]
    devices.sort(key=lambda d: str(d["name"]).casefold())
    connection.send_result(msg["id"], {"devices": devices})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_LINK_DEVICE,
        vol.Required("entry_id"): str,
        vol.Required(ATTR_MAC): str,
        # None entfernt die Verknüpfung.
        vol.Required("device_id"): vol.Any(str, None),
    }
)
@websocket_api.require_admin
@callback
def _ws_link_device(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Verknüpft einen Client mit einem HA-Gerät oder hebt das auf."""
    coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).get(
        msg["entry_id"]
    )
    if coordinator is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Config-Entry")
        return

    device_id = msg["device_id"] or None
    if device_id is not None:
        device = dr.async_get(hass).async_get(device_id)
        if device is None:
            connection.send_error(msg["id"], "not_found", "Unbekanntes Gerät")
            return
        if not _is_linkable(hass, device):
            connection.send_error(
                msg["id"],
                "invalid",
                "Geräte dieser Integration und von UniFi Network sind nicht verknüpfbar",
            )
            return

    mac = str(msg[ATTR_MAC]).strip().lower()
    if not coordinator.client_snapshot(mac):
        connection.send_error(msg["id"], "not_found", "Unbekannter Client")
        return

    changed = coordinator.set_device_link(mac, device_id)
    connection.send_result(msg["id"], {"changed": changed})


@callback
def _async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Registriert die Panel-WebSocket-Befehle einmal pro Instanz."""
    if DATA_WS_REGISTERED in hass.data:
        return
    hass.data[DATA_WS_REGISTERED] = True

    websocket_api.async_register_command(hass, _ws_list_clients)
    websocket_api.async_register_command(hass, _ws_remove_client)
    websocket_api.async_register_command(hass, _ws_exclude_client)
    websocket_api.async_register_command(hass, _ws_unexclude_client)
    websocket_api.async_register_command(hass, _ws_list_devices)
    websocket_api.async_register_command(hass, _ws_link_device)
    websocket_api.async_register_command(hass, _ws_availability)
    websocket_api.async_register_command(hass, _ws_list_hubs)
    websocket_api.async_register_command(hass, _ws_get_options)
    websocket_api.async_register_command(hass, _ws_set_options)
    websocket_api.async_register_command(hass, _ws_set_connection)
    websocket_api.async_register_command(hass, _ws_ping_history)
    websocket_api.async_register_command(hass, _ws_signal_history)
    websocket_api.async_register_command(hass, _ws_version)
    websocket_api.async_register_command(hass, _ws_set_panel)


# ---------------------------------------------------------------------------
# Purge-Ausführung und Service
# ---------------------------------------------------------------------------


async def _async_run_purge(
    hass: HomeAssistant,
    entry: ConfigEntry,
    *,
    dry_run: bool = False,
    report_empty: bool = True,
) -> PurgeResult | None:
    """Führt den Purge aus und meldet das Ergebnis. Fehler bleiben lokal."""
    coordinator: UnifiDynamicCoordinator | None = hass.data.get(DOMAIN, {}).get(
        entry.entry_id
    )
    if coordinator is None:
        return None

    try:
        result = await coordinator.async_purge_stale(dry_run=dry_run)
    except Exception:
        _LOGGER.exception("Purge fehlgeschlagen (%s)", entry.title)
        return None

    try:
        await async_send_purge_report(hass, entry, result, report_empty=report_empty)
    except Exception:
        _LOGGER.exception("Purge-Benachrichtigung fehlgeschlagen (%s)", entry.title)

    return result


def _result_to_dict(entry: ConfigEntry, result: PurgeResult) -> dict:
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "dry_run": result.dry_run,
        "skipped": result.skipped,
        "purge_days": result.purge_days,
        "cache_size": result.cache_size,
        "removed_clients": result.removed_clients,
        "removed_entities": result.removed_entities,
        "removed_devices": result.removed_devices,
        "orphan_devices": result.orphan_devices,
        "protected": result.protected,
        "clients": [
            {
                "mac": client.mac,
                "name": client.name,
                "age_days": round(client.age_days, 1),
                "entities": client.entities,
            }
            for client in result.clients
        ],
    }


@callback
async def _async_require_admin(hass: HomeAssistant, context: Context) -> None:
    """
    Nur Administratoren dürfen Clients entfernen oder einen Purge auslösen.

    Panel und WebSocket-Befehle verlangen das schon (require_admin); über
    call_service konnte bisher jeder angemeldete Benutzer die Dienste
    aufrufen. Automationen und Skripte ohne Benutzerkontext (user_id None)
    laufen weiter. async_register_admin_service passt nicht: es gibt in
    Home Assistant 2024.12 keine Dienst-Antwort zurück.
    """
    if context.user_id is None:
        return
    user = await hass.auth.async_get_user(context.user_id)
    if user is None:
        raise UnknownUser(context=context, user_id=context.user_id)
    if not user.is_admin:
        raise Unauthorized(context=context, user_id=context.user_id)


def _async_register_services(hass: HomeAssistant) -> None:
    """Registriert die Services der Integration einmalig."""
    if hass.services.has_service(DOMAIN, SERVICE_PURGE_NOW):
        return

    async def _handle_purge_now(call: ServiceCall) -> ServiceResponse:
        await _async_require_admin(hass, call.context)
        dry_run = bool(call.data.get(ATTR_DRY_RUN, False))
        wanted = call.data.get(ATTR_ENTRY_ID)

        entry_ids = list(hass.data.get(DOMAIN, {}))
        if wanted:
            entry_ids = [eid for eid in entry_ids if eid == wanted]

        results = []
        for entry_id in entry_ids:
            entry = hass.config_entries.async_get_entry(entry_id)
            if entry is None:
                continue
            result = await _async_run_purge(
                hass, entry, dry_run=dry_run, report_empty=True
            )
            if result is not None:
                results.append(_result_to_dict(entry, result))

        return {"results": results}

    hass.services.async_register(
        DOMAIN,
        SERVICE_PURGE_NOW,
        _handle_purge_now,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_DRY_RUN, default=False): cv.boolean,
                vol.Optional(ATTR_ENTRY_ID): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    async def _handle_remove_client(call: ServiceCall) -> ServiceResponse:
        await _async_require_admin(hass, call.context)
        wanted_entry = call.data.get(ATTR_ENTRY_ID)
        targets: list[tuple[str | None, str]] = []

        for device_id in _as_list(call.data.get(ATTR_DEVICE_ID)):
            resolved = _mac_from_device(hass, str(device_id))
            if resolved is None:
                _LOGGER.warning(
                    "Gerät %s gehört nicht zu dieser Integration", device_id
                )
                continue
            targets.append(resolved)

        for raw in _as_list(call.data.get(ATTR_MAC)):
            mac = _normalize_mac(str(raw))
            if mac is None:
                _LOGGER.warning("Ungültige MAC-Adresse: %s", raw)
                continue
            targets.append((None, mac))

        results: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        for entry_id, mac in targets:
            # Ohne Entry-ID gilt der Aufruf für jeden Host, der die MAC kennt.
            # Dieselbe MAC kann in getrennten Netzen mehrfach vorkommen.
            candidates = (
                [entry_id]
                if entry_id
                else [wanted_entry]
                if wanted_entry
                else list(hass.data.get(DOMAIN, {}))
            )

            hit = False
            for candidate in candidates:
                coordinator = hass.data.get(DOMAIN, {}).get(candidate)
                if coordinator is None:
                    continue
                if (candidate, mac) in seen:
                    hit = True
                    continue

                name = preferred_client_name(coordinator.client_data(mac), mac)
                online = coordinator.is_client_online(mac)
                removed = coordinator.remove_client_now(mac)
                if removed is None:
                    continue

                seen.add((candidate, mac))
                hit = True
                results.append(
                    {
                        "entry_id": candidate,
                        "mac": mac,
                        "name": name,
                        "removed_entities": removed[0],
                        "removed_devices": removed[1],
                        # War der Client zuletzt online, legt ihn der nächste
                        # Abgleich wieder an - mit neuen Entity-IDs.
                        "was_online": bool(online),
                    }
                )

            if not hit:
                _LOGGER.info("Zu %s ist nichts bekannt, nichts entfernt", mac)
                results.append({"mac": mac, "removed": False, "reason": "unknown"})

        return {"results": results}

    hass.services.async_register(
        DOMAIN,
        SERVICE_REMOVE_CLIENT,
        _handle_remove_client,
        schema=vol.Schema(
            vol.All(
                {
                    vol.Optional(ATTR_DEVICE_ID): vol.Any(cv.string, [cv.string]),
                    vol.Optional(ATTR_MAC): vol.Any(cv.string, [cv.string]),
                    vol.Optional(ATTR_ENTRY_ID): cv.string,
                },
                cv.has_at_least_one_key(ATTR_DEVICE_ID, ATTR_MAC),
            )
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )


def _as_list(value: Any) -> list[Any]:
    """Einzelwert oder Liste einheitlich als Liste."""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _normalize_mac(raw: str) -> str | None:
    """
    Bringt eine MAC auf das intern genutzte Format aa:bb:cc:11:22:33.

    Akzeptiert Doppelpunkte, Bindestriche, Punkte und blanke Hexfolgen, damit
    ein aus einem Log oder aus der UniFi-Oberfläche kopierter Wert direkt
    funktioniert.
    """
    token = "".join(c for c in raw.strip().lower() if c not in ":-. ")
    if len(token) != 12:
        return None
    # int(token, 16) nähme auch "0x…", "+…" und "_" an.
    if not MAC_HEX.fullmatch(token):
        return None
    return ":".join(token[i : i + 2] for i in range(0, 12, 2))


@callback
def _mac_from_device(hass: HomeAssistant, device_id: str) -> tuple[str, str] | None:
    """
    Löst eine Geräteauswahl in (Entry-ID, MAC) auf.

    Geräte dieser Integration tragen die MAC als Identifier, siehe
    _sync_device_names. Fremde Geräte werden übersprungen.
    """
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None

    mac = next(
        (value for domain, value in device.identifiers if domain == DOMAIN), None
    )
    # Das Controller-Gerät ist kein Client.
    if mac is None or str(mac).startswith(f"{AVAIL_CONTROLLER}_"):
        return None

    entry_id = next(
        (eid for eid in device_entry_ids(device) if eid in hass.data.get(DOMAIN, {})),
        None,
    )
    if entry_id is None:
        return None

    return entry_id, mac.lower()


# ---------------------------------------------------------------------------
# Gerätenamen
# ---------------------------------------------------------------------------


@callback
def _sync_device_names(
    hass: HomeAssistant, coordinator: UnifiDynamicCoordinator
) -> None:
    """
    Zieht geänderte Client-Namen in die Device Registry nach.

    Geräte werden stabil über (DOMAIN, MAC) identifiziert. Manuell in HA
    gesetzte Namen (name_by_user) werden nie überschrieben.
    """
    dev_reg = dr.async_get(hass)

    for mac, data in (coordinator.data or {}).items():
        device = get_client_device(dev_reg, coordinator.entry.entry_id, mac)
        if device is None or device.name_by_user:
            continue

        desired_name = preferred_client_name(data, mac)
        if (device.name or "") != desired_name:
            _LOGGER.debug(
                "Aktualisiere Gerätenamen für %s: '%s' -> '%s'",
                mac,
                device.name,
                desired_name,
            )
            dev_reg.async_update_device(device.id, name=desired_name)


# ---------------------------------------------------------------------------
# Aufräumen
# ---------------------------------------------------------------------------


@callback
def _cleanup_wireless_only_entities(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: UnifiDynamicCoordinator
) -> None:
    """
    Entfernt WLAN-Entities von Clients, die nie im WLAN gesehen wurden.

    Diese Entities hätten dauerhaft den Zustand "Unbekannt". Ein einmal
    gesehenes Feld bleibt im Cache erhalten, ein Wechsel auf Kabel löst die
    Entfernung also nicht aus.
    """
    ent_reg = er.async_get(hass)
    removed = 0

    for kind, required_field in (("ssid", "essid"), ("access_point", "ap_mac")):
        for mac, data in (coordinator.data or {}).items():
            if (data or {}).get(required_field):
                continue

            entity_id = ent_reg.async_get_entity_id(
                Platform.SENSOR.value,
                DOMAIN,
                f"{DOMAIN}.{entry.entry_id}.{kind}.{mac}",
            )
            if entity_id:
                statistics_cleanup.async_clear_statistics(hass, [entity_id])
                ent_reg.async_remove(entity_id)
                removed += 1

    if removed:
        _LOGGER.info(
            "%s WLAN-Entities von reinen Kabel-Clients entfernt", removed
        )


# ---------------------------------------------------------------------------
# Einmalige Entity-ID-Migration
# ---------------------------------------------------------------------------


def _free_entity_id(ent_reg: er.EntityRegistry, domain: str, object_id: str) -> str:
    """Freie entity_id ohne async_generate_entity_id (versionsstabil)."""
    candidate = f"{domain}.{object_id}"
    if candidate not in ent_reg.entities:
        return candidate

    index = 2
    while True:
        candidate = f"{domain}.{object_id}_{index}"
        if candidate not in ent_reg.entities:
            return candidate
        index += 1


@callback
def _migrate_entity_ids(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: UnifiDynamicCoordinator
) -> None:
    """
    Benennt Altbestand um auf sensor.unifi_dynamic_<client>_<kind> bzw.
    binary_sensor.unifi_dynamic_<client>_online.

    Läuft genau einmal; das Flag liegt im Store, nicht in entry.options.
    """
    if coordinator.migration_done:
        return

    ent_reg = er.async_get(hass)
    prefix = f"{DOMAIN}.{entry.entry_id}."

    renamed = 0
    skipped = 0

    for existing in [
        e
        for e in ent_reg.entities.values()
        if e.config_entry_id == entry.entry_id and e.platform == DOMAIN
    ]:
        object_id = existing.entity_id.split(".", 1)[1]
        if object_id.startswith(f"{DOMAIN}_"):
            skipped += 1
            continue

        unique_id = existing.unique_id or ""
        if not unique_id.startswith(prefix):
            skipped += 1
            continue

        parts = unique_id.split(".")
        if len(parts) != 4:
            skipped += 1
            continue

        kind, mac = parts[2], parts[3]
        suffix = _KIND_SUFFIX.get(kind)
        if suffix is None:
            skipped += 1
            continue

        data = (coordinator.data or {}).get(mac, {}) or {}
        new_object_id = f"{DOMAIN}_{client_slug(data, mac)}_{suffix}"
        new_entity_id = _free_entity_id(ent_reg, existing.domain, new_object_id)

        if new_entity_id == existing.entity_id:
            skipped += 1
            continue

        try:
            ent_reg.async_update_entity(
                existing.entity_id, new_entity_id=new_entity_id
            )
            renamed += 1
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning(
                "Entity-ID-Rename fehlgeschlagen (%s -> %s): %s",
                existing.entity_id,
                new_entity_id,
                err,
            )
            skipped += 1

    if renamed:
        _LOGGER.info(
            "Entity-ID-Migration: %s umbenannt, %s übersprungen", renamed, skipped
        )

    coordinator.mark_migration_done()
