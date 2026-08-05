"""
popup_handler.py — generic dialog resolver.

When an unexpected popup blocks automation, this module:
  1. Takes a screenshot of the current state.
  2. Asks Gemini: "Does this match the expected state, or is something blocking?"
  3. If blocked → asks Gemini what button to click to dismiss.
  4. Uses grounding to locate and click that button.

This approach is fully general — we don't need to know what the dialog looks like.
"""
from __future__ import annotations

import io
import json
import logging
import re
import time

import google.generativeai as genai

from .capture import take_screenshot
from .config import settings
from .grounding import locate_icon
from .actions import click

log = logging.getLogger(__name__)

_model = genai.GenerativeModel(settings.planner_model)


def _pil_to_bytes(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def resolve_popups(expected_state_description: str, max_retries: int = 2) -> bool:
    """
    Check the current screen state and dismiss any blocking dialogs.

    Args:
        expected_state_description: What the screen SHOULD look like right now.
        max_retries: How many dismiss attempts before giving up.

    Returns:
        True if the screen matches the expected state (or was resolved).
        False if unresolvable after retries.
    """
    for attempt in range(max_retries + 1):
        img = take_screenshot()

        prompt = (
            f"You are a desktop automation assistant.\n"
            f"Expected screen state: '{expected_state_description}'\n\n"
            f"Look at the current screenshot and determine:\n"
            f"  - Is the screen in the expected state? → state: 'ok'\n"
            f"  - Is there a dialog, popup, or error blocking progress? → state: 'blocked', "
            f"    and provide the label of the button to click to dismiss it.\n\n"
            f"Return ONLY valid JSON:\n"
            f'  {{"state": "ok"}} or {{"state": "blocked", "dismiss_button": "button label"}}'
        )

        try:
            response = _model.generate_content(
                [prompt, {"mime_type": "image/png", "data": _pil_to_bytes(img)}]
            )
            raw = re.sub(r"```(?:json)?|```", "", response.text.strip()).strip()
            data = json.loads(raw)
        except Exception as e:
            log.warning("popup_handler parse error: %s", e)
            return False

        if data.get("state") == "ok":
            log.info("Screen state OK: %s", expected_state_description)
            return True

        if attempt >= max_retries:
            log.error("Could not resolve popup after %d attempts", max_retries)
            return False

        dismiss_label = data.get("dismiss_button", "OK")
        log.info("Popup detected — attempting to dismiss '%s'", dismiss_label)

        result = locate_icon(img, f"button labelled '{dismiss_label}'")
        if result:
            click(result.x, result.y)
            time.sleep(0.5)
        else:
            log.warning("Could not locate dismiss button '%s'", dismiss_label)

    return False
