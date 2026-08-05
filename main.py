"""
main.py — entry point for the desktop automation.

Run:
    uv run python main.py

This fetches 10 posts from JSONPlaceholder, then for each post:
  1. Takes a screenshot of the desktop
  2. Locates the Notepad icon using the visual grounding pipeline
  3. Double-clicks to launch Notepad
  4. Types the post content and saves it to Desktop/tjm-project/post_<id>.txt
  5. Closes Notepad and repeats

Annotated evidence screenshots are saved to the evidence/ directory.
"""
import sys
import logging
from pathlib import Path

# Make sure we can import from src/ when running from the project root
sys.path.insert(0, str(Path(__file__).parent))

from src.orchestrator import main

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    main()
