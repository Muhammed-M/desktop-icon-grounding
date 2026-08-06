"""
test_grounding.py — standalone icon detection test.

Usage:
    uv run python test_grounding.py "Notepad desktop icon"
    uv run python test_grounding.py "Chrome browser icon"
    uv run python test_grounding.py "Recycle Bin"

Give the script any natural-language prompt and it will:
  1. Take a screenshot of your current desktop
  2. Run the full grounding pipeline (Stage 1 → 2 → 3)
  3. Print the detected coordinates
  4. Save an annotated screenshot to evidence/test_<timestamp>.png

No Notepad-specific logic — works for any desktop icon or button.
"""
from __future__ import annotations

import sys
import logging
from datetime import datetime
from pathlib import Path

# Ensure src/ is on the path when running from project root
sys.path.insert(0, str(Path(__file__).parent))

from src.capture import take_screenshot
from src.grounding import locate_icon
from src.annotate import save_annotation
from src.config import EVIDENCE_DIR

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
        print("Usage: uv run python test_grounding.py \"<instruction>\"")
        print('Example: uv run python test_grounding.py "Notepad desktop icon"')
        sys.exit(1)

    instruction = " ".join(sys.argv[1:])
    log.info("[TEST] Grounding-only test; no posts will be created")
    log.info("[TEST] Target: %s", instruction)
    log.info("[TEST] Capturing screenshot")

    img = take_screenshot()
    log.info("[TEST] Screenshot captured: %dx%d", img.width, img.height)
    result = locate_icon(img, instruction)

    if result is None:
        log.error("[TEST] Target not found after all three stages")
        sys.exit(1)

    log.info(
        "[TEST] Found at (%d, %d) | stage=%s | confidence=%.2f | box=%s",
        result.x,
        result.y,
        result.stage,
        result.confidence,
        result.box.model_dump(),
    )

    # Save annotated screenshot
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%H%M%S")
    out_path = EVIDENCE_DIR / f"test_{timestamp}.png"
    save_annotation(img, result, out_path, label=instruction)
    log.info("[TEST] Evidence saved: %s", out_path)


if __name__ == "__main__":
    main()
