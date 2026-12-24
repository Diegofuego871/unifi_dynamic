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


async def test_ping_entities_not_written_on_every_poll(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    """
    PERF-02: Die Ping-Entitäten schreiben nicht bei jedem Controller-Poll,
    sondern nur, wenn die Messung einen neuen Block abschliesst.
    """
    from homeassistant.helpers import entity_registry as er

    _mock(aioclient_mock)
    # Start kurz nach einer Blockgrenze, damit die Polls im selben Block liegen.
    now = dt_util.utcnow().timestamp()
    freezer.move_to(dt_util.utc_from_timestamp(now - (now % 300) + 300 + 5))

    async def multiping(addresses, **_kwargs):
        return [_Host(a) for a in addresses]

    with patch.object(icmplib, "async_ping", _ping_ok), patch.object(icmplib, "async_multiping", multiping):
        entry = await _setup(hass)
        ent_reg = er.async_get(hass)
        ids = [
            ent_reg.async_get_entity_id("sensor", DOMAIN, f"{DOMAIN}.{entry.entry_id}.{kind}.{MAC}")
            for kind in ("ping", "packet_loss")
        ]
        assert all(ids)
        writes: list[str] = []
        hass.bus.async_listen(
            "state_changed",
            lambda ev: writes.append(ev.data["entity_id"]) if ev.data["entity_id"] in ids else None,
        )
        # Vier Controller-Polls und zwei Ping-Runden innerhalb eines Blocks.
        for _ in range(4):
            freezer.tick(timedelta(seconds=30))
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done()
        assert writes == []

        # Nächster Block: jetzt schreiben beide Entitäten (Block geschlossen).
        freezer.tick(timedelta(seconds=300))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        freezer.tick(timedelta(seconds=60))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        assert sorted(set(writes)) == sorted(ids)
