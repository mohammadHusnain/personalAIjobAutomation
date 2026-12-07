"""Open the local UI in the user's browser. Refuses anything but this machine's own server."""

from __future__ import annotations

import webbrowser

_LOCAL_PREFIXES = ("http://127.0.0.1:", "http://localhost:")


def open_local_ui(url: str) -> None:
    if not url.startswith(_LOCAL_PREFIXES):
        raise ValueError(f"Refusing to open non-local URL: {url}")
    webbrowser.open(url)
