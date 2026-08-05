"""Central configuration loaded from the project-level .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=BASE_DIR / ".env")


def _get_required_env(name: str) -> str:
    """Return a required environment variable with a clear error if missing."""
    value = os.getenv(name)
    if not value:
        raise ValueError(
            f"Missing required environment variable '{name}'. "
            "Please check your .env file."
        )
    return value


# Gemini
GEMINI_API_KEY = _get_required_env("GEMINI_API_KEY")
PLANNER_MODEL = os.getenv("PLANNER_MODEL", "gemini-3.5-flash-lite")
VALIDATOR_MODEL = os.getenv("VALIDATOR_MODEL", "gemini-3.1-flash-lite")

# Grounding
CROP_SIZE = int(os.getenv("CROP_SIZE", "640"))
DILATION_PX = int(os.getenv("DILATION_PX", "20"))
MAX_DEPTH = int(os.getenv("MAX_DEPTH", "3"))
NMS_IOU_THRESHOLD = float(os.getenv("NMS_IOU_THRESHOLD", "0.5"))

# Desktop actions
TYPE_METHOD = os.getenv("TYPE_METHOD", "clipboard").lower()
ACTION_PAUSE = float(os.getenv("ACTION_PAUSE", "0.3"))
WINDOW_TIMEOUT = int(os.getenv("WINDOW_TIMEOUT", "10"))

# Output paths. Relative paths are resolved from the project root.
EVIDENCE_DIR = BASE_DIR / os.getenv("EVIDENCE_DIR", "evidence")
LOGS_DIR = BASE_DIR / os.getenv("LOGS_DIR", "logs")
