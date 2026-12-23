"""Unit tests for the Upcoming Activity Reminder system."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from backend.database import Database
from backend.engine.time_utils import VN_TZ, parse_vn_datetime, parse_vn_range
from backend.watcher.notifier import MultiChannelNotifier
from backend.watcher.reminder_watcher import process_upcoming_reminders


@pytest.fixture
def rem_db(tmp_path) -> Database:
    db = Database(tmp_path / "rem_test.db")
    db.set_setting("reminders_enabled", True)
    db.set_setting("reminder_tiers", ["24h", "2h", "30m"])
    db.set_setting("quiet_hours_enabled", True)
    db.set_setting("quiet_hours_start", "23:00")
    db.set_setting("quiet_hours_end", "06:30")
    db.set_setting("bypass_quiet_for_urgent_reminders", True)
    return db


def _make_fake_notifier(db: Database):
    sent: list[dict] = []

    class FakeNotifier(MultiChannelNotifier):
        async def send_multi(self, **kwargs):
            sent.append(kwargs)
            return {"status": "sent", "channels": [{"channel": "ntfy", "ok": True}], "delivered_count": 1}

    return FakeNotifier(db), sent


def test_vietnamese_datetime_parsing_is_utc7_regardless_of_host():
    s, e = parse_vn_range("07:00 25/12/2026 - 15:00 25/12/2026")
    assert s is not None and e is not None
    assert s.tzinfo == VN_TZ
    assert (s.year, s.month, s.day, s.hour, s.minute) == (2026, 12, 25, 7, 0)
    assert (e.year, e.month, e.day, e.hour, e.minute) == (2026, 12, 25, 15, 0)
    # 07:00 ICT == 00:00 UTC
    assert s.astimezone(ZoneInfo("UTC")).hour == 0

    s2, e2 = parse_vn_range("25/12/2026 08:30 - 11:30")
    assert s2 is not None and e2 is not None
    assert (s2.hour, s2.minute, e2.hour, e2.minute) == (8, 30, 11, 30)

    iso_dt = parse_vn_datetime("2026-12-25T07:00:00+07:00")
    assert iso_dt is not None and iso_dt.hour == 7


@pytest.mark.asyncio
async def test_reminder_tiers_fire_once_each_and_never_duplicate(rem_db: Database):
    notifier, sent = _make_fake_notifier(rem_db)
    start = datetime(2026, 12, 25, 14, 0, tzinfo=VN_TZ)
    rem_db.upsert_registered_activity(
        {
            "activity_id": "act-1",
            "title": "Hội thảo AI",
            "location": "Hội trường C2",
            "start_at_iso": start.isoformat(),
            "end_at_iso": (start + timedelta(hours=2)).isoformat(),
            "points_hint": 4,
            "reg_status": "REGISTERED_UPCOMING",
        }
    )

    # 30 hours before -> nothing fires
    r0 = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(hours=30))
    assert r0["sent"] == 0 and len(sent) == 0

    # 20 hours before -> 24h tier fires ONCE
    r1 = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(hours=20))
    assert r1["sent"] == 1 and "24 giờ" in sent[-1]["title"]
    # Repeat 5 min later -> NO duplicate
    r1b = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(hours=19, minutes=55))
    assert r1b["sent"] == 0 and len(sent) == 1

    # 1h45m before -> 2h tier fires ONCE with Priority 5
    r2 = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(minutes=105))
    assert r2["sent"] == 1 and "2 giờ" in sent[-1]["title"] and sent[-1]["priority"] == 5
    r2b = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(minutes=100))
    assert r2b["sent"] == 0 and len(sent) == 2

    # 25 min before -> 30m tier fires ONCE with Priority 5
    r3 = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(minutes=25))
    assert r3["sent"] == 1 and "30 phút" in sent[-1]["title"] and sent[-1]["priority"] == 5
    r3b = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(minutes=20))
    assert r3b["sent"] == 0 and len(sent) == 3


@pytest.mark.asyncio
async def test_catchup_guard_sends_only_closest_tier(rem_db: Database):
    notifier, sent = _make_fake_notifier(rem_db)
    start = datetime(2026, 12, 25, 16, 0, tzinfo=VN_TZ)
    rem_db.upsert_registered_activity(
        {
            "activity_id": "act-late-reg",
            "title": "Workshop gấp",
            "start_at_iso": start.isoformat(),
            "end_at_iso": (start + timedelta(hours=2)).isoformat(),
            "reg_status": "REGISTERED_UPCOMING",
        }
    )

    # User registered only 90 min before start -> MUST fire ONLY 2h (suppress 24h!)
    r = await process_upcoming_reminders(rem_db, notifier, now_local=start - timedelta(minutes=90))
    assert r["sent"] == 1
    assert r["suppressed"] == 1
    assert len(sent) == 1
    assert "2 giờ" in sent[0]["title"]
    assert rem_db.has_sent_reminder("act-late-reg", "24h", start.isoformat()) is True


@pytest.mark.asyncio
async def test_reschedule_rearms_reminders(rem_db: Database):
    notifier, sent = _make_fake_notifier(rem_db)
    start_v1 = datetime(2026, 12, 25, 14, 0, tzinfo=VN_TZ)
    rem_db.upsert_registered_activity(
        {
            "activity_id": "act-resched",
            "title": "Sự kiện đổi lịch",
            "start_at_iso": start_v1.isoformat(),
            "end_at_iso": (start_v1 + timedelta(hours=2)).isoformat(),
            "reg_status": "REGISTERED_UPCOMING",
        }
    )
    await process_upcoming_reminders(rem_db, notifier, now_local=start_v1 - timedelta(minutes=90))
    assert len(sent) == 1

    # BTC reschedules event to next day -> reminders re-arm cleanly!
    start_v2 = datetime(2026, 12, 26, 14, 0, tzinfo=VN_TZ)
    rem_db.upsert_registered_activity(
        {
            "activity_id": "act-resched",
            "title": "Sự kiện đổi lịch",
            "start_at_iso": start_v2.isoformat(),
            "end_at_iso": (start_v2 + timedelta(hours=2)).isoformat(),
            "reg_status": "REGISTERED_UPCOMING",
        },
        respect_manual=False,
    )
    r2 = await process_upcoming_reminders(rem_db, notifier, now_local=start_v2 - timedelta(minutes=90))
    assert r2["sent"] == 1
    assert len(sent) == 2


@pytest.mark.asyncio
async def test_past_event_transitions_to_pending_proof(rem_db: Database):
    notifier, sent = _make_fake_notifier(rem_db)
    start = datetime(2026, 12, 20, 8, 0, tzinfo=VN_TZ)
    rem_db.upsert_registered_activity(
        {
            "activity_id": "act-past",
            "title": "Sự kiện đã xong",
            "start_at_iso": start.isoformat(),
            "end_at_iso": (start + timedelta(hours=2)).isoformat(),
            "reg_status": "REGISTERED_UPCOMING",
        }
    )

    r = await process_upcoming_reminders(rem_db, notifier, now_local=start + timedelta(hours=5))
    assert r["sent"] == 0
    assert r["transitioned"] == 1
    assert len(sent) == 0
    items = rem_db.list_registered_activities()
    assert items[0]["reg_status"] == "PENDING_PROOF"


@pytest.mark.asyncio
async def test_quiet_hours_for_24h_vs_urgent_bypass(rem_db: Database):
    notifier, sent = _make_fake_notifier(rem_db)

    # Event at 07:00 ICT; at 05:30 ICT (inside quiet hours 23:00-06:30), 2h urgent MUST bypass!
    start_early = datetime(2026, 12, 25, 7, 0, tzinfo=VN_TZ)
    rem_db.upsert_registered_activity(
        {
            "activity_id": "act-early",
            "title": "Chào cờ sáng",
            "start_at_iso": start_early.isoformat(),
            "end_at_iso": (start_early + timedelta(hours=2)).isoformat(),
            "reg_status": "REGISTERED_UPCOMING",
        }
    )
    now_night = datetime(2026, 12, 25, 5, 30, tzinfo=VN_TZ)
    r_urg = await process_upcoming_reminders(rem_db, notifier, now_local=now_night)
    assert r_urg["sent"] == 1 and r_urg["queued"] == 0
    assert sent[0]["priority"] == 5

    # Event at 23:00 next day; at 01:00 ICT (22h ahead, inside quiet hours), 24h tier MUST queue!
    start_later = datetime(2026, 12, 26, 23, 0, tzinfo=VN_TZ)
    rem_db.upsert_registered_activity(
        {
            "activity_id": "act-24h-quiet",
            "title": "Hội thảo tối mai",
            "start_at_iso": start_later.isoformat(),
            "end_at_iso": (start_later + timedelta(hours=2)).isoformat(),
            "reg_status": "REGISTERED_UPCOMING",
        }
    )
    now_1am = datetime(2026, 12, 26, 1, 0, tzinfo=VN_TZ)
    r_q = await process_upcoming_reminders(rem_db, notifier, now_local=now_1am)
    assert r_q["queued"] == 1 and r_q["sent"] == 0
    assert len(rem_db.list_pending_queue()) == 1
