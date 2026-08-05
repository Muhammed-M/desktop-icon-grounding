"""
config.py — centralised settings loaded dynamically from .env

How Pydantic BaseSettings works:
1. It looks for variables defined in `.env` (e.g. PLANNER_MODEL, GEMINI_API_KEY).
2. If found in `.env`, it uses the value from `.env`.
3. The default values below (e.g. = "gemini-2.5-flash-lite...") act ONLY as fallbacks
   if the variable is missing from `.env`.
"""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Ensure .env is located at the project root directory regardless of current working directory
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE if ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Gemini API ──────────────────────────────────────────────────────────────
    gemini_api_key: str

    # Free-tier model selection (Overridden by PLANNER_MODEL & VALIDATOR_MODEL in .env)
    planner_model: str = "gemini-2.5-flash-lite-preview-06-17"
    validator_model: str = "gemini-2.0-flash-lite"

    # ── Grounding Parameters (Overridden by .env) ───────────────────────────────
    crop_size: int = 640
    dilation_px: int = 20
    max_depth: int = 3
    nms_iou_threshold: float = 0.5

    # ── Action & Window Controls (Overridden by .env) ───────────────────────────
    type_method: str = "clipboard"
    action_pause: float = 0.3
    window_timeout: int = 10

    # ── Output Paths (Overridden by .env) ───────────────────────────────────────
    evidence_dir: Path = Path("evidence")
    logs_dir: Path = Path("logs")


# Singleton — instantiated once, automatically reading .env
settings = Settings()
