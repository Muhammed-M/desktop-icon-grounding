"""
config.py — centralised settings loaded directly from .env

Every variable in this class is strictly required and populated directly
from the corresponding key in the `.env` file.
"""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Path to the .env file at the project root
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Gemini API ──────────────────────────────────────────────────────────────
    gemini_api_key: str

    # ── Models (Loaded directly from PLANNER_MODEL & VALIDATOR_MODEL in .env) ──
    planner_model: str
    validator_model: str

    # ── Grounding Parameters (Loaded directly from .env) ───────────────────────
    crop_size: int
    dilation_px: int
    max_depth: int
    nms_iou_threshold: float

    # ── Action & Window Controls (Loaded directly from .env) ───────────────────
    type_method: str
    action_pause: float
    window_timeout: int

    # ── Output Paths (Loaded directly from .env) ───────────────────────────────
    evidence_dir: Path
    logs_dir: Path


# Singleton instance — dynamically reads .env on import
settings = Settings()
