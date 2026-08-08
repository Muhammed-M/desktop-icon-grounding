"""Shared prepare-desktop, capture, and grounding operation."""
from __future__ import annotations

import logging
import time
from pathlib import Path

from .actions import minimize_all_windows
from .annotate import save_annotation
from .capture import take_screenshot
from .grounding import PlannerOutputHandler, locate_icon
from .schemas import GroundingResult

log = logging.getLogger(__name__)


def ground_desktop_icon(
    instruction: str,
    evidence_path: Path | None = None,
    evidence_label: str = "",
    planner_output_handler: PlannerOutputHandler | None = None,
) -> GroundingResult | None:
    """Prepare the desktop, capture it, and run the shared grounding pipeline."""
    log.info("[DESKTOP] Minimizing all windows with Win+M")
    minimize_all_windows()
    time.sleep(0.25)

    image = take_screenshot()
    log.info("[DESKTOP] Screenshot captured: %dx%d", *image.size)
    result = locate_icon(image, instruction, planner_output_handler)

    if result is not None and evidence_path is not None:
        save_annotation(image, result, evidence_path, label=evidence_label or instruction)
        log.info("[GROUND] Evidence saved: %s", evidence_path)

    return result
