"""Versionsprüfung gegen GitHub."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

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
