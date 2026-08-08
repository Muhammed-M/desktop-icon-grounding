"""Small Windows window-discovery and exact-handle helpers."""
from __future__ import annotations

import logging
import time

import pygetwindow as gw

from .config import WINDOW_TIMEOUT

log = logging.getLogger(__name__)


def _handle(window) -> int:
    return int(window._hWnd)


def _all_windows():
    return list(gw.getAllWindows())


def _window_by_handle(handle: int):
    return next((window for window in _all_windows() if _handle(window) == handle), None)


def snapshot_window_handles() -> set[int]:
    """Return the current top-level window handles."""
    return {_handle(window) for window in _all_windows()}


def wait_for_new_window(
    previous_handles: set[int],
    expected_title: str,
    timeout: float | None = None,
) -> int | None:
    """Wait for a newly created window matching `expected_title`."""
    deadline = time.time() + (timeout or WINDOW_TIMEOUT)
    while time.time() < deadline:
        for window in _all_windows():
            handle = _handle(window)
            if handle not in previous_handles and expected_title.lower() in window.title.lower():
                log.info("[APP] New window confirmed: %s | handle=%d", window.title, handle)
                return handle
        time.sleep(0.2)

    new_titles = [
        window.title or "<untitled>" for window in _all_windows()
        if _handle(window) not in previous_handles
    ]
    log.warning(
        "[APP] No new '%s' window appeared; new windows=%s",
        expected_title,
        new_titles,
    )
    return None


def focus_window_handle(handle: int) -> bool:
    """Restore and focus one exact window, then verify foreground ownership."""
    window = _window_by_handle(handle)
    if window is None:
        log.warning("[APP] Cannot focus missing handle=%d", handle)
        return False

    try:
        active = gw.getActiveWindow()
        if active is not None and _handle(active) == handle:
            return True
        if window.isMinimized:
            window.restore()
        window.activate()
        time.sleep(0.2)
        active = gw.getActiveWindow()
        focused = active is not None and _handle(active) == handle
        if not focused:
            log.warning("[APP] Windows did not focus handle=%d", handle)
        return focused
    except Exception as exc:
        log.warning("[APP] Could not focus handle=%d: %s", handle, exc)
        return False


def close_window_handle(handle: int) -> bool:
    """Send WM_CLOSE to one exact window without relying on keyboard focus."""
    window = _window_by_handle(handle)
    if window is None:
        return True
    try:
        log.info("[APP] Closing window directly: %s | handle=%d", window.title, handle)
        window.close()
        return True
    except Exception as exc:
        log.warning("[APP] Could not close handle=%d: %s", handle, exc)
        return False


def wait_for_handle_to_close(handle: int, timeout: float = 2.0) -> bool:
    """Poll until one exact window handle disappears."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _window_by_handle(handle) is None:
            log.info("[APP] Window closed | handle=%d", handle)
            return True
        time.sleep(0.15)
    window = _window_by_handle(handle)
    log.warning(
        "[APP] Window still open | handle=%d | title=%s",
        handle,
        window.title if window else "unknown",
    )
    return False


def close_new_windows(previous_handles: set[int]) -> None:
    """Close windows created after a failed icon click."""
    for window in _all_windows():
        handle = _handle(window)
        if handle in previous_handles or not window.title:
            continue
        try:
            log.warning("[APP] Closing unexpected new window: %s", window.title)
            window.close()
        except Exception as exc:
            log.warning("[APP] Could not close unexpected window: %s", exc)
