from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"
CONFIG_DIR = BACKEND_DIR / "config"
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server & security
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_base_url: str = "http://localhost:8000"
    app_access_pin: str = "2026"
    session_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    sync_api_key: str = "hust-drl-sync-change-me"
    demo_mode: bool = True
    database_path: str = str(DATA_DIR / "hust_drl_radar.db")
    browser_profile_dir: str = str(DATA_DIR / "browser_profile")

    # iCTSV credentials (Mode A - kept strictly in local .env, never returned by API)
    ictsv_username: str = ""
    ictsv_password: str = ""
    ictsv_base_url: str = "https://ctsv.hust.edu.vn"

    # Watcher intervals
    datve_interval_sec: int = 180
    hoatdong_interval_min: int = 5
    criteria_interval_min: int = 60
    enable_scheduler: bool = True

    # Filter & quiet hours defaults
    count_pending_as_owned: bool = True
    min_notify_points: int = 1
    auto_notify_hoatdong: bool = True
    slot_alert_threshold: int = 15
    quiet_hours_enabled: bool = True
    quiet_hours_start: str = "23:00"
    quiet_hours_end: str = "06:30"
    bypass_quiet_for_datve: bool = True
    timezone: str = "Asia/Ho_Chi_Minh"

    # Notification channels (anti-delay multi-channel)
    ntfy_enabled: bool = False
    ntfy_server: str = "https://ntfy.sh"
    ntfy_topic: str = ""

    pushplus_enabled: bool = False
    pushplus_token: str = ""

    wxpusher_enabled: bool = False
    wxpusher_app_token: str = ""
    wxpusher_uid: str = ""

    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @field_validator(
        "demo_mode",
        "enable_scheduler",
        "count_pending_as_owned",
        "auto_notify_hoatdong",
        "quiet_hours_enabled",
        "bypass_quiet_for_datve",
        "ntfy_enabled",
        "pushplus_enabled",
        "wxpusher_enabled",
        "telegram_enabled",
        mode="before",
    )
    @classmethod
    def _empty_str_to_false(cls, v):
        if v is None or (isinstance(v, str) and v.strip() == ""):
            return False
        return v

    @field_validator("ntfy_server", mode="before")
    @classmethod
    def _default_ntfy_server(cls, v):
        if v is None or (isinstance(v, str) and v.strip() == ""):
            return "https://ntfy.sh"
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    return settings
