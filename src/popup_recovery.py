"""One bounded LLM recovery attempt for an unexpected blocking dialog."""
from __future__ import annotations

import json
import logging
import re
import time

from .actions import click
from .capture import take_screenshot
from .grounding import locate_icon
from .llm import invoke_with_image, planner_llm

log = logging.getLogger(__name__)


def _parse_response(raw: str) -> dict:
    """Read the first JSON object even when the model adds code fences."""
    cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("response did not contain a JSON object")
    data, _ = json.JSONDecoder().raw_decode(cleaned[start:])
    if not isinstance(data, dict):
        raise ValueError("response JSON must be an object")
    return data


def recover_unexpected_popup(expected_state: str) -> bool:
    """Detect and click one blocking control; return whether a click was made."""
    image = take_screenshot()
    prompt = (
        "Inspect this Windows screenshot for a dialog blocking the expected state.\n"
        f"Expected state: {expected_state}\n"
        "Return only JSON in one of these forms:\n"
        '{"blocked": false}\n'
        '{"blocked": true, "dismiss_control": "short visual description"}'
    )

    try:
        raw = invoke_with_image(planner_llm, prompt, image, "Popup Recovery").strip()
        data = _parse_response(raw)
    except Exception as exc:
        log.warning("[RECOVERY] Popup inspection failed: %s", exc)
        return False

    if not data.get("blocked"):
        log.info("[RECOVERY] No blocking popup detected")
        return False

    control = str(data.get("dismiss_control", "")).strip()
    if not control:
        log.warning("[RECOVERY] Blocking popup had no dismiss control")
        return False

    log.warning("[RECOVERY] Grounding blocking control: %s", control)
    result = locate_icon(image, control)
    if result is None:
        log.warning("[RECOVERY] Could not locate blocking control")
        return False

    click(result.x, result.y)
    time.sleep(0.3)
    log.info("[RECOVERY] Clicked blocking control at (%d, %d)", result.x, result.y)
    return True
