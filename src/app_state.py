"""
app_state.py — window polling helpers.
Avoids brittle time.sleep() calls by actively polling for window state.
"""
from __future__ import annotations

import time
import logging

import pygetwindow as gw

from .config import settings

log = logging.getLogger(__name__)


def wait_for_window(title_substring: str, timeout: int | None = None) -> bool:
    """
    Poll until a window whose title contains `title_substring` appears.

    Returns True if found, False if timeout is reached.
    """
    timeout = timeout or settings.window_timeout
    deadline = time.time() + timeout
    while time.time() < deadline:
        windows = gw.getWindowsWithTitle(title_substring)
        if windows:
            log.info("Window '%s' detected", title_substring)
            return True
        time.sleep(0.3)
    log.warning("Timed out waiting for window: '%s'", title_substring)
    return False


def window_exists(title_substring: str) -> bool:
    """Non-blocking check: is a window with this title currently open?"""
    return bool(gw.getWindowsWithTitle(title_substring))


def get_window(title_substring: str):
    """Return the first matching window object, or None."""
    windows = gw.getWindowsWithTitle(title_substring)
    return windows[0] if windows else None
