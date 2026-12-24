"""
Admin-Pflicht für die Dienste purge_now und remove_client (Befund SEC-02)
und für die Meldungsaktionen (SEC-03).
"""

from __future__ import annotations

import pytest

from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.unifi_dynamic.const import DOMAIN

HOST = "10.0.0.1"
MAC = "aa:bb:cc:00:12:34"
CLIENT = {"mac": MAC, "name": "Laptop", "ip": "192.0.2.10", "is_wired": True}


async def _setup(hass, aioclient_mock):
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
    return entry


@pytest.mark.parametrize(
    ("service", "data"),
    [("purge_now", {"dry_run": True}), ("remove_client", {"mac": MAC})],
)
async def test_non_admin_is_refused(hass, aioclient_mock, hass_read_only_user, service, data):
    entry = await _setup(hass, aioclient_mock)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            service,
            data,
            blocking=True,
            return_response=True,
            context=Context(user_id=hass_read_only_user.id),
        )
    assert MAC in hass.data[DOMAIN][entry.entry_id]._client_cache


@pytest.mark.parametrize(
    ("service", "data"),
    [("purge_now", {"dry_run": True}), ("remove_client", {"mac": MAC})],
)
async def test_admin_and_automation_allowed(hass, aioclient_mock, hass_admin_user, service, data):
    await _setup(hass, aioclient_mock)
    for context in (Context(user_id=hass_admin_user.id), Context()):
        await hass.services.async_call(
            DOMAIN, service, data, blocking=True, return_response=True, context=context
        )


def _action(entry_id: str) -> dict:
    return {"action": f"UNIFI_DYNAMIC_PURGE|{entry_id}|{MAC.replace(':', '')}"}


async def test_notification_action_from_non_admin_is_ignored(
    hass, aioclient_mock, hass_read_only_user
):
    """SEC-03: Die Aktion "Jetzt entfernen" eines Nicht-Admins wirkt nicht."""
    entry = await _setup(hass, aioclient_mock)
    hass.bus.async_fire(
        "mobile_app_notification_action",
        _action(entry.entry_id),
        context=Context(user_id=hass_read_only_user.id),
    )
    await hass.async_block_till_done()
    assert MAC in hass.data[DOMAIN][entry.entry_id]._client_cache


async def test_notification_action_from_admin_works(hass, aioclient_mock, hass_admin_user):
    """SEC-03: Für Admins bleibt die Aktion wie bisher."""
    entry = await _setup(hass, aioclient_mock)
    hass.bus.async_fire(
        "mobile_app_notification_action",
        _action(entry.entry_id),
        context=Context(user_id=hass_admin_user.id),
    )
    await hass.async_block_till_done()
    assert MAC not in hass.data[DOMAIN][entry.entry_id]._client_cache
