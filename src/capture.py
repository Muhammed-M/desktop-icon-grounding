"""
capture.py — screenshot capture.
Intentionally simple: one job, zero business logic.
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path

import pyautogui
from PIL import Image


def take_screenshot() -> Image.Image:
    """Capture the full desktop and return as a PIL Image."""
    return pyautogui.screenshot()


def save_screenshot(img: Image.Image, directory: Path, name: str) -> Path:
    """Save `img` to `directory/<name>_<timestamp>.png` and return the path."""
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%H%M%S")
    path = directory / f"{name}_{timestamp}.png"
    img.save(path)
    return path
