"""Versionsprüfung gegen GitHub: Antwort prüfen, Zeitgeber nach dem Stopp."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.unifi_dynamic import update_check

URL = update_check.LATEST_RELEASE_URL


async def test_release_answer_not_an_object_is_an_error(hass: HomeAssistant, aioclient_mock) -> None:
    """SEC-06: Eine JSON-Liste statt eines Objekts ist ein gemeldeter Fehler, keine Exception."""
    aioclient_mock.get(URL, json=["x"])
    result = await update_check.async_latest_release(hass, force=True)
    assert result["error"]
    assert result["latest"] is None
    assert result["release_url"] is None


async def test_release_url_outside_github_is_dropped(hass: HomeAssistant, aioclient_mock) -> None:
    """SEC-06: Nur Links auf https://github.com/ werden übernommen."""
    aioclient_mock.get(URL, json={"tag_name": "v9.9.9", "html_url": "javascript:alert(1)"})
    result = await update_check.async_latest_release(hass, force=True)
    assert result["latest"] == "9.9.9"
    assert result["release_url"] is None
    assert result["error"] is None


async def test_release_normal_answer_unchanged(hass: HomeAssistant, aioclient_mock) -> None:
    """SEC-06: Im Normalfall bleibt alles gleich."""
    url = f"https://github.com/{update_check.GITHUB_REPO}/releases/tag/v9.9.9"
    aioclient_mock.get(URL, json={"tag_name": "v9.9.9", "html_url": url})
    result = await update_check.async_latest_release(hass, force=True)
    assert result["latest"] == "9.9.9"
    assert result["release_url"] == url
    assert result["error"] is None


async def test_stop_during_first_check_leaves_no_daily_timer(hass: HomeAssistant) -> None:
    """
    LOG-17: Wird die tägliche Prüfung gestoppt, während die erste Abfrage
    noch läuft, darf danach kein täglicher Zeitgeber mehr entstehen.
    """
    gate = asyncio.Event()
    started = asyncio.Event()

    async def slow_refresh(_hass, release=None):
        started.set()
        await gate.wait()

    timers: list = []

    def fake_interval(*args, **kwargs):
        timers.append(args)
        return lambda: None

    with (
        patch.object(update_check, "async_refresh_issue", slow_refresh),
        patch.object(update_check, "async_track_time_interval", fake_interval),
        patch.object(update_check, "FIRST_CHECK_DELAY", (0, 0)),
    ):
        update_check.async_start_daily(hass)
        async_fire_time_changed(hass, dt_util.utcnow())
        await asyncio.wait_for(started.wait(), 2)
        update_check.async_stop_daily(hass)
        gate.set()
        await hass.async_block_till_done()
    assert timers == []


async def test_first_check_starts_daily_timer(hass: HomeAssistant) -> None:
    """LOG-17: Ohne Stopp wird der tägliche Zeitgeber nach der ersten Abfrage wie bisher angelegt."""
    async def refresh(_hass, release=None):
        return None

    timers: list = []

    def fake_interval(*args, **kwargs):
        timers.append(args)
        return lambda: None

    with (
        patch.object(update_check, "async_refresh_issue", refresh),
        patch.object(update_check, "async_track_time_interval", fake_interval),
        patch.object(update_check, "FIRST_CHECK_DELAY", (0, 0)),
    ):
        update_check.async_start_daily(hass)
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        assert len(timers) == 1
        update_check.async_stop_daily(hass)
