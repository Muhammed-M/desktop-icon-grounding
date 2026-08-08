"""
app_state.py — window polling helpers.
Avoids brittle time.sleep() calls by actively polling for window state.
"""
from __future__ import annotations

import time
import logging

import pygetwindow as gw

from .config import WINDOW_TIMEOUT

log = logging.getLogger(__name__)


def wait_for_window(title_substring: str, timeout: int | None = None) -> bool:
    """
    Poll until a window whose title contains `title_substring` appears.

    Returns True if found, False if timeout is reached.
    """
    timeout = timeout or WINDOW_TIMEOUT
    deadline = time.time() + timeout
    while time.time() < deadline:
        windows = gw.getWindowsWithTitle(title_substring)
        if windows:
            log.info("[WINDOW] '%s' detected", title_substring)
            return True
        time.sleep(0.3)
    log.warning("[WINDOW] Timed out waiting for '%s'", title_substring)
    return False


def wait_for_window_to_close(title_substring: str, timeout: float = 2.0) -> bool:
    """Poll until no window title contains `title_substring`."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not gw.getWindowsWithTitle(title_substring):
            log.info("[WINDOW] '%s' closed", title_substring)
            return True
        time.sleep(0.2)
    remaining = [window.title for window in gw.getWindowsWithTitle(title_substring)]
    log.warning("[WINDOW] '%s' still open: %s", title_substring, remaining)
    return False


def focus_window(title_substring: str) -> bool:
    """Restore and focus the most recently found matching window."""
    windows = gw.getWindowsWithTitle(title_substring)
    if not windows:
        return False


def close_window(title_substring: str) -> bool:
    """Send a close request directly to the largest matching window."""
    windows = gw.getWindowsWithTitle(title_substring)
    if not windows:
        log.info("[WINDOW] '%s' is already closed", title_substring)
        return True

    window = max(windows, key=lambda item: item.width * item.height)
    try:
        log.info("[WINDOW] Closing '%s' directly", window.title)
        window.close()
        return True
    except Exception as exc:
        log.warning("[WINDOW] Could not close '%s': %s", window.title, exc)
        return False

    window = windows[-1]
    try:
        if window.isMinimized:
            window.restore()
        window.activate()
        time.sleep(0.2)
        active = gw.getActiveWindow()
        focused = active is not None and active._hWnd == window._hWnd
        if not focused:
            log.warning("[WINDOW] Windows did not give focus to '%s'", window.title)
        return focused
    except Exception as exc:
        log.warning("[WINDOW] Could not focus '%s': %s", title_substring, exc)
        return False


def window_exists(title_substring: str) -> bool:
    """Non-blocking check: is a window with this title currently open?"""
    return bool(gw.getWindowsWithTitle(title_substring))


def get_window(title_substring: str):
    """Return the first matching window object, or None."""
    windows = gw.getWindowsWithTitle(title_substring)
    return windows[0] if windows else None
