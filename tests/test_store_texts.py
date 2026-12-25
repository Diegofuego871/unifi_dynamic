"""Texte über den Katalog: "Marketplace" oder "HACS" je nach Plattform bzw. Version."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.unifi_dynamic import update_check

from .test_coordinator import CLIENT, _mock, _setup


def _add_update_entity(hass: HomeAssistant, platform: str, disabled: bool = False) -> None:
    entry = MockConfigEntry(domain=platform)
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "update",
        platform,
        f"{platform}_unifi_dynamic",
        config_entry=entry,
        disabled_by=er.RegistryEntryDisabler.USER if disabled else None,
    )


def _version(major: int, minor: int):
    return (
        patch.object(update_check, "MAJOR_VERSION", major),
        patch.object(update_check, "MINOR_VERSION", minor),
    )


async def test_without_entity_the_version_decides(hass: HomeAssistant) -> None:
    a, b = _version(2026, 10)
    with a, b:
        assert update_check.store_kind(hass) == "hacs"
        assert update_check.store_placeholders(hass) == {"store": "HACS"}
    a, b = _version(2026, 11)
    with a, b:
        assert update_check.store_kind(hass) == "marketplace"
        # Ein Platzhalter für alle Sprachen, Wert nach der Sprache der Instanz.
        hass.config.language = "de"
        assert update_check.store_placeholders(hass) == {"store": "den Marketplace"}
        hass.config.language = "en"
        assert update_check.store_placeholders(hass) == {"store": "the Marketplace"}


async def test_platform_of_the_update_entity_decides(hass: HomeAssistant) -> None:
    a, b = _version(2026, 11)
    with a, b:
        _add_update_entity(hass, "hacs")
        assert update_check.store_kind(hass) == "hacs"


async def test_marketplace_wins_over_hacs_leftovers(hass: HomeAssistant) -> None:
    a, b = _version(2026, 10)
    with a, b:
        _add_update_entity(hass, "hacs")
        _add_update_entity(hass, "marketplace")
        assert update_check.store_kind(hass) == "marketplace"


async def test_disabled_entity_does_not_count(hass: HomeAssistant) -> None:
    a, b = _version(2026, 10)
    with a, b:
        _add_update_entity(hass, "marketplace", disabled=True)
        assert update_check.store_kind(hass) == "hacs"


async def test_options_flow_passes_the_placeholders(hass: HomeAssistant, aioclient_mock) -> None:
    _mock(aioclient_mock, [CLIENT])
    entry = await _setup(hass)
    _add_update_entity(hass, "hacs")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"] == {"store": "HACS"}
    await hass.config_entries.async_unload(entry.entry_id)


async def test_repair_issue_gets_the_placeholders(hass: HomeAssistant) -> None:
    created: list[dict] = []
    _add_update_entity(hass, "marketplace")
    with (
        patch.object(update_check, "_enabled", return_value=True),
        patch.object(update_check, "async_installed_version", return_value="1.0.0"),
        patch.object(update_check.ir, "async_create_issue", side_effect=lambda *a, **k: created.append(k)),
    ):
        await update_check.async_refresh_issue(hass, {"latest": "9.9.9", "release_url": None})
    assert len(created) == 1
    placeholders = created[0]["translation_placeholders"]
    # Testinstanz ist englisch (hass.config.language "en").
    assert placeholders["store"] == "the Marketplace"
    assert placeholders["installed"] == "1.0.0" and placeholders["latest"] == "9.9.9"
