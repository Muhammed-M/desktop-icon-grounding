"""
actions.py — mouse and keyboard control wrappers.

All pyautogui calls go through here. Keeps other modules clean.
Clipboard method is the default for text to handle special characters.
"""
from __future__ import annotations

import logging
import time

import pyautogui
import pyperclip

from .config import ACTION_PAUSE, TYPE_METHOD

log = logging.getLogger(__name__)
MINIMIZE_PRESSES = 2
MINIMIZE_DELAY = 0.15

# Global pyautogui pause between actions
pyautogui.PAUSE = ACTION_PAUSE
pyautogui.FAILSAFE = True   # Move mouse to top-left corner to abort


def double_click(x: int, y: int) -> None:
    pyautogui.doubleClick(x, y)


def click(x: int, y: int) -> None:
    pyautogui.click(x, y)


def right_click(x: int, y: int) -> None:
    pyautogui.rightClick(x, y)


def hotkey(*keys: str) -> None:
    """Send a keyboard shortcut, e.g. hotkey('ctrl', 's')."""
    pyautogui.hotkey(*keys)


def minimize_all_windows() -> None:
    """Minimize all windows with two idempotent Win+M presses."""
    for _ in range(MINIMIZE_PRESSES):
        hotkey("win", "m")
        time.sleep(MINIMIZE_DELAY)
    log.info("[DESKTOP] Win+M complete (%d presses)", MINIMIZE_PRESSES)


def press(key: str) -> None:
    pyautogui.press(key)


def type_text(text: str) -> None:
    """
    Type text into the focused field.

    Uses clipboard paste (pyperclip + Ctrl+V) by default — handles unicode,
    newlines, apostrophes, and special characters that pyautogui.write() mangles.
    Falls back to keystrokes if TYPE_METHOD is set to 'keystrokes'.
    """
    if TYPE_METHOD == "clipboard":
        pyperclip.copy(text)
        time.sleep(0.05)
        hotkey("ctrl", "v")
    else:
        pyautogui.write(text, interval=0.02)


def replace_text(text: str) -> bool:
    """Replace the focused editor content and verify that the paste succeeded."""
    hotkey("ctrl", "a")
    type_text(text)
    time.sleep(0.1)

    hotkey("ctrl", "a")
    hotkey("ctrl", "c")
    time.sleep(0.05)

    actual = pyperclip.paste().replace("\r\n", "\n")
    expected = text.replace("\r\n", "\n")
    return actual == expected


def move_to(x: int, y: int) -> None:
    pyautogui.moveTo(x, y, duration=0.2)
