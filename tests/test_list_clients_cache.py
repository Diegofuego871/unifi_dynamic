"""
Kennzahlen für list_clients nur nach neuen Daten neu berechnen (Befund
PERF-03): das Panel fragt alle 10 s, der Controller liefert alle 30 s.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.unifi_dynamic.const import DOMAIN

HOST = "10.0.0.1"
MAC = "aa:bb:cc:00:12:34"
CLIENT = {"mac": MAC, "name": "Laptop", "ip": "192.0.2.10", "is_wired": True}


async def test_stats_recomputed_only_after_new_data(
    hass, aioclient_mock, hass_ws_client, freezer
):
    aioclient_mock.get(
        f"https://{HOST}/proxy/network/api/s/default/stat/sta", json={"data": [CLIENT]}
    )
    aioclient_mock.get(
        f"https://{HOST}/proxy/network/api/s/default/stat/device", json={"data": []}
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOST,
        title="UniFi",
        data={"host": HOST, "api_key": "KEY", "verify_ssl": False},
        options={"scan_interval": 30, "purge_days": 30},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]
    client = await hass_ws_client(hass)

    async def list_clients(msg_id):
        await client.send_json({"id": msg_id, "type": f"{DOMAIN}/list_clients"})
        msg = await client.receive_json()
        assert msg["success"], msg
        return msg["result"]["clients"]

    real = coordinator.availability_summary
    with patch.object(coordinator, "availability_summary", side_effect=real) as spy:
        first = await list_clients(1)
        second = await list_clients(2)
        assert spy.call_count == 1
        assert first[0]["stats"] == second[0]["stats"]

        freezer.tick(timedelta(seconds=30))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        await list_clients(3)
        assert spy.call_count == 2
