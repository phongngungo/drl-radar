from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


CriterionStatus = Literal["MISSING", "PENDING", "EARNED"]
RegistrationStatus = Literal["REGISTERED_UPCOMING", "PENDING_PROOF", "APPROVED", "REJECTED"]


class RegisterStatusUpdate(BaseModel):
    reg_status: RegistrationStatus | None = None
    reminder_muted: bool | None = None


class PinLoginRequest(BaseModel):
    pin: str = Field(..., min_length=1, max_length=32)


class CriterionStatusUpdate(BaseModel):
    status: CriterionStatus


class SettingsUpdateRequest(BaseModel):
    demo_mode: bool | None = None
    count_pending_as_owned: bool | None = None
    min_notify_points: int | None = Field(default=None, ge=0, le=30)
    auto_notify_hoatdong: bool | None = None
    slot_alert_threshold: int | None = Field(default=None, ge=1, le=500)
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    bypass_quiet_for_datve: bool | None = None
    reminders_enabled: bool | None = None
    reminder_tiers: list[str] | None = None
    bypass_quiet_for_urgent_reminders: bool | None = None
    hoatdong_interval_min: int | None = Field(default=None, ge=3, le=60)
    datve_interval_sec: int | None = Field(default=None, ge=60, le=900)
    criteria_interval_min: int | None = Field(default=None, ge=15, le=360)
    target_score: int | None = Field(default=None, ge=50, le=100)

    ntfy_enabled: bool | None = None
    ntfy_server: str | None = None
    ntfy_topic: str | None = None

    pushplus_enabled: bool | None = None
    pushplus_token: str | None = None

    wxpusher_enabled: bool | None = None
    wxpusher_app_token: str | None = None
    wxpusher_uid: str | None = None

    telegram_enabled: bool | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None


class DelayedTestRequest(BaseModel):
    delay_minutes: int = Field(default=15, ge=1, le=60)


class SyncImportPayload(BaseModel):
    source: str = "tampermonkey"
    url: str = ""
    activities: list[dict[str, Any]] = Field(default_factory=list)
    criteria: list[dict[str, Any]] = Field(default_factory=list)
    groups: list[dict[str, Any]] = Field(default_factory=list)
    raw_payloads: list[dict[str, Any]] = Field(default_factory=list)


class PlanRequest(BaseModel):
    target_score: int = Field(default=90, ge=1, le=100)
