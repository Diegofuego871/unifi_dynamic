"""
Config Entries eines Geräts ohne die in HA 2026.10 veraltete Eigenschaft
DeviceEntry.config_entries lesen (Befund OLD-02, Entfernung in 2027.10).
"""

from __future__ import annotations

import logging

from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.unifi_dynamic import _is_linkable, _mac_from_device
from custom_components.unifi_dynamic.const import DOMAIN


async def test_device_entry_access_without_deprecation(hass, caplog):
    other = MockConfigEntry(domain="shelly", title="Shelly")
    other.add_to_hass(hass)
    own = MockConfigEntry(domain=DOMAIN, title="UniFi")
    own.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    shelly = dev_reg.async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("shelly", "abc")}
    )
    client = dev_reg.async_get_or_create(
        config_entry_id=own.entry_id, identifiers={(DOMAIN, "aa:bb:cc:dd:ee:ff")}
    )
    hass.data.setdefault(DOMAIN, {})[own.entry_id] = object()

    caplog.set_level(logging.WARNING)
    assert _is_linkable(hass, shelly) is True
    assert _mac_from_device(hass, client.id) == (own.entry_id, "aa:bb:cc:dd:ee:ff")
    assert "DeviceEntry.config_entries" not in caplog.text
    hass.data[DOMAIN].pop(own.entry_id)
