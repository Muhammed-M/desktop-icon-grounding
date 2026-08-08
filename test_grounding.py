"""Standalone generic desktop-icon grounding test.

Usage:
    uv run python test_grounding.py "Recycle Bin desktop icon"
"""
from __future__ import annotations

import logging
import sys
import time
from datetime import datetime

from src.actions import right_click , click
from src.config import EVIDENCE_DIR
from src.desktop_grounding import ground_desktop_icon

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("test_grounding")


def main() -> None:
    if len(sys.argv) < 2:
        print('Usage: uv run python test_grounding.py "<desktop icon instruction>"')
        raise SystemExit(1)

    instruction = " ".join(sys.argv[1:]).strip()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    evidence_path = EVIDENCE_DIR / f"test_{timestamp}.png"
    started = time.perf_counter()

    log.info("[TEST] Grounding-only run | target=%s", instruction)
    result = ground_desktop_icon(
        instruction,
        evidence_path=evidence_path,
        evidence_label=instruction,
    )
    if result is None:
        log.error("[TEST] Target not found after all three stages")
        raise SystemExit(1)

    log.info(
        "[TEST] Found at (%d, %d) | stage=%s | depth=%d | box=%s | duration=%.1fs",
        result.x,
        result.y,
        result.stage,
        result.depth,
        result.box.model_dump(),
        time.perf_counter() - started,
    )
    log.info("[TEST] Right-clicking detected location")
    click(result.x, result.y)


if __name__ == "__main__":
    main()
