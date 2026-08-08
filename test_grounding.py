"""Standalone generic desktop-icon grounding test.

Usage:
    uv run python test_grounding.py "Recycle Bin desktop icon"
"""
from __future__ import annotations

import logging
import sys
import time
from datetime import datetime

from src.actions import click
from src.config import EVIDENCE_DIR
from src.desktop_grounding import ground_desktop_icon
from src.grounding import MAX_SCREEN_SEEKER_REFERENCES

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
    planner_output_path = EVIDENCE_DIR / f"test_{timestamp}_planner.txt"
    planner_outputs: list[str] = []
    started = time.perf_counter()

    def save_planner_output(role: str, raw_output: str) -> None:
        """Save Planner responses without adding their content to CLI tracking."""
        planner_outputs.append(f"[{role}]\n{raw_output.strip()}")
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        planner_output_path.write_text(
            f"Target: {instruction}\n"
            f"Reference limit: {MAX_SCREEN_SEEKER_REFERENCES}\n\n"
            + "\n\n".join(planner_outputs)
            + "\n",
            encoding="utf-8",
        )

    log.info("[TEST] Grounding-only run | target=%s", instruction)
    result = ground_desktop_icon(
        instruction,
        evidence_path=evidence_path,
        evidence_label=instruction,
        planner_output_handler=save_planner_output,
    )
    if planner_outputs:
        log.info("[TEST] Planner output saved: %s", planner_output_path)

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
    log.info("[TEST] Clicking detected location")
    click(result.x, result.y)


if __name__ == "__main__":
    main()
