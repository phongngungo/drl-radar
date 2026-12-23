"""Upcoming Activity Reminder engine (shared by APScheduler and GitHub Actions run_once).

Rules:
- Evaluates ONLY activities with reg_status='REGISTERED_UPCOMING' and not reminder_muted.
- Timezone-strict comparisons in Asia/Ho_Chi_Minh (UTC+7).
- Auto-transitions finished events (end_at < now_vn, or start_at + 4h < now_vn) -> PENDING_PROOF.
- Configurable milestone tiers: 3d (4320m), 24h (1440m), 2h (120m), 30m (30m).
- Catch-up guard: if multiple milestones were crossed at once (e.g., user registered 90m before
  start), sends ONLY the single closest relevant tier and silently suppresses earlier ones.
- Reschedule re-arm: unique key is (activity_id, tier, scheduled_start_iso), so if BTC moves
  the start time, reminders re-arm cleanly.
- Quiet hours: 3d/24h respect quiet hours (queued for morning digest); 2h/30m urgent reminders
  use Priority 5 and bypass quiet hours by default.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ..database import Database
from ..engine.time_utils import VN_TZ, now_vn, parse_vn_datetime
from .notifier import MultiChannelNotifier, format_reminder_alert, is_in_quiet_hours

TIER_MINUTES: dict[str, int] = {
    "3d": 4320,
    "24h": 1440,
    "2h": 120,
    "30m": 30,
}

URGENT_TIERS = {"2h", "30m"}


async def process_upcoming_reminders(
    db: Database,
    notifier: MultiChannelNotifier,
    *,
    now_local: datetime | None = None,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> dict[str, int]:
    cfg = db.get_runtime_config()
    enabled = bool(cfg.get("reminders_enabled", True))
    raw_tiers = cfg.get("reminder_tiers") or ["24h", "2h", "30m"]
    active_tiers = sorted(
        [t for t in raw_tiers if t in TIER_MINUTES],
        key=lambda t: TIER_MINUTES[t],  # smallest (closest) first!
    )
    quiet_enabled = bool(cfg.get("quiet_hours_enabled", True))
    quiet_start = str(cfg.get("quiet_hours_start", "23:00"))
    quiet_end = str(cfg.get("quiet_hours_end", "06:30"))
    bypass_urgent = bool(cfg.get("bypass_quiet_for_urgent_reminders", True))

    now = (now_local.astimezone(VN_TZ) if now_local else now_vn())
    in_quiet = is_in_quiet_hours(now, quiet_start, quiet_end, quiet_enabled, tz_name)

    upcoming = db.list_registered_activities(status_filter="REGISTERED_UPCOMING")
    checked = 0
    sent = 0
    queued = 0
    transitioned = 0
    suppressed = 0

    for act in upcoming:
        aid = act["activity_id"]
        start_dt = parse_vn_datetime(act.get("start_at_iso"))
        end_dt = parse_vn_datetime(act.get("end_at_iso"))
        if not start_dt:
            continue

        # Auto-transition finished activities -> PENDING_PROOF
        cutoff = end_dt if end_dt else (start_dt + timedelta(hours=4))
        if cutoff < now:
            db.set_registered_status(aid, reg_status="PENDING_PROOF")
            transitioned += 1
            continue

        checked += 1
        if not enabled or act.get("reminder_muted"):
            continue

        minutes_until = (start_dt - now).total_seconds() / 60.0
        if minutes_until <= 0:
            continue

        sched_iso = start_dt.isoformat()

        # Find ALL crossed tiers (0 < minutes_until <= tier_minutes)
        crossed = [t for t in active_tiers if minutes_until <= TIER_MINUTES[t]]
        if not crossed:
            continue

        # Closest relevant tier (e.g., 2h when 90m remain, NOT 24h)
        target_tier = crossed[0]
        earlier_tiers = crossed[1:]

        # Silently suppress earlier un-sent tiers so we never double-ping
        for et in earlier_tiers:
            if not db.has_sent_reminder(aid, et, sched_iso):
                db.record_sent_reminder(aid, et, sched_iso, status="suppressed_catchup")
                suppressed += 1

        if db.has_sent_reminder(aid, target_tier, sched_iso):
            continue

        is_urgent = target_tier in URGENT_TIERS
        priority = 5 if is_urgent else 4
        tags = "alarm_clock,calendar" if is_urgent else "calendar,bell"
        title, body = format_reminder_alert(act, target_tier)
        url = act.get("url") or "https://ctsv.hust.edu.vn/hoat-dong"

        if in_quiet and not (is_urgent and bypass_urgent):
            db.enqueue_notification(
                ref_id=f"rem-{aid}-{target_tier}",
                title=title,
                body=body,
                url=url,
                priority=priority,
                tags=tags,
                effective_gain=float(act.get("points_hint", 0.0)),
                event_type="reminder",
            )
            db.record_sent_reminder(aid, target_tier, sched_iso, status="queued")
            queued += 1
        else:
            await notifier.send_multi(
                event_type="reminder",
                ref_id=f"rem-{aid}-{target_tier}",
                title=title,
                body=body,
                url=url,
                priority=priority,
                tags=tags,
                action_label="Mở trên CTSV",
            )
            db.record_sent_reminder(aid, target_tier, sched_iso, status="sent")
            sent += 1

    return {
        "checked": checked,
        "sent": sent,
        "queued": queued,
        "transitioned": transitioned,
        "suppressed": suppressed,
    }
