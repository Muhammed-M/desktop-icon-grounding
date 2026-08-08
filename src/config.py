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


def _get_positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"'{name}' must be at least 1")
    return value


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name, str(default)).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"'{name}' must be true or false")


# Gemini
GEMINI_API_KEY = _get_required_env("GEMINI_API_KEY")
PLANNER_MODEL = os.getenv("PLANNER_MODEL", "gemini-3.5-flash-lite")
GROUNDER_MODEL = os.getenv("GROUNDER_MODEL", "gemini-3.5-flash-lite")
POST_LIMIT = _get_positive_int("POST_LIMIT", 10)

# Grounding
CROP_SIZE = _get_positive_int("CROP_SIZE", 640)
DILATION_PX = _get_positive_int("DILATION_PX", 20)
SCREEN_SEEKER_MAX_DEPTH = _get_positive_int("SCREEN_SEEKER_MAX_DEPTH", 2)
NMS_IOU_THRESHOLD = float(os.getenv("NMS_IOU_THRESHOLD", "0.5"))
if not 0 < NMS_IOU_THRESHOLD <= 1:
    raise ValueError("'NMS_IOU_THRESHOLD' must be greater than 0 and at most 1")

# Desktop actions
TYPE_METHOD = os.getenv("TYPE_METHOD", "clipboard").lower()
if TYPE_METHOD not in {"clipboard", "keystrokes"}:
    raise ValueError("'TYPE_METHOD' must be 'clipboard' or 'keystrokes'")
ACTION_PAUSE = float(os.getenv("ACTION_PAUSE", "0.1"))
if ACTION_PAUSE < 0:
    raise ValueError("'ACTION_PAUSE' cannot be negative")
WINDOW_TIMEOUT = _get_positive_int("WINDOW_TIMEOUT", 10)
ENABLE_LLM_POPUP_RECOVERY = _get_bool("ENABLE_LLM_POPUP_RECOVERY", True)

# Output paths. Relative paths are resolved from the project root.
EVIDENCE_DIR = BASE_DIR / os.getenv("EVIDENCE_DIR", "evidence")
LOGS_DIR = BASE_DIR / os.getenv("LOGS_DIR", "logs")
OUTPUT_DIR = Path.home() / "Desktop" / "tjm-project"
