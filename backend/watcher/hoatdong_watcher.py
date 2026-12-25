"""/hoat-dong watcher with strict baseline seeding & missing-criteria alert gate."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..database import Database, utc_now_iso
from ..engine.drl_solver import compute_group_summary, evaluate_activity
from .notifier import MultiChannelNotifier, format_hoatdong_alert, is_in_quiet_hours


async def process_activities_scan(
    db: Database,
    notifier: MultiChannelNotifier,
    fetched_activities: list[dict[str, Any]],
    *,
    now_local: datetime | None = None,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> dict[str, Any]:
    """Process a batch of /hoat-dong activities with baseline seeding and quiet hours."""
    cfg = db.get_runtime_config()
    count_pending = bool(cfg.get("count_pending_as_owned", True))
    min_notify_points = float(cfg.get("min_notify_points", 1))
    auto_notify = bool(cfg.get("auto_notify_hoatdong", True))
    quiet_enabled = bool(cfg.get("quiet_hours_enabled", True))
    quiet_start = str(cfg.get("quiet_hours_start", "23:00"))
    quiet_end = str(cfg.get("quiet_hours_end", "06:30"))

    # Upsert latest activity records
    for act in fetched_activities:
        db.upsert_activity(act)

    groups = db.list_groups()
    criteria = db.list_criteria()
    group_summaries, totals = compute_group_summary(groups, criteria, count_pending)

    with db.connect() as conn:
        seen_rows = conn.execute("SELECT activity_id FROM seen_activities").fetchall()
        seen_ids = {r["activity_id"] for r in seen_rows}

    is_baseline = len(seen_ids) == 0
    now_iso = utc_now_iso()

    if is_baseline:
        with db.connect() as conn:
            for act in fetched_activities:
                ev = evaluate_activity(
                    act, groups, criteria, count_pending,
                    group_summaries=group_summaries, totals=totals,
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO seen_activities
                    (activity_id, title, first_seen_at, status, effective_gain, reason, notified_at)
                    VALUES (?, ?, ?, 'baseline_seed', ?, 'Khởi tạo danh sách nền (không gửi thông báo)', NULL)
                    """,
                    (str(act["id"]), act.get("title", ""), now_iso, ev["effective_gain"]),
                )
        return {
            "mode": "baseline_seed",
            "total": len(fetched_activities),
            "seeded": len(fetched_activities),
            "notified": 0,
            "queued": 0,
            "skipped": 0,
        }

    in_quiet = is_in_quiet_hours(now_local, quiet_start, quiet_end, quiet_enabled, tz_name)
    notified = 0
    queued = 0
    skipped = 0

    for act in fetched_activities:
        aid = str(act["id"])
        if aid in seen_ids:
            continue

        ev = evaluate_activity(
            act, groups, criteria, count_pending,
            group_summaries=group_summaries, totals=totals,
        )
        gain = float(ev["effective_gain"])

        if not auto_notify:
            status = "skipped_disabled"
            reason = "Đã tắt tự động báo hoạt động mới"
            skipped += 1
            notified_at = None
        elif (act.get("raw") or {}).get("mentions_ticket"):
            # Urgent zero-auth backup alert when a public /hoat-dong announcement requires /dat-ve!
            gain_note = f"+{gain:g}đ ĐRL" if gain > 0 else "Sự kiện đặt vé"
            title = f"[SĂN VÉ · {gain_note}] Hoạt động mới có đăng ký trên /dat-ve"
            body = (
                f"• Tên: {act.get('title', 'Sự kiện mới')}\n"
                f"• Hạn ĐK: {act.get('deadline') or 'Xem trên CTSV'}\n"
                "• Phát hiện liên kết /dat-ve trong thông báo công khai (không cần token)."
            )
            await notifier.send_multi(
                event_type="dat_ve",
                ref_id=f"hd-ticket-{aid}",
                title=title,
                body=body,
                url="https://ctsv.hust.edu.vn/dat-ve",
                priority=5,
                tags="rotating_light,ticket",
                action_label="Mở /dat-ve ngay",
            )
            status = "notified"
            reason = "Đã báo săn vé khẩn cấp (phát hiện /dat-ve)"
            notified += 1
            notified_at = utc_now_iso()
        elif gain <= 0 or gain < min_notify_points:
            status = "skipped_no_gain"
            reason = ev["filter_reason"] or f"Điểm thực nhận {gain:g}đ < ngưỡng {min_notify_points:g}đ"
            skipped += 1
            notified_at = None
        else:
            title, body = format_hoatdong_alert(ev, totals["current_score"], totals["max_points"])
            url = act.get("url") or "https://ctsv.hust.edu.vn/hoat-dong"
            if in_quiet:
                db.enqueue_notification(
                    ref_id=aid,
                    title=title,
                    body=body,
                    url=url,
                    priority=4,
                    tags="bell,star",
                    effective_gain=gain,
                    event_type="hoat_dong",
                )
                status = "queued"
                reason = f"Đợi bản tin sáng ({quiet_start}–{quiet_end})"
                queued += 1
                notified_at = None
            else:
                await notifier.send_multi(
                    event_type="hoat_dong",
                    ref_id=aid,
                    title=title,
                    body=body,
                    url=url,
                    priority=4,
                    tags="sparkles,memo",
                )
                status = "notified"
                reason = f"Đã báo (+{gain:g}đ · {ev['missing_count']} tiêu chí)"
                notified += 1
                notified_at = utc_now_iso()

        with db.connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO seen_activities
                (activity_id, title, first_seen_at, status, effective_gain, reason, notified_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, act.get("title", ""), now_iso, status, gain, reason, notified_at),
            )
        seen_ids.add(aid)

    return {
        "mode": "incremental",
        "total": len(fetched_activities),
        "seeded": 0,
        "notified": notified,
        "queued": queued,
        "skipped": skipped,
        "quiet_hours": in_quiet,
    }
