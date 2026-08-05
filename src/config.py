"""
config.py — centralised settings loaded from .env
All modules import from here; no module reads os.environ directly.
"""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # ── Gemini API ──────────────────────────────────────────────────────────────
    gemini_api_key: str

    # Free-tier: split workload across two models to spread rate limits
    planner_model: str = "gemini-2.5-flash-lite-preview-06-17"   # Planner + Grounder
    validator_model: str = "gemini-2.0-flash-lite"                # Validator only

    # ── Grounding ───────────────────────────────────────────────────────────────
    crop_size: int = 640          # px — square crop for re-grounding
    dilation_px: int = 20         # px — pad candidate box before cropping
    max_depth: int = 3            # ScreenSeekeR recursion limit
    nms_iou_threshold: float = 0.5

    # ── Actions ─────────────────────────────────────────────────────────────────
    type_method: str = "clipboard"   # "clipboard" | "keystrokes"
    action_pause: float = 0.3        # seconds between pyautogui calls
    window_timeout: int = 10         # seconds to wait for app window

    # ── Paths ───────────────────────────────────────────────────────────────────
    evidence_dir: Path = Path("evidence")
    logs_dir: Path = Path("logs")


# Singleton — import this everywhere
settings = Settings()
