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
from src.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("test_grounding")


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: uv run python test_grounding.py \"<instruction>\"")
        print('Example: uv run python test_grounding.py "Notepad desktop icon"')
        sys.exit(1)

    instruction = " ".join(sys.argv[1:])
    log.info("Target instruction: '%s'", instruction)
    log.info("Taking screenshot...")

    img = take_screenshot()
    log.info("Screenshot captured (%dx%d px)", img.width, img.height)

    log.info("Running grounding pipeline...")
    result = locate_icon(img, instruction)

    if result is None:
        log.error("❌ Could not locate: '%s'", instruction)
        log.error("All 3 stages failed. Check the screenshot and try rephrasing the instruction.")
        sys.exit(1)

    log.info("✅ Found!")
    log.info("  Coordinates : (%d, %d)", result.x, result.y)
    log.info("  Bounding box: x1=%d y1=%d x2=%d y2=%d",
             result.box.x1, result.box.y1, result.box.x2, result.box.y2)
    log.info("  Stage       : %s", result.stage)
    log.info("  Confidence  : %.2f", result.confidence)
    log.info("  Depth       : %d", result.depth)

    # Save annotated screenshot
    settings.evidence_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%H%M%S")
    out_path = settings.evidence_dir / f"test_{timestamp}.png"
    save_annotation(img, result, out_path, label=instruction)
    log.info("Annotated screenshot saved: %s", out_path)

    print(f"\n{'='*50}")
    print(f"  RESULT: Click at ({result.x}, {result.y})")
    print(f"  Stage : {result.stage}")
    print(f"  Saved : {out_path}")
    print(f"{'='*50}\n")


if __name__ == "__main__":
    main()
