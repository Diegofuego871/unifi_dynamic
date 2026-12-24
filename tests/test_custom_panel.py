"""Eigenes Panel mit handle_safe_area (seit 2.21.0) und Rückfall auf das iframe-Panel."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.core import HomeAssistant

import custom_components.unifi_dynamic as integration
from custom_components.unifi_dynamic.const import (
    PANEL_ELEMENT,
    PANEL_ENTRY_FILE,
    PANEL_ICON,
    PANEL_PAGE_URL,
    PANEL_STATIC_URL_PATH,
    PANEL_TITLE,
    PANEL_URL_PATH,
    PANEL_VERSION,
)

PANEL_DIR = Path(integration.__file__).parent / "panel"
MANIFEST = Path(integration.__file__).parent / "manifest.json"


def _fake_register(calls: list[dict[str, Any]], with_safe_area: bool):
    """Nachbau von panel_custom.async_register_panel vor und ab HA 2026.9."""
    if with_safe_area:

        async def register(
            hass,
            frontend_url_path,
            webcomponent_name,
            sidebar_title=None,
            sidebar_icon=None,
            js_url=None,
            module_url=None,
            embed_iframe=False,
            trust_external=False,
            config=None,
            require_admin=False,
            config_panel_domain=None,
            handle_safe_area=False,
        ):
            calls.append(
                {
                    "frontend_url_path": frontend_url_path,
                    "webcomponent_name": webcomponent_name,
                    "sidebar_title": sidebar_title,
                    "sidebar_icon": sidebar_icon,
                    "js_url": js_url,
                    "module_url": module_url,
                    "embed_iframe": embed_iframe,
                    "trust_external": trust_external,
                    "require_admin": require_admin,
                    "handle_safe_area": handle_safe_area,
                }
            )

    else:

        async def register(
            hass,
            frontend_url_path,
            webcomponent_name,
            sidebar_title=None,
            sidebar_icon=None,
            js_url=None,
            module_url=None,
            embed_iframe=False,
            trust_external=False,
            config=None,
            require_admin=False,
            config_panel_domain=None,
        ):
            calls.append({"old": True})

    return register


def _prepare(hass: HomeAssistant, monkeypatch, with_safe_area: bool):
    """Statische Pfade und beide Arten der Registrierung aufzeichnen."""
    own: list[dict[str, Any]] = []
    builtin: list[dict[str, Any]] = []
    monkeypatch.setattr(
        integration.panel_custom, "async_register_panel", _fake_register(own, with_safe_area)
    )
    monkeypatch.setattr(
        integration.frontend,
        "async_register_built_in_panel",
        lambda hass, **kw: builtin.append(kw),
    )
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    return own, builtin


async def test_own_panel_where_home_assistant_handles_the_safe_area(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Ab HA 2026.9: eigenes Panel, nur für Administratoren, im eigenen iframe."""
    own, builtin = _prepare(hass, monkeypatch, True)
    await integration._async_register_panel(hass)
    assert builtin == []
    assert len(own) == 1
    call = own[0]
    assert call["frontend_url_path"] == PANEL_URL_PATH
    assert call["webcomponent_name"] == PANEL_ELEMENT == "unifi-dynamic-panel"
    assert call["sidebar_title"] == PANEL_TITLE
    assert call["sidebar_icon"] == PANEL_ICON
    assert call["require_admin"] is True
    assert call["embed_iframe"] is True
    assert call["handle_safe_area"] is True
    assert call["trust_external"] is False
    assert call["js_url"] is None
    # Das Modul trägt die Version des Panels: nach einem Update nie eine
    # alte Datei aus dem Zwischenspeicher.
    assert call["module_url"] == f"/unifi_dynamic/panel/entry.js?v={PANEL_VERSION}"
    # Statischer Pfad für alle Dateien des Panels, einmal
    hass.http.async_register_static_paths.assert_awaited_once()
    (paths,) = hass.http.async_register_static_paths.await_args.args
    assert [p.url_path for p in paths] == [PANEL_STATIC_URL_PATH]


async def test_iframe_panel_on_older_home_assistant(hass: HomeAssistant, monkeypatch) -> None:
    """Vor HA 2026.9 (kein handle_safe_area): eingebautes iframe-Panel wie bis 2.20.x."""
    own, builtin = _prepare(hass, monkeypatch, False)
    await integration._async_register_panel(hass)
    assert own == []
    assert builtin == [
        {
            "component_name": "iframe",
            "sidebar_title": PANEL_TITLE,
            "sidebar_icon": PANEL_ICON,
            "frontend_url_path": PANEL_URL_PATH,
            "config": {"url": PANEL_PAGE_URL},
            "require_admin": True,
        }
    ]
    assert PANEL_PAGE_URL == f"/unifi_dynamic/panel/panel.html?v={PANEL_VERSION}"


async def test_panel_registered_once(hass: HomeAssistant, monkeypatch) -> None:
    """Mehrere Hubs: trotzdem nur ein Menüeintrag."""
    own, _builtin = _prepare(hass, monkeypatch, True)
    await integration._async_register_panel(hass)
    await integration._async_register_panel(hass)
    assert len(own) == 1


async def test_own_panel_failure_falls_back_to_iframe_panel(hass: HomeAssistant, monkeypatch) -> None:
    """
    Scheitert das eigene Panel (2.23.1, Befund aus /code-review), kommt das
    iframe-Panel wie bis 2.20.x - nie gar kein Menüeintrag.
    """
    _own, builtin = _prepare(hass, monkeypatch, True)

    async def boom(*args, **kwargs):
        raise ValueError("handle_safe_area nicht mit embed_iframe")

    boom.__signature__ = inspect.signature(_fake_register([], True))
    monkeypatch.setattr(integration.panel_custom, "async_register_panel", boom)
    await integration._async_register_panel(hass)
    assert [b["component_name"] for b in builtin] == ["iframe"]
    assert builtin[0]["config"] == {"url": PANEL_PAGE_URL}
    assert builtin[0]["require_admin"] is True


async def test_register_failure_does_not_break_setup(hass: HomeAssistant, monkeypatch) -> None:
    """Scheitert auch das iframe-Panel, läuft die Integration ohne Panel weiter."""
    _prepare(hass, monkeypatch, True)

    def builtin_boom(hass, **kw):
        raise RuntimeError("kaputt")

    monkeypatch.setattr(integration.frontend, "async_register_built_in_panel", builtin_boom)

    async def boom(*args, **kwargs):
        raise RuntimeError("kaputt")

    # Sieht aus wie ab HA 2026.9, damit der Weg über panel_custom läuft
    boom.__signature__ = inspect.signature(_fake_register([], True))
    monkeypatch.setattr(integration.panel_custom, "async_register_panel", boom)
    assert integration.handles_safe_area() is True
    await integration._async_register_panel(hass)


def test_unknown_signature_means_iframe_panel(monkeypatch) -> None:
    """Lässt sich die Schnittstelle nicht lesen, gilt das iframe-Panel."""

    class Broken:
        @property
        def __signature__(self):
            raise ValueError("no signature")

        def __call__(self, *args, **kwargs):
            return None

    monkeypatch.setattr(integration.panel_custom, "async_register_panel", Broken())
    assert integration.handles_safe_area() is False


def test_detection_matches_installed_home_assistant() -> None:
    """Die Erkennung passt zur installierten Version (CI: 2026.2 und 2026.10)."""
    assert integration.handles_safe_area() is ((MAJOR_VERSION, MINOR_VERSION) >= (2026, 9))


def test_manifest_and_panel_files() -> None:
    """panel_custom ist Abhängigkeit; Einstieg und Element passen zusammen."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert "panel_custom" in manifest["dependencies"]
    entry = (PANEL_DIR / PANEL_ENTRY_FILE).read_text(encoding="utf-8")
    assert "globalThis.__udcOwnHead = true;" in entry
    assert "./unifi-dynamic-panel.js${V}" in entry
    assert "./frame.js${V}" in entry
    panel_js = (PANEL_DIR / "unifi-dynamic-panel.js").read_text(encoding="utf-8")
    assert f'customElements.define("{PANEL_ELEMENT}"' in panel_js
    # Beide Einstiege teilen sich die Übernahme der Farben
    assert "./frame.js${location.search}" in (PANEL_DIR / "panel.html").read_text(encoding="utf-8")


async def test_panel_registered_again_after_removal(hass: HomeAssistant, monkeypatch) -> None:
    """
    LOG-07: Nach dem Entfernen des letzten Hubs meldet ein neuer Hub das
    Panel wieder an; der statische Pfad bleibt aus dem ersten Lauf (aiohttp
    nimmt ihn kein zweites Mal an).
    """
    own, _builtin = _prepare(hass, monkeypatch, True)
    await integration._async_register_panel(hass)
    hass.data.pop(integration.DATA_PANEL_REGISTERED)
    await integration._async_register_panel(hass)
    assert len(own) == 2
    hass.http.async_register_static_paths.assert_awaited_once()
