"""
Mehrere Hubs, fehlgeschlagenes Setup und Reload während eines Ausfalls
(Befunde LOG-01, LOG-02, LOG-03 aus dem Review zu 2.23.1).
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.components import persistent_notification as pn
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.unifi_dynamic.const import DOMAIN

MAC = "aa:bb:cc:00:12:34"
GITHUB_LATEST = "https://api.github.com/repos/Diegofuego871/unifi_dynamic/releases/latest"
CLIENT = {"mac": MAC, "name": "Laptop", "ip": "192.0.2.10", "is_wired": True}


def _mock(aioclient_mock, host, clients, status=200):
    aioclient_mock.get(
        f"https://{host}/proxy/network/api/s/default/stat/sta",
        json={"data": clients},
        status=status,
    )
    aioclient_mock.get(
        f"https://{host}/proxy/network/api/s/default/stat/device", json={"data": []}
    )


async def _setup(hass, host, **opts):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=host,
        title=f"UniFi {host}",
        data={"host": host, "api_key": "KEY", "verify_ssl": False},
        options={"scan_interval": 30, "purge_days": 30, **opts},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _client_entities(hass, entry_id):
    ent_reg = er.async_get(hass)
    return [
        e
        for e in er.async_entries_for_config_entry(ent_reg, entry_id)
        if e.unique_id.endswith(MAC)
    ]


async def test_remove_on_hub_a_keeps_hub_b(hass, aioclient_mock):
    """LOG-01: Entfernen auf Hub A lässt Gerät und Entitäten von Hub B stehen."""
    _mock(aioclient_mock, "10.0.0.1", [CLIENT])
    _mock(aioclient_mock, "10.0.0.2", [CLIENT])
    a = await _setup(hass, "10.0.0.1")
    b = await _setup(hass, "10.0.0.2")
    before_b = _client_entities(hass, b.entry_id)
    assert before_b

    hass.data[DOMAIN][a.entry_id].remove_client_now(MAC)
    await hass.async_block_till_done()

    assert len(_client_entities(hass, b.entry_id)) == len(before_b)
    assert _client_entities(hass, a.entry_id) == []
    dev_reg = dr.async_get(hass)
    assert dr.async_entries_for_config_entry(dev_reg, b.entry_id)


async def test_remove_single_hub_still_removes_device(hass, aioclient_mock):
    """LOG-01: Mit nur einem Hub verschwindet das Gerät wie bisher."""
    _mock(aioclient_mock, "10.0.0.1", [CLIENT])
    a = await _setup(hass, "10.0.0.1")
    dev_reg = dr.async_get(hass)
    client_devices = [
        d
        for d in dr.async_entries_for_config_entry(dev_reg, a.entry_id)
        if (DOMAIN, MAC) in d.identifiers
    ]
    assert len(client_devices) == 1

    hass.data[DOMAIN][a.entry_id].remove_client_now(MAC)
    await hass.async_block_till_done()

    assert dev_reg.async_get(client_devices[0].id) is None
    assert _client_entities(hass, a.entry_id) == []


async def test_failed_setup_does_not_leave_coordinator(hass, aioclient_mock):
    """LOG-02: Ein fehlgeschlagenes Setup hinterlässt keinen Geister-Hub."""
    _mock(aioclient_mock, "10.0.0.1", [CLIENT])
    from custom_components.unifi_dynamic import coordinator as c

    with patch.object(
        c.UnifiDynamicCoordinator,
        "_async_update_data",
        side_effect=RuntimeError("boom"),
    ):
        entry = await _setup(hass, "10.0.0.1")
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.entry_id not in hass.data.get(DOMAIN, {})

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.entry_id not in hass.data.get(DOMAIN, {})


async def test_reload_during_outage_clears_offline_notification(
    hass, aioclient_mock, freezer
):
    """LOG-03: Nach einem Reload im Ausfall verschwindet die Offline-Meldung."""
    host = "10.0.0.1"
    _mock(aioclient_mock, host, [CLIENT])
    entry = await _setup(
        hass, host, offline_after_failures=2, persistent_controller_offline=True
    )
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        f"https://{host}/proxy/network/api/s/default/stat/sta", status=500, text="x"
    )
    for _ in range(3):
        freezer.tick(timedelta(seconds=30))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
    nid = f"{DOMAIN}_controller_{entry.entry_id}"
    assert nid in pn._async_get_or_create_notifications(hass)

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    aioclient_mock.clear_requests()
    _mock(aioclient_mock, host, [CLIENT])
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert nid not in pn._async_get_or_create_notifications(hass)


async def test_controller_outage_is_credited_to_purge_age(
    hass, aioclient_mock, freezer
):
    """LOG-05: Eine lange Controller-Ausfallzeit zählt nicht zum Purge-Alter."""
    host = "10.0.0.1"
    _mock(aioclient_mock, host, [CLIENT])
    entry = await _setup(hass, host)
    coordinator = hass.data[DOMAIN][entry.entry_id]
    seen_before = coordinator._client_cache[MAC]["_seen_at"]

    aioclient_mock.clear_requests()
    aioclient_mock.get(
        f"https://{host}/proxy/network/api/s/default/stat/sta", status=500, text="x"
    )
    # Der Zeitsprung löst auch die tägliche Update-Prüfung aus.
    aioclient_mock.get(GITHUB_LATEST, json={"tag_name": "v0.0.1"})
    freezer.tick(timedelta(days=20))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    # Controller zurück, der Client ist gerade nicht im Netz.
    aioclient_mock.clear_requests()
    _mock(aioclient_mock, host, [])
    aioclient_mock.get(GITHUB_LATEST, json={"tag_name": "v0.0.1"})
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    seen_after = coordinator._client_cache[MAC]["_seen_at"]
    # Die 20 Tage ohne Kontakt zum Controller sind gutgeschrieben, das
    # Alter des Clients beträgt nur die Zeit seit dem letzten Erfolg.
    assert seen_after - seen_before > 19 * 86400


async def test_long_scan_interval_without_failure_ages_normally(
    hass, aioclient_mock, freezer
):
    """LOG-05: Ohne Fehlversuch gibt es keine Gutschrift, auch bei 3600 s."""
    host = "10.0.0.1"
    _mock(aioclient_mock, host, [CLIENT])
    entry = await _setup(hass, host, scan_interval=3600)
    coordinator = hass.data[DOMAIN][entry.entry_id]
    seen_before = coordinator._client_cache[MAC]["_seen_at"]

    aioclient_mock.clear_requests()
    _mock(aioclient_mock, host, [])
    aioclient_mock.get(GITHUB_LATEST, json={"tag_name": "v0.0.1"})
    for _ in range(3):
        freezer.tick(timedelta(seconds=3630))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()

    assert coordinator._client_cache[MAC]["_seen_at"] == seen_before


async def test_phantom_cleanup_runs_only_once(hass, aioclient_mock, hass_storage):
    """
    LOG-06: Die Bereinigung der Scheinunterbrüche aus 2.11.2 läuft einmal.

    Ein echter Unterbruch von 5 Minuten, aufgezeichnet mit 30 s Intervall,
    darf nach einer Vergrösserung des Intervalls auf 600 s (Grenze 900 s)
    nicht verschwinden.
    """
    host = "10.0.0.1"
    _mock(aioclient_mock, host, [CLIENT])
    now = dt_util.utcnow().timestamp()
    events = [[now - 7200, 1], [now - 3600, 0], [now - 3300, 1]]
    hass_storage[f"{DOMAIN}_e1_availability"] = {
        "version": 1,
        "key": f"{DOMAIN}_e1_availability",
        "data": {"tick": now - 30, "clients": {MAC: events}, "phantom_cleaned": True},
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="e1",
        unique_id=host,
        title=f"UniFi {host}",
        data={"host": host, "api_key": "KEY", "verify_ssl": False},
        options={"scan_interval": 600, "purge_days": 30},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][entry.entry_id]
    states = [ev[1] for ev in coordinator._avail[MAC]]
    assert [now - 3600, 0] in coordinator._avail[MAC], states


async def test_phantom_cleanup_still_runs_for_old_data(hass, aioclient_mock, hass_storage):
    """LOG-06: Daten ohne Flag (vor 2.24.0) werden wie bisher einmal bereinigt."""
    host = "10.0.0.1"
    _mock(aioclient_mock, host, [CLIENT])
    now = dt_util.utcnow().timestamp()
    events = [[now - 7200, 1], [now - 3600, 0], [now - 3570, 1]]
    hass_storage[f"{DOMAIN}_e1_availability"] = {
        "version": 1,
        "key": f"{DOMAIN}_e1_availability",
        "data": {"tick": now - 30, "clients": {MAC: events}},
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="e1",
        unique_id=host,
        title=f"UniFi {host}",
        data={"host": host, "api_key": "KEY", "verify_ssl": False},
        options={"scan_interval": 30, "purge_days": 30},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert [now - 3600, 0] not in coordinator._avail[MAC]
    assert coordinator._avail_to_save()["phantom_cleaned"] is True


STORE_SUFFIXES = ("cache", "availability", "signal", "ping")


async def test_removing_hub_deletes_its_stores(hass, aioclient_mock, hass_storage):
    """LOG-08: Beim Entfernen eines Hubs verschwinden seine vier Store-Dateien."""
    _mock(aioclient_mock, "10.0.0.1", [CLIENT])
    entry = await _setup(hass, "10.0.0.1")
    for suffix in STORE_SUFFIXES:
        key = f"{DOMAIN}_{entry.entry_id}_{suffix}"
        hass_storage[key] = {"version": 1, "key": key, "data": {}}
    other_key = f"{DOMAIN}_other_cache"
    hass_storage[other_key] = {"version": 1, "key": other_key, "data": {}}

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    for suffix in STORE_SUFFIXES:
        assert f"{DOMAIN}_{entry.entry_id}_{suffix}" not in hass_storage
    assert other_key in hass_storage


async def test_panel_removed_with_last_hub_only(hass, aioclient_mock):
    """LOG-07: Das Panel verschwindet erst mit dem letzten Hub."""
    from custom_components.unifi_dynamic.const import DATA_PANEL_REGISTERED, PANEL_URL_PATH

    _mock(aioclient_mock, "10.0.0.1", [CLIENT])
    _mock(aioclient_mock, "10.0.0.2", [CLIENT])
    a = await _setup(hass, "10.0.0.1")
    b = await _setup(hass, "10.0.0.2")
    assert DATA_PANEL_REGISTERED in hass.data

    with patch(
        "custom_components.unifi_dynamic.frontend.async_remove_panel"
    ) as remove_panel:
        await hass.config_entries.async_remove(a.entry_id)
        await hass.async_block_till_done()
        remove_panel.assert_not_called()
        assert DATA_PANEL_REGISTERED in hass.data

        await hass.config_entries.async_remove(b.entry_id)
        await hass.async_block_till_done()
        remove_panel.assert_called_once()
        assert remove_panel.call_args.args[1] == PANEL_URL_PATH
    assert DATA_PANEL_REGISTERED not in hass.data
