"""Folium map pages waiting to be loaded by the client's map iframe.

A folium map needs inline scripts, Leaflet/jQuery/Bootstrap from CDNs and
OpenStreetMap tiles. Shown through `<iframe srcdoc>` it would inherit the app's
strict Content-Security-Policy and stay blank, so instead the page is kept here
and served from its own URL (`MapHandler` in server.py) with a CSP of its own.
"""

import secrets
import time

MAP_TTL_SECONDS = 2 * 24 * 60 * 60  # same lifetime as a session

_maps: dict[str, tuple[float, str]] = {}


def put(html: str, replaces: str | None = None) -> str:
    """Store a map page and return its key. `replaces` drops an older map of the same session."""
    now = time.time()
    for key in [k for k, (t, _) in _maps.items() if now - t > MAP_TTL_SECONDS]:
        del _maps[key]
    if replaces:
        _maps.pop(replaces, None)
    key = secrets.token_hex(16)
    _maps[key] = (now, html)
    return key


def get(key: str) -> str | None:
    entry = _maps.get(key)
    return entry[1] if entry else None
