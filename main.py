"""
main.py — entry point for the desktop automation.

Run:
    uv run python main.py

This loads 10 embedded posts, then for each post:
  1. Shows the desktop with Win+D and takes a screenshot
  2. Locates the Notepad icon using the visual grounding pipeline
  3. Double-clicks to launch Notepad
  4. Types the post content and saves it to Desktop/tjm-project/post_<id>.txt
  5. Closes Notepad, shows the desktop with Win+D, and repeats

Annotated evidence screenshots are saved to the evidence/ directory.
"""
import sys
from pathlib import Path

# Make sure we can import from src/ when running from the project root
sys.path.insert(0, str(Path(__file__).parent))

from src.orchestrator import main

if __name__ == "__main__":
    main()
