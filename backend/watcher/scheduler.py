"""APScheduler background watcher orchestration with jitter, backoff, and Doze test."""
from __future__ import annotations

import asyncio
import logging
import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from ..config import get_settings
from ..database import Database, utc_now_iso
from ..providers.auth_manager import ICTSVAuthManager
from ..providers.datve_provider import DatVeProvider
from ..providers.ictsv_provider import HoatDongProvider
from .datve_watcher import process_ticket_events_scan
from .hoatdong_watcher import process_activities_scan
from .notifier import MultiChannelNotifier
from .reminder_watcher import process_upcoming_reminders

logger = logging.getLogger(__name__)


class RadarScheduler:
    def __init__(
        self,
        db: Database,
        notifier: MultiChannelNotifier,
        datve_provider: DatVeProvider,
        hoatdong_provider: HoatDongProvider,
        auth_manager: ICTSVAuthManager,
    ) -> None:
        self.db = db
        self.notifier = notifier
        self.datve_provider = datve_provider
        self.hoatdong_provider = hoatdong_provider
        self.auth_manager = auth_manager
        self.settings = get_settings()
        self.scheduler = AsyncIOScheduler(timezone=self.settings.timezone)
        self._running = False
        self._backoff_state: dict[str, int] = {"datve": 0, "hoatdong": 0}

    def start(self) -> None:
        if self._running:
            return
        self._configure_jobs()
        self.scheduler.start()
        self._running = True
        logger.info("RadarScheduler started.")

    def shutdown(self) -> None:
        if self._running:
            self.scheduler.shutdown(wait=False)
            self._running = False

    def _configure_jobs(self) -> None:
        cfg = self.db.get_runtime_config()
        datve_sec = max(60, int(cfg.get("datve_interval_sec", 180)))
        hoatdong_min = max(3, int(cfg.get("hoatdong_interval_min", 5)))
        criteria_min = max(15, int(cfg.get("criteria_interval_min", 60)))
        quiet_end = str(cfg.get("quiet_hours_end", "06:30"))
        try:
            eh, em = (int(x) for x in quiet_end.split(":"))
        except ValueError:
            eh, em = 6, 30

        self.scheduler.add_job(
            self.run_datve_job,
            trigger=IntervalTrigger(seconds=datve_sec, jitter=15),
            id="datve_watcher",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.add_job(
            self.run_hoatdong_job,
            trigger=IntervalTrigger(minutes=hoatdong_min, jitter=15),
            id="hoatdong_watcher",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.add_job(
            self.run_criteria_job,
            trigger=IntervalTrigger(minutes=criteria_min, jitter=30),
            id="criteria_refresh",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.add_job(
            self.run_digest_flush,
            trigger=CronTrigger(hour=eh, minute=em, timezone=self.settings.timezone),
            id="morning_digest",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.add_job(
            self.run_reminder_job,
            trigger=IntervalTrigger(minutes=5, jitter=10),
            id="reminder_watcher",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    def reschedule(self) -> None:
        if self._running:
            self._configure_jobs()

    async def run_datve_job(self, *, manual: bool = False) -> dict[str, Any]:
        if not manual and self._backoff_state["datve"] > 0:
            delay = min(60, 2 ** self._backoff_state["datve"] + random.uniform(0, 3))
            await asyncio.sleep(delay)

        try:
            events, mode = await self.datve_provider.fetch_events()
            if mode in ("token_expired", "requires_office365_token"):
                self.db.update_sync_status(
                    "dat_ve",
                    success=False,
                    items_count=0,
                    error="Token /dat-ve đã hết hạn — cần gia hạn phiên Office 365",
                    mode_used=mode,
                )
                return {"total": 0, "new": 0, "notified": 0, "mode_used": mode}

            result = await process_ticket_events_scan(
                self.db,
                self.notifier,
                events,
                tz_name=self.settings.timezone,
                allow_initial_seed_silent=False,
            )
            self._backoff_state["datve"] = 0
            self.db.update_sync_status(
                "dat_ve",
                success=True,
                items_count=len(events),
                error=None,
                mode_used=mode,
            )
            return {**result, "mode_used": mode}
        except Exception as exc:
            self._backoff_state["datve"] = min(6, self._backoff_state["datve"] + 1)
            logger.exception("dat-ve watcher failed: %s", exc)
            self.db.update_sync_status("dat_ve", success=False, error=str(exc), mode_used="error")
            return {"error": str(exc), "notified": 0, "total": 0}

    async def run_hoatdong_job(self, *, manual: bool = False) -> dict[str, Any]:
        if not manual and self._backoff_state["hoatdong"] > 0:
            delay = min(60, 2 ** self._backoff_state["hoatdong"] + random.uniform(0, 3))
            await asyncio.sleep(delay)

        try:
            activities, mode = await self.hoatdong_provider.fetch_activities(notifier=self.notifier)
            if activities:
                result = await process_activities_scan(
                    self.db, self.notifier, activities, tz_name=self.settings.timezone
                )
            else:
                result = {"mode": mode, "total": 0, "notified": 0, "queued": 0, "skipped": 0}
            self._backoff_state["hoatdong"] = 0
            self.db.update_sync_status(
                "hoat_dong",
                success=mode not in ("auth_failed",),
                items_count=len(activities),
                error=None if mode not in ("auth_failed", "paused_auth") else mode,
                mode_used=mode,
            )
            return {**result, "mode_used": mode}
        except Exception as exc:
            self._backoff_state["hoatdong"] = min(6, self._backoff_state["hoatdong"] + 1)
            logger.exception("hoat-dong watcher failed: %s", exc)
            self.db.update_sync_status("hoat_dong", success=False, error=str(exc), mode_used="error")
            return {"error": str(exc), "notified": 0, "total": 0}

    async def run_criteria_job(self) -> dict[str, Any]:
        try:
            criteria, mode = await self.hoatdong_provider.fetch_personal_criteria(notifier=self.notifier)
            for c in criteria:
                self.db.upsert_criterion(c, respect_manual_override=True)
            self.db.update_sync_status(
                "criteria",
                success=mode not in ("auth_failed", "auth_expired_or_empty"),
                items_count=len(criteria),
                error=None if mode not in ("auth_failed", "paused_auth", "auth_expired_or_empty") else mode,
                mode_used=mode,
            )
            reg_items, reg_mode = await self.hoatdong_provider.fetch_registered_activities()
            for r in reg_items:
                self.db.upsert_registered_activity(r, respect_manual=True)
            self.db.update_sync_status(
                "registered",
                success=reg_mode not in ("auth_expired",),
                items_count=len(reg_items),
                error=None if reg_mode != "auth_expired" else "Phiên iCTSV đã hết hạn",
                mode_used=reg_mode,
            )
            return {"total": len(criteria), "mode_used": mode, "registered": len(reg_items), "reg_mode": reg_mode}
        except Exception as exc:
            logger.exception("criteria refresh failed: %s", exc)
            self.db.update_sync_status("criteria", success=False, error=str(exc), mode_used="error")
            return {"error": str(exc), "total": 0}

    async def run_digest_flush(self) -> dict[str, Any]:
        return await self.notifier.flush_morning_digest()

    async def run_reminder_job(self) -> dict[str, Any]:
        try:
            return await process_upcoming_reminders(
                self.db, self.notifier, tz_name=self.settings.timezone
            )
        except Exception as exc:
            logger.exception("reminder watcher failed: %s", exc)
            return {"error": str(exc), "checked": 0, "sent": 0}

    def schedule_delayed_test(self, delay_minutes: int = 15) -> dict[str, Any]:
        job_id = f"delayed-test-{uuid.uuid4().hex[:8]}"
        now = datetime.now(ZoneInfo(self.settings.timezone))
        fire_at = now + timedelta(minutes=delay_minutes)
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO scheduled_tests (job_id, delay_minutes, scheduled_at, fire_at, status)
                VALUES (?, ?, ?, ?, 'scheduled')
                """,
                (job_id, delay_minutes, now.isoformat(), fire_at.isoformat()),
            )

        self.scheduler.add_job(
            self._fire_delayed_test,
            trigger=DateTrigger(run_date=fire_at),
            id=job_id,
            kwargs={"job_id": job_id, "delay_minutes": delay_minutes},
            replace_existing=True,
        )
        return {
            "job_id": job_id,
            "delay_minutes": delay_minutes,
            "scheduled_at": now.isoformat(),
            "fire_at": fire_at.isoformat(),
            "status": "scheduled",
        }

    async def _fire_delayed_test(self, job_id: str, delay_minutes: int) -> None:
        title = f"[TEST DOZE {delay_minutes}P] Thông báo khóa màn hình thành công"
        body = (
            f"• Kiểm tra chống ngủ đông sau {delay_minutes} phút.\n"
            f"• Thời điểm nhận: {datetime.now(ZoneInfo(self.settings.timezone)).strftime('%H:%M:%S %d/%m/%Y')}\n"
            "• Nếu bạn thấy thông báo này khi màn hình đang tắt, cấu hình nhận tin trên máy đã chuẩn!"
        )
        await self.notifier.send_multi(
            event_type="test",
            ref_id=job_id,
            title=title,
            body=body,
            url=self.settings.app_base_url,
            priority=5,
            tags="white_check_mark,bell",
            action_label="Mở HUST ĐRL Radar",
        )
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE scheduled_tests SET status = 'fired' WHERE job_id = ?", (job_id,)
            )

    def get_active_delayed_tests(self) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scheduled_tests ORDER BY scheduled_at DESC LIMIT 10"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_next_run_times(self) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for jid in ("datve_watcher", "hoatdong_watcher", "criteria_refresh", "morning_digest", "reminder_watcher"):
            job = self.scheduler.get_job(jid) if self._running else None
            out[jid] = job.next_run_time.isoformat() if job and job.next_run_time else None
        return out
