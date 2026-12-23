"""/dat-ve live ticket watcher with content_hash deduplication & quiet-hours bypass."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from ..database import Database, utc_now_iso
from .notifier import MultiChannelNotifier, format_datve_alert, is_in_quiet_hours


def compute_event_hash(event: dict[str, Any]) -> str:
    canonical = json.dumps(
        {
            "title": (event.get("title") or "").strip(),
            "status": (event.get("status") or "").strip(),
            "time_text": (event.get("time_text") or "").strip(),
            "location": (event.get("location") or "").strip(),
            "remaining_slots": event.get("remaining_slots"),
            "total_slots": event.get("total_slots"),
            "category": event.get("category", "upcoming"),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _is_open_status(status: str) -> bool:
    low = (status or "").lower()
    return any(k in low for k in ("đang mở", "mở đăng ký", "còn vé", "đặt vé", "open"))


async def process_ticket_events_scan(
    db: Database,
    notifier: MultiChannelNotifier,
    fetched_events: list[dict[str, Any]],
    *,
    now_local: datetime | None = None,
    tz_name: str = "Asia/Ho_Chi_Minh",
    allow_initial_seed_silent: bool = False,
) -> dict[str, Any]:
    """Compare live /dat-ve events against DB and alert on new/opened/low-slot drops."""
    cfg = db.get_runtime_config()
    slot_threshold = int(cfg.get("slot_alert_threshold", 15))
    quiet_enabled = bool(cfg.get("quiet_hours_enabled", True))
    quiet_start = str(cfg.get("quiet_hours_start", "23:00"))
    quiet_end = str(cfg.get("quiet_hours_end", "06:30"))
    bypass_quiet = bool(cfg.get("bypass_quiet_for_datve", True))

    in_quiet = is_in_quiet_hours(now_local, quiet_start, quiet_end, quiet_enabled, tz_name)
    now_iso = utc_now_iso()

    with db.connect() as conn:
        existing_rows = conn.execute("SELECT * FROM ticket_events").fetchall()
        existing_map = {r["event_id"]: dict(r) for r in existing_rows}

    is_empty = len(existing_map) == 0
    notified = 0
    queued = 0
    new_count = 0

    for ev in fetched_events:
        eid = str(ev["event_id"])
        chash = compute_event_hash(ev)
        status = ev.get("status") or ""
        category = ev.get("category") or "upcoming"
        rem = ev.get("remaining_slots")
        tot = ev.get("total_slots")

        prev = existing_map.get(eid)
        notify_reason: str | None = None
        low_slot_alerted = bool(prev["low_slot_alerted"]) if prev else False

        if prev is None:
            new_count += 1
            if not (is_empty and allow_initial_seed_silent) and category == "upcoming":
                notify_reason = "opened" if _is_open_status(status) else "new"
        else:
            prev_open = _is_open_status(prev.get("status", ""))
            now_open = _is_open_status(status)
            if not prev_open and now_open and category == "upcoming":
                notify_reason = "opened"
            elif (
                category == "upcoming"
                and now_open
                and rem is not None
                and 0 < int(rem) <= slot_threshold
                and not low_slot_alerted
            ):
                notify_reason = "low_slots"
                low_slot_alerted = True

        last_notified_hash = prev["last_notified_hash"] if prev else ""
        if notify_reason and chash == last_notified_hash and notify_reason != "low_slots":
            notify_reason = None

        if notify_reason:
            title, body = format_datve_alert(ev, notify_reason)
            url = ev.get("url") or "https://ctsv.hust.edu.vn/dat-ve"
            if in_quiet and not bypass_quiet:
                db.enqueue_notification(
                    ref_id=eid,
                    title=title,
                    body=body,
                    url=url,
                    priority=5,
                    tags="rotating_light,ticket",
                    effective_gain=0.0,
                    event_type="dat_ve",
                )
                queued += 1
            else:
                await notifier.send_multi(
                    event_type="dat_ve",
                    ref_id=eid,
                    title=title,
                    body=body,
                    url=url,
                    priority=5,
                    tags="rotating_light,ticket",
                    action_label="Đặt vé ngay",
                )
                notified += 1
            last_notified_hash = chash

        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO ticket_events (
                    event_id, title, time_text, location, status, remaining_slots, total_slots,
                    url, image_url, category, content_hash, last_notified_hash, low_slot_alerted,
                    is_demo, raw_json, first_seen_at, last_seen_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    title = excluded.title,
                    time_text = excluded.time_text,
                    location = excluded.location,
                    status = excluded.status,
                    remaining_slots = excluded.remaining_slots,
                    total_slots = excluded.total_slots,
                    url = excluded.url,
                    image_url = excluded.image_url,
                    category = excluded.category,
                    content_hash = excluded.content_hash,
                    last_notified_hash = excluded.last_notified_hash,
                    low_slot_alerted = excluded.low_slot_alerted,
                    is_demo = excluded.is_demo,
                    raw_json = excluded.raw_json,
                    last_seen_at = excluded.last_seen_at
                """,
                (
                    eid,
                    ev.get("title", ""),
                    ev.get("time_text", ""),
                    ev.get("location", ""),
                    status,
                    rem,
                    tot,
                    ev.get("url", "https://ctsv.hust.edu.vn/dat-ve"),
                    ev.get("image_url", ""),
                    category,
                    chash,
                    last_notified_hash,
                    int(low_slot_alerted),
                    int(bool(ev.get("is_demo", False))),
                    json.dumps(ev.get("raw", {}), ensure_ascii=False),
                    prev["first_seen_at"] if prev else now_iso,
                    now_iso,
                ),
            )

    return {
        "total": len(fetched_events),
        "new": new_count,
        "notified": notified,
        "queued": queued,
        "quiet_hours": in_quiet,
        "bypassed_quiet": in_quiet and bypass_quiet,
    }
