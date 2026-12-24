"""MAC-Eingaben streng als 12 Hexziffern prüfen (Befund LOG-11)."""

from __future__ import annotations

import pytest

from custom_components.unifi_dynamic import _normalize_mac
from custom_components.unifi_dynamic.notification import parse_client_action

VALID = [
    ("AA:BB:CC:DD:EE:FF", "aa:bb:cc:dd:ee:ff"),
    ("aa-bb-cc-dd-ee-ff", "aa:bb:cc:dd:ee:ff"),
    ("aabb.ccdd.eeff", "aa:bb:cc:dd:ee:ff"),
    (" aabbccddeeff ", "aa:bb:cc:dd:ee:ff"),
]
# int(x, 16) nimmt diese an, eine MAC sind sie nicht.
INVALID = ["aabbccddee_f", "0xaabbccddee", "+abbccddeeff", "aabbccddeefg", "aabbccddeef"]


@pytest.mark.parametrize(("raw", "expected"), VALID)
def test_normalize_valid(raw, expected):
    assert _normalize_mac(raw) == expected


@pytest.mark.parametrize("raw", INVALID)
def test_normalize_invalid(raw):
    assert _normalize_mac(raw) is None


@pytest.mark.parametrize("token", INVALID)
def test_action_invalid(token):
    assert parse_client_action(f"UNIFI_DYNAMIC_PURGE|entry|{token}") is None


def test_action_valid():
    assert parse_client_action("UNIFI_DYNAMIC_PURGE|entry|AABBCCDDEEFF") == (
        "UNIFI_DYNAMIC_PURGE",
        "entry",
        "aa:bb:cc:dd:ee:ff",
    )
