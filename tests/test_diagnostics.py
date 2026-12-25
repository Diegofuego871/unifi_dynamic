"""Diagnose-Export ohne Geheimnisse und personenbezogene Daten (Abnahme 7)."""

from __future__ import annotations

from datetime import timedelta
import json

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.unifi_dynamic.const import DOMAIN
from custom_components.unifi_dynamic.diagnostics import (
    async_get_config_entry_diagnostics,
)

HOST = "unifi.example.test"
KEY = "GEHEIM-KEY-1234"
MAC = "aa:bb:cc:00:12:34"
NAME = "Laptop Ferienhaus"
CLIENT = {"mac": MAC, "name": NAME, "hostname": "laptop-fh", "ip": "192.0.2.10", "is_wired": True}
STA = f"https://{HOST}/proxy/network/api/s/default/stat/sta"
DEV = f"https://{HOST}/proxy/network/api/s/default/stat/device"


async def test_diagnostics_hide_key_host_macs_ips_and_names(hass, aioclient_mock, freezer):
    aioclient_mock.get(STA, json={"data": [CLIENT]})
    aioclient_mock.get(DEV, json={"data": []})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOST,
        title="UniFi",
        data={"host": HOST, "api_key": KEY, "verify_ssl": False},
        options={"scan_interval": 15, "purge_days": 30, "offline_after_failures": 10},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Fehlertext des Controllers mit allem, was nicht hinaus darf
    leak = (
        f"Fehler bei {HOST} für {NAME} ({MAC}, AABBCC001234, laptop-fh) "
        f"von 192.0.2.10 und fe80::1:2:3 mit Key {KEY} um 05:54:12"
    )
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=500, text=leak)
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    diag = await async_get_config_entry_diagnostics(hass, entry)
    raw = json.dumps(diag, ensure_ascii=False)
    for secret in (KEY, HOST, MAC, "AABBCC001234", NAME, "laptop-fh", "192.0.2.10", "fe80::1:2:3"):
        assert secret.lower() not in raw.lower(), secret
    # Was zur Auswertung nötig ist, bleibt
    assert diag["version"]
    assert diag["entry"]["scan_interval"] == 15
    assert diag["entry"]["offline_after_failures"] == 10
    assert diag["state"]["failures_in_row"] == 1
    entries = diag["api_log"]["entries"]
    assert len(entries) == 2 and entries[0]["status"] == 500
    assert "05:54:12" in entries[0]["text"]
    sta = [h for h in diag["api_log"]["hours"] if h["endpoint"].endswith("stat/sta")]
    # Erstabfrage, dann zwei Versuche (Wiederholung nach HTTP 500)
    assert sum(h["requests"] for h in sta) == 3
    assert sum(h["errors"].get("http", 0) for h in sta) == 2
