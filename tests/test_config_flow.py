"""Einrichtung, Site-Auswahl und "Neu konfigurieren"."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.unifi_dynamic.const import DOMAIN

from .conftest import HOST, SITES_URL, sites_payload

USER_INPUT = {"host": f"https://{HOST}/", "api_key": "KEY", "verify_ssl": False, "scan_interval": 30, "purge_days": 30}


def _no_setup():
    return patch("custom_components.unifi_dynamic.async_setup_entry", return_value=True)


async def _start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})


async def test_single_site_creates_entry_without_site_step(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(SITES_URL, json=sites_payload(("default", "Default")))
    result = await _start(hass)
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"UniFi {HOST}"
    assert result["data"] == {"host": HOST, "api_key": "KEY", "verify_ssl": False}
    assert result["result"].unique_id == HOST


async def test_unreadable_sites_fall_back_to_default(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(SITES_URL, text="kein json")
    result = await _start(hass)
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "site" not in result["data"]


async def test_several_sites_ask_for_site(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(SITES_URL, json=sites_payload(("default", "Default"), ("x7k2", "Ferienhaus")))
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "site"
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"site": "x7k2"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"UniFi {HOST} · Ferienhaus"
    assert result["data"]["site"] == "x7k2"
    assert result["data"]["site_name"] == "Ferienhaus"
    assert result["result"].unique_id == f"{HOST}/x7k2"


async def test_same_host_other_site_allowed_same_site_aborts(hass: HomeAssistant, aioclient_mock) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=HOST, data={"host": HOST, "api_key": "K"}).add_to_hass(hass)
    aioclient_mock.get(SITES_URL, json=sites_payload(("default", "Default"), ("x7k2", "Ferienhaus")))

    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"site": "default"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"

    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"site": "x7k2"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_invalid_auth_shows_error(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(SITES_URL, status=401)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reconfigure_to_other_site(hass: HomeAssistant, aioclient_mock) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, title=f"UniFi {HOST}", data={"host": HOST, "api_key": "OLD", "verify_ssl": False}
    )
    entry.add_to_hass(hass)
    aioclient_mock.get(SITES_URL, json=sites_payload(("default", "Default"), ("x7k2", "Ferienhaus")))
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": HOST, "verify_ssl": False})
    assert result["step_id"] == "reconfigure_site"
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"site": "x7k2"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {"host": HOST, "api_key": "OLD", "verify_ssl": False, "site": "x7k2", "site_name": "Ferienhaus"}
    assert entry.unique_id == f"{HOST}/x7k2"
    assert entry.title == f"UniFi {HOST} · Ferienhaus"


async def test_reconfigure_back_to_default_drops_site(hass: HomeAssistant, aioclient_mock) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"{HOST}/x7k2",
        title=f"UniFi {HOST} · Ferienhaus",
        data={"host": HOST, "api_key": "OLD", "verify_ssl": False, "site": "x7k2", "site_name": "Ferienhaus"},
    )
    entry.add_to_hass(hass)
    aioclient_mock.get(SITES_URL, json=sites_payload(("default", "Default"), ("x7k2", "Ferienhaus")))
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": HOST, "verify_ssl": False})
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"site": "default"})
    assert result["reason"] == "reconfigure_successful"
    assert "site" not in entry.data and "site_name" not in entry.data
    assert entry.unique_id == HOST
    assert entry.title == f"UniFi {HOST}"


async def _noop_listener(hass, entry) -> None:
    """Steht für den Update-Listener aus async_setup_entry."""


async def test_reauth_with_update_listener_without_warning(
    hass: HomeAssistant, aioclient_mock, caplog
) -> None:
    """
    OLD-01: Neuanmeldung bei einem Entry mit Update-Listener lädt neu,
    ohne die Warnung von HA 2026.10 ("has an update listener").
    """
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, title=f"UniFi {HOST}", data={"host": HOST, "api_key": "OLD", "verify_ssl": False}
    )
    entry.add_to_hass(hass)
    entry.add_update_listener(_noop_listener)
    aioclient_mock.get(SITES_URL, json=sites_payload(("default", "Default")))
    result = await entry.start_reauth_flow(hass)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "NEW"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["api_key"] == "NEW"
    reload.assert_called_once_with(entry.entry_id)
    assert "update listener" not in caplog.text


async def test_reconfigure_with_update_listener_without_warning(
    hass: HomeAssistant, aioclient_mock, caplog
) -> None:
    """OLD-01: wie oben für "Neu konfigurieren"."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, title=f"UniFi {HOST}", data={"host": HOST, "api_key": "OLD", "verify_ssl": False}
    )
    entry.add_to_hass(hass)
    entry.add_update_listener(_noop_listener)
    aioclient_mock.get(SITES_URL, json=sites_payload(("default", "Default"), ("x7k2", "Ferienhaus")))
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": HOST, "verify_ssl": False})
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"site": "x7k2"})
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == f"{HOST}/x7k2"
    reload.assert_called_once_with(entry.entry_id)
    assert "update listener" not in caplog.text


async def test_new_setup_verifies_certificate_by_default(hass: HomeAssistant) -> None:
    """SEC-01: Bei einer neuen Einrichtung ist die Zertifikatsprüfung an."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    schema = result["data_schema"].schema
    key = next(k for k in schema if str(k) == "verify_ssl")
    assert key.default() is True


async def test_certificate_error_has_own_message(hass: HomeAssistant, aioclient_mock) -> None:
    """SEC-01: Ein Zertifikatsfehler nennt die Ursache, nicht nur "nicht erreichbar"."""
    from aiohttp import ClientSSLError
    from aiohttp.client_reqrep import ConnectionKey

    key = ConnectionKey(HOST, 443, True, True, None, None, None)
    aioclient_mock.get(SITES_URL, exc=ClientSSLError(key, OSError("self-signed certificate")))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "verify_ssl": True}
    )
    assert result["errors"] == {"base": "ssl_error"}


async def test_existing_entry_without_ssl_field_keeps_no_verification(hass: HomeAssistant) -> None:
    """SEC-01: Bestehende Hubs ohne gespeichertes Feld prüfen weiterhin nicht."""
    from custom_components.unifi_dynamic.coordinator import UnifiDynamicCoordinator

    entry = MockConfigEntry(domain=DOMAIN, unique_id=HOST, data={"host": HOST, "api_key": "K"})
    entry.add_to_hass(hass)
    assert UnifiDynamicCoordinator(hass, entry).verify_ssl is False


async def test_api_key_field_is_masked(hass: HomeAssistant) -> None:
    """SEC-05: Der API-Key wird schon bei der Einrichtung verdeckt eingegeben."""
    from homeassistant.helpers import selector

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    schema = result["data_schema"].schema
    key = next(k for k in schema if str(k) == "api_key")
    field = schema[key]
    assert isinstance(field, selector.TextSelector)
    assert field.config["type"] == selector.TextSelectorType.PASSWORD


async def test_reconfigure_new_host_needs_key(hass: HomeAssistant, aioclient_mock) -> None:
    """SEC-04: Ein neuer Host bekommt den gespeicherten Key nicht ungefragt."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, title=f"UniFi {HOST}", data={"host": HOST, "api_key": "OLD", "verify_ssl": False}
    )
    entry.add_to_hass(hass)
    other = "10.0.0.9"
    aioclient_mock.get(
        f"https://{other}/proxy/network/integration/v1/sites", json=sites_payload(("default", "Default"))
    )
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": other, "verify_ssl": False})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"api_key": "api_key_required"}
    assert aioclient_mock.call_count == 0
    assert entry.data["host"] == HOST


async def test_panel_connection_new_host_needs_key(hass: HomeAssistant, aioclient_mock) -> None:
    """SEC-04: wie oben für den Verbindungsdialog im Panel."""
    from custom_components.unifi_dynamic import connection

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, title=f"UniFi {HOST}", data={"host": HOST, "api_key": "OLD", "verify_ssl": False}
    )
    entry.add_to_hass(hass)
    assert await connection.async_apply(hass, entry, "10.0.0.9", None, False) == "api_key_required"
    assert aioclient_mock.call_count == 0
    assert entry.data["host"] == HOST
