"""
Fehlerprotokoll, Log-Ausgabe und Wiederholung der Controller-Abfragen
(seit 2.25.0). Abnahme 1 bis 6 des Auftrags.
"""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from custom_components.unifi_dynamic import api_log
from custom_components.unifi_dynamic.const import DOMAIN

HOST = "10.0.0.1"
MAC = "aa:bb:cc:00:12:34"
CLIENT = {"mac": MAC, "name": "Laptop", "ip": "192.0.2.10", "is_wired": True}
STA_PATH = "/proxy/network/api/s/default/stat/sta"
STA = f"https://{HOST}{STA_PATH}"
DEV = f"https://{HOST}/proxy/network/api/s/default/stat/device"

ERROR_PAGE = (
    "<!DOCTYPE html><html><head><title>Fehler</title><style>body{font-family:x;"
    "color:#333}.box{margin:0 auto;padding:40px}</style><script>var a=1;</script>"
    "</head><body><div class=box><h1>500 Internal Server Error</h1>"
    "<p>Network application is starting up &amp; not ready</p></div></body></html>"
)


def _sequence(aioclient_mock, url, responses):
    """Antworten der Reihe nach; die letzte bleibt danach bestehen."""
    queue = list(responses)

    async def side_effect(method, req_url, data):
        spec = queue.pop(0) if len(queue) > 1 else queue[0]
        return AiohttpClientMockResponse(method, req_url, **spec)

    aioclient_mock.get(url, side_effect=side_effect)


async def _setup(hass, aioclient_mock, **opts):
    aioclient_mock.get(STA, json={"data": [CLIENT]})
    aioclient_mock.get(DEV, json={"data": []})
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="e1",
        unique_id=HOST,
        title="UniFi",
        data={"host": HOST, "api_key": "GEHEIM-KEY", "verify_ssl": False},
        options={"scan_interval": 30, "purge_days": 30, **opts},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, hass.data[DOMAIN][entry.entry_id]


async def _poll(hass, freezer, count=1):
    for _ in range(count):
        freezer.tick(timedelta(seconds=30))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()


def _api_warnings(caplog):
    return [r for r in caplog.records if r.levelno == logging.WARNING and "UniFi API" in r.getMessage()]


def _sta_calls(aioclient_mock):
    return [c for c in aioclient_mock.mock_calls if str(c[1]) == STA]


async def test_500_then_200_is_bridged(hass, aioclient_mock, freezer, caplog):
    """1: 500, dann 200: keine Warnung, 1 Eintrag, _failures bleibt 0."""
    _entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    _sequence(aioclient_mock, STA, [{"status": 500, "text": "boom"}, {"json": {"data": [CLIENT]}}])
    aioclient_mock.get(DEV, json={"data": []})
    caplog.clear()
    await _poll(hass, freezer)
    assert _api_warnings(caplog) == []
    assert coordinator._failures == 0
    entries = coordinator.api_log.entries
    assert len(entries) == 1
    assert entries[0]["endpoint"] == STA_PATH and entries[0]["attempt"] == 1
    assert entries[0]["kind"] == "http" and entries[0]["status"] == 500
    assert len(_sta_calls(aioclient_mock)) == 2


async def test_500_twice_counts_one_failure(hass, aioclient_mock, freezer):
    """2: 500 bei beiden Versuchen: _failures +1, 2 Einträge, Cache bleibt."""
    _entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=500, text="boom", headers={"Server": "nginx"})
    await _poll(hass, freezer)
    assert coordinator._failures == 1
    entries = coordinator.api_log.entries
    assert [e["attempt"] for e in entries] == [1, 2]
    assert all(e["failures_in_row"] == 1 and e["server"] == "nginx" for e in entries)
    assert MAC in coordinator.data


async def test_three_failures_then_recovery(hass, aioclient_mock, freezer, caplog):
    """3: Drei Fehlversuche in Folge, dann Erfolg: 1 Warnung, 1 Info."""
    _entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=503, text="unavailable")
    caplog.set_level(logging.INFO, logger="custom_components.unifi_dynamic")
    caplog.clear()
    await _poll(hass, freezer, 3)
    warnings = _api_warnings(caplog)
    assert len(warnings) == 1
    assert STA_PATH in warnings[0].getMessage() and "HTTP 503" in warnings[0].getMessage()
    assert "unavailable" in warnings[0].getMessage()

    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, json={"data": [CLIENT]})
    aioclient_mock.get(DEV, json={"data": []})
    await _poll(hass, freezer)
    infos = [r for r in caplog.records if r.levelno == logging.INFO and "antwortet wieder" in r.getMessage()]
    assert len(infos) == 1
    assert "3 fehlgeschlagenen" in infos[0].getMessage()
    assert len(_api_warnings(caplog)) == 1


async def test_401_no_retry_reauth_once(hass, aioclient_mock, freezer, caplog):
    """4: 401: keine Wiederholung, Neuanmeldung genau einmal, sofort Warnung."""
    _entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=401, text="unauthorized")
    caplog.clear()
    await _poll(hass, freezer)
    assert len(_sta_calls(aioclient_mock)) == 1
    assert len(_api_warnings(caplog)) == 1
    await _poll(hass, freezer, 2)
    assert len(_sta_calls(aioclient_mock)) == 3
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    assert len(_api_warnings(caplog)) == 1
    assert coordinator._failures == 0


async def test_no_retry_for_timeout_429_and_long_retry_after(hass, aioclient_mock, freezer):
    """3 (Auftrag): keine Wiederholung bei 429, Timeout und langem Retry-After."""
    import asyncio

    _entry, coordinator = await _setup(hass, aioclient_mock)
    for spec in (
        {"status": 429, "text": "slow down"},
        {"exc": asyncio.TimeoutError()},
        {"status": 503, "text": "later", "headers": {"Retry-After": "60"}},
    ):
        aioclient_mock.clear_requests()
        aioclient_mock.get(STA, **spec)
        await _poll(hass, freezer)
        assert len(_sta_calls(aioclient_mock)) == 1, spec
    kinds = [(e["kind"], e["status"]) for e in coordinator.api_log.entries]
    assert kinds == [("http", 429), ("timeout", None), ("http", 503)]
    assert coordinator.api_log.entries[2]["retry_after"] == "60"


async def test_short_retry_after_is_retried(hass, aioclient_mock, freezer):
    """Ein Retry-After bis 10 s wird beachtet und wiederholt."""
    _entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    _sequence(aioclient_mock, STA, [{"status": 503, "text": "x", "headers": {"Retry-After": "0"}}, {"json": {"data": [CLIENT]}}])
    aioclient_mock.get(DEV, json={"data": []})
    await _poll(hass, freezer)
    assert len(_sta_calls(aioclient_mock)) == 2
    assert coordinator._failures == 0


async def test_html_error_page_is_cleaned(hass, aioclient_mock, freezer):
    """5: HTML-Fehlerseite: Text enthält die Meldung, kein CSS und kein Skript."""
    _entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=500, text=ERROR_PAGE, headers={"Content-Type": "text/html"})
    await _poll(hass, freezer)
    text = coordinator.api_log.entries[0]["text"]
    assert "500 Internal Server Error" in text
    assert "Network application is starting up & not ready" in text
    assert "font-family" not in text and "var a" not in text and "<" not in text
    assert coordinator.api_log.entries[0]["content_type"] == "text/html"


def test_clean_text_shortens_after_cleaning():
    page = "<style>" + "x{y:z}" * 500 + "</style><p>" + "Meldung " * 100 + "</p>"
    text = api_log.clean_text(page, "text/html")
    assert text.startswith("Meldung") and len(text) == api_log.TEXT_LIMIT


async def test_log_survives_restart_and_keeps_limits(hass, aioclient_mock, freezer, hass_storage):
    """6: Protokoll übersteht einen Neustart, Obergrenzen gelten."""
    entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=500, text="boom")
    await _poll(hass, freezer, 2)
    assert len(coordinator.api_log.entries) == 4
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    stored = hass_storage[f"{DOMAIN}_e1_api_log"]["data"]
    assert len(stored["entries"]) == 4
    assert any(v["errors"].get("http") for v in stored["hours"].values())

    # Neustart mit übervollem und altem Bestand
    now = dt_util.utcnow().timestamp()
    old_hour = int(now - 20 * 86400) // 3600 * 3600
    stored["entries"] = [{"t": now - i, "endpoint": STA_PATH, "attempt": 1, "kind": "http"} for i in range(700)]
    stored["hours"][f"{old_hour}|{STA_PATH}"] = {"t": old_hour, "endpoint": STA_PATH, "requests": 1, "errors": {}, "ms_sum": 1.0, "ms_max": 1.0}
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, json={"data": [CLIENT]})
    aioclient_mock.get(DEV, json={"data": []})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    log = hass.data[DOMAIN][entry.entry_id].api_log
    assert len(log.entries) == api_log.MAX_ENTRIES
    assert all(h["t"] >= now - api_log.KEEP_HOURS_SECONDS for h in log.hours())
    # Erfolge werden gezählt, nicht protokolliert
    assert sum(h["requests"] for h in log.hours()) > sum(sum(h["errors"].values()) for h in log.hours())


async def test_device_list_errors_are_logged(hass, aioclient_mock, freezer):
    """Auch stat/device steht im Protokoll (ohne Wiederholung)."""
    _entry, coordinator = await _setup(hass, aioclient_mock)
    coordinator._ap_names_updated = 0
    coordinator._ap_names = {}
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, json={"data": [{**CLIENT, "ap_mac": "aa:bb:cc:dd:ee:01", "is_wired": False}]})
    aioclient_mock.get(DEV, status=502, text="bad gateway")
    await _poll(hass, freezer)
    dev = [e for e in coordinator.api_log.entries if e["endpoint"].endswith("stat/device")]
    assert dev and dev[0]["status"] == 502 and dev[0]["attempt"] == 1


async def test_secrets_never_in_log(hass, aioclient_mock, freezer, hass_storage):
    """Weder API-Key noch Host noch Request-Header im Protokoll."""
    entry, coordinator = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(STA, status=500, text="boom")
    await _poll(hass, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    raw = str(hass_storage[f"{DOMAIN}_e1_api_log"])
    assert "GEHEIM-KEY" not in raw and HOST not in raw and "X-API-KEY" not in raw
