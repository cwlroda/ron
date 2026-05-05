"""Settings + the Singapore TZ helper. All day-bucketing in the app goes through `now_sgt()` / `today_sgt()`."""

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

SG_TZ = ZoneInfo("Asia/Singapore")
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    garmin_email: str = ""
    garmin_password: str = ""
    garmin_token_dir: str = ""

    claude_bin: str = "claude"
    coach_mode: str = "fake"

    ron_db_path: str = "./data/ron.db"
    ron_runs_dir: str = "./runs"

    open_meteo_lat: float = 1.3521
    open_meteo_lon: float = 103.8198

    auto_pause_distance_tolerance_pct: float = 25.0
    auto_pause_duration_tolerance_min: float = 20.0
    auto_pause_consecutive_misses: int = 2

    @property
    def db_url(self) -> str:
        path = Path(self.ron_db_path)
        if not path.is_absolute():
            path = REPO_ROOT / path
        return f"sqlite:///{path}"

    @property
    def runs_dir(self) -> Path:
        path = Path(self.ron_runs_dir)
        if not path.is_absolute():
            path = REPO_ROOT / path
        return path


_settings: Settings | None = None


def settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def now_sgt() -> datetime:
    return datetime.now(SG_TZ)


def today_sgt() -> date:
    return now_sgt().date()
