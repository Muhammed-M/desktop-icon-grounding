"""Command-line entry point for the Notepad post workflow."""
from __future__ import annotations

import sys

from src.orchestrator import run


def main() -> None:
    if len(sys.argv) < 2:
        print('Usage: uv run python main.py "<Notepad desktop icon instruction>"')
        raise SystemExit(1)
    run(" ".join(sys.argv[1:]))


if __name__ == "__main__":
    main()
