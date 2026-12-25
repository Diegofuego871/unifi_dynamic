"""
Fehler beim Abfragen des Controllers: abgelehnter API-Key und Log-Menge
(Befunde LOG-04 und PERF-07 aus dem Review zu 2.23.1).
"""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components import persistent_notification as pn
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.unifi_dynamic.const import DOMAIN

HOST = "10.0.0.1"
MAC = "aa:bb:cc:00:12:34"
CLIENT = {"mac": MAC, "name": "Laptop", "ip": "192.0.2.10", "is_wired": True}
STA = f"https://{HOST}/proxy/network/api/s/default/stat/sta"
DEV = f"https://{HOST}/proxy/network/api/s/default/stat/device"


async def _setup(hass, aioclient_mock, **opts):
    aioclient_mock.get(STA, json={"data": [CLIENT]})
    aioclient_mock.get(DEV, json={"data": []})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOST,
        title="UniFi",
        data={"host": HOST, "api_key": "KEY", "verify_ssl": False},
        options={"scan_interval": 30, "purge_days": 30, **opts},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _polls(hass, freezer, count):
    for _ in range(count):
        freezer.tick(timedelta(seconds=30))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()


async def test_rejected_key_is_no_controller_outage(hass, aioclient_mock, freezer):
    """LOG-04: 401/403 startet die Neuanmeldung, meldet aber keinen Ausfall."""
    entry = await _setup(
        hass, aioclient_mock, offline_after_failures=2, persistent_controller_offline=True
    )
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=401, text="unauthorized")
    await _polls(hass, freezer, 4)

    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert coordinator.auth_failed
    assert not coordinator._offline
    nid = f"{DOMAIN}_controller_{entry.entry_id}"
    assert nid not in pn._async_get_or_create_notifications(hass)
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_repeated_failures_warn_once(hass, aioclient_mock, freezer, caplog):
    """
    PERF-07: Eine Warnung pro Störung, weitere Fehlversuche nur im Debug-Log.
    Seit 2.25.0 erst ab dem dritten Fehlversuch in Folge.
    """
    await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=500, text="boom")
    caplog.set_level(logging.WARNING, logger="custom_components.unifi_dynamic")
    caplog.clear()
    await _polls(hass, freezer, 4)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "UniFi API" in r.getMessage()]
    assert len(warnings) == 1

    # Nach einer erfolgreichen Abfrage warnt die nächste Störung wieder.
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, json={"data": [CLIENT]})
    aioclient_mock.get(DEV, json={"data": []})
    await _polls(hass, freezer, 1)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=500, text="boom")
    caplog.clear()
    await _polls(hass, freezer, 2)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "UniFi API" in r.getMessage()]
    assert len(warnings) == 0
    await _polls(hass, freezer, 1)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "UniFi API" in r.getMessage()]
    assert len(warnings) == 1
