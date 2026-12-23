from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import get_settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or get_settings().database_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS criteria_groups (
                    id TEXT PRIMARY KEY,
                    code TEXT NOT NULL,
                    name TEXT NOT NULL,
                    short_name TEXT NOT NULL,
                    max_points REAL NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS criteria (
                    id TEXT PRIMARY KEY,
                    group_id TEXT NOT NULL,
                    code TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    points REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'MISSING',
                    manual_override INTEGER NOT NULL DEFAULT 0,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (group_id) REFERENCES criteria_groups(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS activities (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    organizer TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    deadline TEXT DEFAULT '',
                    start_time TEXT DEFAULT '',
                    end_time TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    status TEXT DEFAULT 'OPEN',
                    slots_remaining INTEGER,
                    slots_total INTEGER,
                    criteria_ids_json TEXT NOT NULL DEFAULT '[]',
                    source TEXT DEFAULT 'ictsv',
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    raw_json TEXT DEFAULT '{}',
                    first_seen_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS seen_activities (
                    activity_id TEXT PRIMARY KEY,
                    title TEXT DEFAULT '',
                    first_seen_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    effective_gain REAL NOT NULL DEFAULT 0,
                    reason TEXT DEFAULT '',
                    notified_at TEXT
                );

                CREATE TABLE IF NOT EXISTS ticket_events (
                    event_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    time_text TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    status TEXT DEFAULT '',
                    remaining_slots INTEGER,
                    total_slots INTEGER,
                    url TEXT DEFAULT '',
                    image_url TEXT DEFAULT '',
                    category TEXT DEFAULT 'upcoming',
                    content_hash TEXT NOT NULL,
                    last_notified_hash TEXT DEFAULT '',
                    low_slot_alerted INTEGER NOT NULL DEFAULT 0,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    raw_json TEXT DEFAULT '{}',
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notification_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    ref_id TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    url TEXT DEFAULT '',
                    channels_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS queued_notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ref_id TEXT DEFAULT '',
                    event_type TEXT NOT NULL DEFAULT 'hoat_dong',
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    url TEXT DEFAULT '',
                    priority INTEGER NOT NULL DEFAULT 4,
                    tags TEXT DEFAULT 'bell',
                    effective_gain REAL NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    flushed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sync_status (
                    source TEXT PRIMARY KEY,
                    last_run_at TEXT,
                    last_success_at TEXT,
                    last_error TEXT,
                    auth_fail_count INTEGER NOT NULL DEFAULT 0,
                    auth_alert_sent INTEGER NOT NULL DEFAULT 0,
                    items_count INTEGER NOT NULL DEFAULT 0,
                    mode_used TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS scheduled_tests (
                    job_id TEXT PRIMARY KEY,
                    delay_minutes INTEGER NOT NULL,
                    scheduled_at TEXT NOT NULL,
                    fire_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'scheduled'
                );

                CREATE TABLE IF NOT EXISTS registered_activities (
                    activity_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    organizer TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    start_at_iso TEXT DEFAULT '',
                    end_at_iso TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    criteria_ids_json TEXT NOT NULL DEFAULT '[]',
                    points_hint REAL NOT NULL DEFAULT 0,
                    reg_status TEXT NOT NULL DEFAULT 'REGISTERED_UPCOMING',
                    reminder_muted INTEGER NOT NULL DEFAULT 0,
                    is_manual INTEGER NOT NULL DEFAULT 0,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    source TEXT DEFAULT 'ictsv',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sent_reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    activity_id TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    scheduled_start_iso TEXT NOT NULL,
                    sent_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'sent',
                    UNIQUE(activity_id, tier, scheduled_start_iso)
                );
                """
            )

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
            if row is None:
                return default
            try:
                return json.loads(row["value_json"])
            except json.JSONDecodeError:
                return default

    def set_setting(self, key: str, value: Any) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), now),
            )

    def get_runtime_config(self) -> dict[str, Any]:
        s = get_settings()
        defaults: dict[str, Any] = {
            "demo_mode": s.demo_mode,
            "count_pending_as_owned": s.count_pending_as_owned,
            "min_notify_points": s.min_notify_points,
            "auto_notify_hoatdong": s.auto_notify_hoatdong,
            "slot_alert_threshold": s.slot_alert_threshold,
            "quiet_hours_enabled": s.quiet_hours_enabled,
            "quiet_hours_start": s.quiet_hours_start,
            "quiet_hours_end": s.quiet_hours_end,
            "bypass_quiet_for_datve": s.bypass_quiet_for_datve,
            "reminders_enabled": True,
            "reminder_tiers": ["24h", "2h", "30m"],
            "bypass_quiet_for_urgent_reminders": True,
            "hoatdong_interval_min": s.hoatdong_interval_min,
            "datve_interval_sec": s.datve_interval_sec,
            "criteria_interval_min": s.criteria_interval_min,
            "target_score": 90,
            "ntfy_enabled": s.ntfy_enabled or bool(s.ntfy_topic),
            "ntfy_server": s.ntfy_server,
            "ntfy_topic": s.ntfy_topic,
            "pushplus_enabled": s.pushplus_enabled or bool(s.pushplus_token),
            "pushplus_token": s.pushplus_token,
            "wxpusher_enabled": s.wxpusher_enabled or bool(s.wxpusher_app_token and s.wxpusher_uid),
            "wxpusher_app_token": s.wxpusher_app_token,
            "wxpusher_uid": s.wxpusher_uid,
            "telegram_enabled": s.telegram_enabled or bool(s.telegram_bot_token and s.telegram_chat_id),
            "telegram_bot_token": s.telegram_bot_token,
            "telegram_chat_id": s.telegram_chat_id,
        }
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
            for row in rows:
                try:
                    defaults[row["key"]] = json.loads(row["value_json"])
                except json.JSONDecodeError:
                    pass
        return defaults

    def update_sync_status(
        self,
        source: str,
        *,
        success: bool,
        items_count: int = 0,
        error: str | None = None,
        mode_used: str = "",
        auth_failed: bool = False,
        reset_auth_fail: bool = False,
        auth_alert_sent: bool | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute("SELECT * FROM sync_status WHERE source = ?", (source,)).fetchone()
            prev_fails = int(existing["auth_fail_count"]) if existing else 0
            prev_alert = int(existing["auth_alert_sent"]) if existing else 0
            prev_success = existing["last_success_at"] if existing else None

            if reset_auth_fail or success:
                fail_count = 0
                alert_flag = 0
            elif auth_failed:
                fail_count = prev_fails + 1
                alert_flag = prev_alert
            else:
                fail_count = prev_fails
                alert_flag = prev_alert

            if auth_alert_sent is not None:
                alert_flag = 1 if auth_alert_sent else 0

            last_success = now if success else prev_success
            conn.execute(
                """
                INSERT INTO sync_status (
                    source, last_run_at, last_success_at, last_error,
                    auth_fail_count, auth_alert_sent, items_count, mode_used
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source) DO UPDATE SET
                    last_run_at = excluded.last_run_at,
                    last_success_at = excluded.last_success_at,
                    last_error = excluded.last_error,
                    auth_fail_count = excluded.auth_fail_count,
                    auth_alert_sent = excluded.auth_alert_sent,
                    items_count = excluded.items_count,
                    mode_used = excluded.mode_used
                """,
                (source, now, last_success, error, fail_count, alert_flag, items_count, mode_used),
            )
            row = conn.execute("SELECT * FROM sync_status WHERE source = ?", (source,)).fetchone()
            return dict(row) if row else {}

    def get_sync_statuses(self) -> dict[str, dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM sync_status").fetchall()
            return {r["source"]: dict(r) for r in rows}

    def list_groups(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM criteria_groups ORDER BY sort_order ASC, id ASC").fetchall()
            return [dict(r) for r in rows]

    def list_criteria(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM criteria ORDER BY group_id ASC, code ASC").fetchall()
            return [dict(r) for r in rows]

    def list_activities(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM activities ORDER BY deadline ASC, id ASC").fetchall()
            items = []
            for r in rows:
                d = dict(r)
                try:
                    d["criteria_ids"] = json.loads(d.pop("criteria_ids_json", "[]"))
                except json.JSONDecodeError:
                    d["criteria_ids"] = []
                d.pop("raw_json", None)
                items.append(d)
            return items

    def list_ticket_events(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ticket_events ORDER BY CASE category WHEN 'upcoming' THEN 0 ELSE 1 END, last_seen_at DESC"
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d.pop("raw_json", None)
                d["low_slot_alerted"] = bool(d["low_slot_alerted"])
                d["is_demo"] = bool(d["is_demo"])
                result.append(d)
            return result

    def upsert_group(self, group: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO criteria_groups (id, code, name, short_name, max_points, sort_order)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    code = excluded.code,
                    name = excluded.name,
                    short_name = excluded.short_name,
                    max_points = excluded.max_points,
                    sort_order = excluded.sort_order
                """,
                (
                    group["id"],
                    group.get("code", group["id"]),
                    group["name"],
                    group.get("short_name", group["name"]),
                    float(group["max_points"]),
                    int(group.get("sort_order", 0)),
                ),
            )

    def upsert_criterion(self, crit: dict[str, Any], respect_manual_override: bool = True) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            if respect_manual_override:
                existing = conn.execute(
                    "SELECT status, manual_override FROM criteria WHERE id = ?", (crit["id"],)
                ).fetchone()
                if existing and existing["manual_override"]:
                    status = existing["status"]
                    manual_override = 1
                else:
                    status = crit.get("status", "MISSING")
                    manual_override = 0
            else:
                status = crit.get("status", "MISSING")
                manual_override = int(crit.get("manual_override", 0))

            conn.execute(
                """
                INSERT INTO criteria (id, group_id, code, name, description, points, status, manual_override, is_demo, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    group_id = excluded.group_id,
                    code = excluded.code,
                    name = excluded.name,
                    description = excluded.description,
                    points = excluded.points,
                    status = excluded.status,
                    manual_override = excluded.manual_override,
                    is_demo = excluded.is_demo,
                    updated_at = excluded.updated_at
                """,
                (
                    crit["id"],
                    crit["group_id"],
                    crit.get("code", crit["id"]),
                    crit["name"],
                    crit.get("description", ""),
                    float(crit["points"]),
                    status,
                    manual_override,
                    int(bool(crit.get("is_demo", False))),
                    now,
                ),
            )

    def set_criterion_status(self, criterion_id: str, status: str, manual: bool = True) -> dict[str, Any] | None:
        if status not in ("MISSING", "PENDING", "EARNED"):
            raise ValueError(f"Invalid criterion status: {status}")
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE criteria SET status = ?, manual_override = ?, updated_at = ? WHERE id = ?",
                (status, 1 if manual else 0, now, criterion_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM criteria WHERE id = ?", (criterion_id,)).fetchone()
            return dict(row) if row else None

    def upsert_activity(self, act: dict[str, Any]) -> None:
        now = utc_now_iso()
        criteria_ids = act.get("criteria_ids", [])
        with self.connect() as conn:
            existing = conn.execute("SELECT first_seen_at FROM activities WHERE id = ?", (act["id"],)).fetchone()
            first_seen = existing["first_seen_at"] if existing else now
            conn.execute(
                """
                INSERT INTO activities (
                    id, title, organizer, location, deadline, start_time, end_time,
                    url, status, slots_remaining, slots_total, criteria_ids_json,
                    source, is_demo, raw_json, first_seen_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    organizer = excluded.organizer,
                    location = excluded.location,
                    deadline = excluded.deadline,
                    start_time = excluded.start_time,
                    end_time = excluded.end_time,
                    url = excluded.url,
                    status = excluded.status,
                    slots_remaining = excluded.slots_remaining,
                    slots_total = excluded.slots_total,
                    criteria_ids_json = excluded.criteria_ids_json,
                    source = excluded.source,
                    is_demo = excluded.is_demo,
                    raw_json = excluded.raw_json,
                    updated_at = excluded.updated_at
                """,
                (
                    str(act["id"]),
                    act["title"],
                    act.get("organizer", ""),
                    act.get("location", ""),
                    act.get("deadline", ""),
                    act.get("start_time", ""),
                    act.get("end_time", ""),
                    act.get("url", ""),
                    act.get("status", "OPEN"),
                    act.get("slots_remaining"),
                    act.get("slots_total"),
                    json.dumps(criteria_ids, ensure_ascii=False),
                    act.get("source", "ictsv"),
                    int(bool(act.get("is_demo", False))),
                    json.dumps(act.get("raw", {}), ensure_ascii=False),
                    first_seen,
                    now,
                ),
            )

    def clear_demo_data(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM activities WHERE is_demo = 1")
            conn.execute("DELETE FROM criteria WHERE is_demo = 1")
            conn.execute("DELETE FROM ticket_events WHERE is_demo = 1")
            conn.execute("DELETE FROM registered_activities WHERE is_demo = 1")

    def upsert_registered_activity(
        self,
        item: dict[str, Any],
        *,
        respect_manual: bool = True,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        aid = str(item["activity_id"])
        criteria_ids = item.get("criteria_ids") or []
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT reg_status, reminder_muted, is_manual FROM registered_activities WHERE activity_id = ?",
                (aid,),
            ).fetchone()
            if existing and respect_manual and existing["is_manual"]:
                reg_status = existing["reg_status"]
                is_manual = 1
            else:
                reg_status = str(item.get("reg_status", "REGISTERED_UPCOMING"))
                is_manual = int(bool(item.get("is_manual", False)))
            reminder_muted = (
                int(existing["reminder_muted"])
                if existing and "reminder_muted" not in item
                else int(bool(item.get("reminder_muted", False)))
            )
            conn.execute(
                """
                INSERT INTO registered_activities (
                    activity_id, title, organizer, location, start_at_iso, end_at_iso,
                    url, criteria_ids_json, points_hint, reg_status, reminder_muted,
                    is_manual, is_demo, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(activity_id) DO UPDATE SET
                    title = excluded.title,
                    organizer = excluded.organizer,
                    location = excluded.location,
                    start_at_iso = excluded.start_at_iso,
                    end_at_iso = excluded.end_at_iso,
                    url = excluded.url,
                    criteria_ids_json = excluded.criteria_ids_json,
                    points_hint = excluded.points_hint,
                    reg_status = excluded.reg_status,
                    reminder_muted = excluded.reminder_muted,
                    is_manual = excluded.is_manual,
                    is_demo = excluded.is_demo,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                (
                    aid,
                    str(item.get("title", "")).strip(),
                    str(item.get("organizer", "")).strip(),
                    str(item.get("location", "")).strip(),
                    str(item.get("start_at_iso", "")).strip(),
                    str(item.get("end_at_iso", "")).strip(),
                    str(item.get("url", "https://ctsv.hust.edu.vn/hoat-dong")).strip(),
                    json.dumps(criteria_ids, ensure_ascii=False),
                    float(item.get("points_hint", 0.0)),
                    reg_status,
                    reminder_muted,
                    is_manual,
                    int(bool(item.get("is_demo", False))),
                    str(item.get("source", "ictsv")),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM registered_activities WHERE activity_id = ?", (aid,)
            ).fetchone()
            return self._row_to_registered(row)

    @staticmethod
    def _row_to_registered(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["criteria_ids"] = json.loads(d.pop("criteria_ids_json", "[]"))
        except json.JSONDecodeError:
            d["criteria_ids"] = []
        d["reminder_muted"] = bool(d.get("reminder_muted", 0))
        d["is_manual"] = bool(d.get("is_manual", 0))
        d["is_demo"] = bool(d.get("is_demo", 0))
        return d

    def list_registered_activities(self, status_filter: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status_filter and status_filter.upper() != "ALL":
                rows = conn.execute(
                    "SELECT * FROM registered_activities WHERE reg_status = ? ORDER BY start_at_iso ASC, updated_at DESC",
                    (status_filter.upper(),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM registered_activities ORDER BY CASE reg_status WHEN 'REGISTERED_UPCOMING' THEN 0 WHEN 'PENDING_PROOF' THEN 1 WHEN 'APPROVED' THEN 2 ELSE 3 END, start_at_iso ASC, updated_at DESC"
                ).fetchall()
            return [self._row_to_registered(r) for r in rows]

    def get_registered_activity_ids(self, include_statuses: tuple[str, ...] = ("REGISTERED_UPCOMING", "PENDING_PROOF", "APPROVED")) -> set[str]:
        placeholders = ",".join("?" for _ in include_statuses)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT activity_id FROM registered_activities WHERE reg_status IN ({placeholders})",
                list(include_statuses),
            ).fetchall()
            return {str(r["activity_id"]) for r in rows}

    def set_registered_status(
        self,
        activity_id: str,
        *,
        reg_status: str | None = None,
        reminder_muted: bool | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM registered_activities WHERE activity_id = ?", (activity_id,)
            ).fetchone()
            if not row:
                return None
            new_status = reg_status if reg_status is not None else row["reg_status"]
            new_muted = int(reminder_muted) if reminder_muted is not None else int(row["reminder_muted"])
            new_manual = 1 if reg_status is not None else int(row["is_manual"])
            conn.execute(
                """
                UPDATE registered_activities
                SET reg_status = ?, reminder_muted = ?, is_manual = ?, updated_at = ?
                WHERE activity_id = ?
                """,
                (new_status, new_muted, new_manual, now, activity_id),
            )
            updated = conn.execute(
                "SELECT * FROM registered_activities WHERE activity_id = ?", (activity_id,)
            ).fetchone()
            return self._row_to_registered(updated)

    def has_sent_reminder(self, activity_id: str, tier: str, scheduled_start_iso: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM sent_reminders WHERE activity_id = ? AND tier = ? AND scheduled_start_iso = ?",
                (activity_id, tier, scheduled_start_iso),
            ).fetchone()
            return row is not None

    def record_sent_reminder(
        self,
        activity_id: str,
        tier: str,
        scheduled_start_iso: str,
        status: str = "sent",
    ) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO sent_reminders (activity_id, tier, scheduled_start_iso, sent_at, status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (activity_id, tier, scheduled_start_iso, now, status),
            )

    def log_notification(
        self,
        *,
        event_type: str,
        title: str,
        body: str,
        status: str,
        channels: list[dict[str, Any]],
        ref_id: str = "",
        url: str = "",
    ) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO notification_logs (event_type, ref_id, title, body, url, channels_json, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (event_type, ref_id, title, body, url, json.dumps(channels, ensure_ascii=False), status, now),
            )
            return int(cur.lastrowid)

    def list_notification_logs(self, limit: int = 50, event_type: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if event_type:
                rows = conn.execute(
                    "SELECT * FROM notification_logs WHERE event_type = ? ORDER BY id DESC LIMIT ?",
                    (event_type, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM notification_logs ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                try:
                    d["channels"] = json.loads(d.pop("channels_json", "[]"))
                except json.JSONDecodeError:
                    d["channels"] = []
                result.append(d)
            return result

    def list_seen_activities(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM seen_activities ORDER BY first_seen_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def enqueue_notification(
        self,
        *,
        ref_id: str,
        title: str,
        body: str,
        url: str = "",
        priority: int = 4,
        tags: str = "bell",
        effective_gain: float = 0.0,
        event_type: str = "hoat_dong",
    ) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO queued_notifications (ref_id, event_type, title, body, url, priority, tags, effective_gain, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ref_id, event_type, title, body, url, priority, tags, effective_gain, now),
            )
            return int(cur.lastrowid)

    def list_pending_queue(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM queued_notifications WHERE flushed_at IS NULL ORDER BY id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_queue_flushed(self, ids: list[int]) -> None:
        if not ids:
            return
        now = utc_now_iso()
        placeholders = ",".join("?" for _ in ids)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE queued_notifications SET flushed_at = ? WHERE id IN ({placeholders})",
                [now, *ids],
            )
