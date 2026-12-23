"""Ping-Messung mit echtem Home Assistant: Runden, die über das Entladen hinaus laufen."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import patch

import icmplib
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.unifi_dynamic.const import DOMAIN

from .conftest import HOST

MAC = "aa:bb:cc:00:12:34"
CLIENT = {"mac": MAC, "name": "Laptop", "ip": "192.0.2.10", "is_wired": True}


class _Host:
    """Antwort von icmplib.async_multiping für eine Adresse."""

    def __init__(self, address: str) -> None:
        self.address = address
        self.rtts = [1.0, 2.0]
        self.packets_sent = 2
        self.packets_received = 2


def _mock(aioclient_mock) -> None:
    aioclient_mock.get(f"https://{HOST}/proxy/network/api/s/default/stat/sta", json={"data": [CLIENT]})
    aioclient_mock.get(f"https://{HOST}/proxy/network/api/s/default/stat/device", json={"data": []})


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOST,
        title=f"UniFi {HOST}",
        data={"host": HOST, "api_key": "KEY", "verify_ssl": False},
        options={"scan_interval": 30, "purge_days": 30, "ping_enabled": True, "ping_interval": 60},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _ping_ok(*_args, **_kwargs) -> None:
    """Rechteprüfung (async_ping auf 127.0.0.1) gelingt."""
    return None


async def test_first_round_after_unload_does_not_record(hass: HomeAssistant, aioclient_mock) -> None:
    """
    PERF-09/LOG-14: Die erste Runde läuft noch, während der Hub entladen
    wird. Danach darf die alte Instanz nichts mehr aufzeichnen und kein
    spätes Speichern auf dieselbe Datei planen.
    """
    _mock(aioclient_mock)
    gate = asyncio.Event()
    started = asyncio.Event()

    async def multiping(addresses, **_kwargs):
        started.set()
        await gate.wait()
        return [_Host(a) for a in addresses]

    with patch.object(icmplib, "async_ping", _ping_ok), patch.object(icmplib, "async_multiping", multiping):
        entry = await _setup(hass)
        monitor = hass.data[DOMAIN][entry.entry_id].ping
        await asyncio.wait_for(started.wait(), 2)
        assert monitor._running
        await hass.config_entries.async_unload(entry.entry_id)
        gate.set()
        await hass.async_block_till_done()
    assert not monitor._saver._pending
    assert not monitor._last


async def test_interval_round_after_unload_does_not_record(hass: HomeAssistant, aioclient_mock, freezer) -> None:
    """PERF-09/LOG-14: Gleiches für eine Runde aus dem Intervall-Zeitgeber."""
    _mock(aioclient_mock)
    gate = asyncio.Event()
    started = asyncio.Event()
    calls = 0

    async def multiping(addresses, **_kwargs):
        nonlocal calls
        calls += 1
        if calls > 1:
            started.set()
            await gate.wait()
        return [_Host(a) for a in addresses]

    with patch.object(icmplib, "async_ping", _ping_ok), patch.object(icmplib, "async_multiping", multiping):
        entry = await _setup(hass)
        monitor = hass.data[DOMAIN][entry.entry_id].ping
        # Erste Runde ist durch und hat aufgezeichnet.
        assert calls == 1 and MAC in monitor._last
        freezer.tick(timedelta(seconds=60))
        async_fire_time_changed(hass, dt_util.utcnow())
        await asyncio.wait_for(started.wait(), 2)
        await hass.config_entries.async_unload(entry.entry_id)
        # Das Entladen hat zuletzt gespeichert; die Werte der alten Runde
        # stehen noch im Speicher. Ab hier darf sich nichts mehr ändern.
        assert not monitor._saver._pending
        before = dict(monitor._last)
        gate.set()
        await hass.async_block_till_done()
    assert not monitor._saver._pending
    assert monitor._last == before
