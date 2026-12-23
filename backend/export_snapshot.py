"""Export an AES-256-GCM encrypted read-only JSON snapshot for GitHub Pages.

Format matches browser WebCrypto (PBKDF2-SHA256 100,000 iterations -> AES-256-GCM):
  {
    "v": 1,
    "iter": 100000,
    "salt": "<base64 16 bytes>",
    "iv": "<base64 12 bytes>",
    "ct": "<base64 ciphertext + 16-byte GCM auth tag>"
  }

Never writes plaintext personal JSON to disk inside the published directory.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from backend.config import get_settings
from backend.database import Database
from backend.engine.drl_solver import (
    compute_completed_flags,
    evaluate_and_rank_activities,
    solve_optimal_plan,
)
from backend.watcher.notifier import is_in_quiet_hours

PBKDF2_ITERATIONS = 100_000


def build_snapshot_payload(db: Database) -> dict[str, Any]:
    settings = get_settings()
    cfg = db.get_runtime_config()
    count_pending = bool(cfg.get("count_pending_as_owned", True))
    groups = db.list_groups()
    criteria = db.list_criteria()
    activities = db.list_activities()
    reg_items = db.list_registered_activities()
    crit_map = {c["id"]: c for c in criteria}

    reg_exclude = db.get_registered_activity_ids(("REGISTERED_UPCOMING", "PENDING_PROOF", "APPROVED"))
    radar_all = evaluate_and_rank_activities(
        groups,
        criteria,
        activities,
        count_pending_as_owned=count_pending,
        include_zero_gain=True,
        exclude_ids=reg_exclude,
    )

    g_flags, totals_flags, c_flags, completed_summary = compute_completed_flags(
        groups, criteria, count_pending_as_owned=count_pending
    )
    open_counts = radar_all["open_count_by_criterion"]
    enriched_criteria = [
        {
            **c,
            "open_activities_count": open_counts.get(c["id"], 0),
            "manual_override": bool(c.get("manual_override", 0)),
            "is_demo": bool(c.get("is_demo", 0)),
        }
        for c in c_flags
    ]

    def _enrich_reg(it: dict[str, Any]) -> dict[str, Any]:
        c_details = [
            {
                "id": cid,
                "code": crit_map[cid]["code"],
                "name": crit_map[cid]["name"],
                "group_id": crit_map[cid]["group_id"],
                "points": float(crit_map[cid]["points"]),
            }
            for cid in it.get("criteria_ids", [])
            if cid in crit_map
        ]
        pts = float(it.get("points_hint") or sum(c["points"] for c in c_details))
        return {**it, "criteria_details": c_details, "effective_points": round(pts, 2)}

    enriched_reg = [_enrich_reg(x) for x in reg_items]
    reg_summary = {
        "total": len(enriched_reg),
        "upcoming_count": sum(1 for x in enriched_reg if x["reg_status"] == "REGISTERED_UPCOMING"),
        "pending_proof_count": sum(1 for x in enriched_reg if x["reg_status"] == "PENDING_PROOF"),
        "approved_count": sum(1 for x in enriched_reg if x["reg_status"] == "APPROVED"),
        "pending_points": round(
            sum(
                x["effective_points"]
                for x in enriched_reg
                if x["reg_status"] in ("REGISTERED_UPCOMING", "PENDING_PROOF")
            ),
            2,
        ),
    }

    ticket_events = db.list_ticket_events()
    sync_statuses = db.get_sync_statuses()

    # Precompute optimal plans for 80 / 90 / 100 so planner drawer works instantly offline!
    plans = {
        str(target): solve_optimal_plan(
            target, groups, criteria, activities, count_pending_as_owned=count_pending
        )
        for target in (80, 90, 100)
    }

    # Strip any secret values from exported config
    safe_config = {
        "demo_mode": bool(cfg.get("demo_mode")),
        "count_pending_as_owned": count_pending,
        "min_notify_points": int(cfg.get("min_notify_points", 1)),
        "auto_notify_hoatdong": bool(cfg.get("auto_notify_hoatdong", True)),
        "slot_alert_threshold": int(cfg.get("slot_alert_threshold", 15)),
        "quiet_hours_enabled": bool(cfg.get("quiet_hours_enabled", True)),
        "quiet_hours_start": str(cfg.get("quiet_hours_start", "23:00")),
        "quiet_hours_end": str(cfg.get("quiet_hours_end", "06:30")),
        "bypass_quiet_for_datve": bool(cfg.get("bypass_quiet_for_datve", True)),
        "reminders_enabled": bool(cfg.get("reminders_enabled", True)),
        "reminder_tiers": list(cfg.get("reminder_tiers") or ["24h", "2h", "30m"]),
        "bypass_quiet_for_urgent_reminders": bool(cfg.get("bypass_quiet_for_urgent_reminders", True)),
        "hoatdong_interval_min": int(cfg.get("hoatdong_interval_min", 5)),
        "datve_interval_sec": int(cfg.get("datve_interval_sec", 180)),
        "criteria_interval_min": int(cfg.get("criteria_interval_min", 60)),
        "target_score": int(cfg.get("target_score", 90)),
        "ntfy_enabled": bool(cfg.get("ntfy_enabled", False)),
        "ntfy_server": str(cfg.get("ntfy_server", "https://ntfy.sh")),
        "ntfy_topic": "",  # NEVER publish secret ntfy topic in snapshot!
        "pushplus_enabled": bool(cfg.get("pushplus_enabled", False)),
        "pushplus_token": "",
        "wxpusher_enabled": bool(cfg.get("wxpusher_enabled", False)),
        "wxpusher_app_token": "",
        "wxpusher_uid": "",
        "telegram_enabled": bool(cfg.get("telegram_enabled", False)),
        "telegram_bot_token": "",
        "telegram_chat_id": "",
    }

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "radar": {
            **radar_all,
            "registered_count": len(enriched_reg),
            "demo_mode": bool(cfg.get("demo_mode")),
            "count_pending_as_owned": count_pending,
            "target_score": int(cfg.get("target_score", 90)),
            "quiet_hours_active": is_in_quiet_hours(
                None,
                safe_config["quiet_hours_start"],
                safe_config["quiet_hours_end"],
                safe_config["quiet_hours_enabled"],
                settings.timezone,
            ),
            "sync_statuses": sync_statuses,
            "next_runs": {},
        },
        "criteria": {
            "groups": g_flags,
            "totals": totals_flags,
            "criteria": enriched_criteria,
            "completed_summary": completed_summary,
            "count_pending_as_owned": count_pending,
            "demo_mode": bool(cfg.get("demo_mode")),
        },
        "registered": {
            "items": enriched_reg,
            "sync_status": sync_statuses.get("registered", {}),
            "summary": reg_summary,
        },
        "tickets": {
            "events": ticket_events,
            "upcoming": [e for e in ticket_events if e.get("category") == "upcoming"],
            "past": [e for e in ticket_events if e.get("category") == "past"],
            "alert_logs": db.list_notification_logs(limit=30, event_type="dat_ve"),
            "interval_sec": safe_config["datve_interval_sec"],
            "sync_status": sync_statuses.get("dat_ve", {}),
            "next_run": None,
            "demo_mode": bool(cfg.get("demo_mode")),
        },
        "logs": {
            "notifications": db.list_notification_logs(limit=60),
            "seen_activities": db.list_seen_activities(limit=80),
            "queued": db.list_pending_queue(),
        },
        "plans": plans,
        "settings": {
            "config": safe_config,
            "enabled_channels": [
                ch
                for ch, on in (
                    ("ntfy", safe_config["ntfy_enabled"]),
                    ("pushplus", safe_config["pushplus_enabled"]),
                    ("wxpusher", safe_config["wxpusher_enabled"]),
                    ("telegram", safe_config["telegram_enabled"]),
                )
                if on
            ],
            "auth_summary": {
                "mode_a_configured": False,
                "mode_b_profile_present": False,
                "mode_c_enabled": True,
                "discovered_ictsv_exists": False,
                "auth_fail_count": 0,
                "auth_alert_sent": False,
                "paused": False,
            },
            "sync_statuses": sync_statuses,
            "pending_queue_count": len(db.list_pending_queue()),
            "scheduled_tests": [],
            "bookmarklet": "",
            "tampermonkey_url": "",
            "app_base_url": "",
            "next_runs": {},
        },
    }


def encrypt_snapshot(payload: dict[str, Any], passphrase: str) -> dict[str, Any]:
    salt = secrets.token_bytes(16)
    iv = secrets.token_bytes(12)
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    key = kdf.derive(passphrase.encode("utf-8"))
    aesgcm = AESGCM(key)
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = aesgcm.encrypt(iv, plaintext, None)
    return {
        "v": 1,
        "iter": PBKDF2_ITERATIONS,
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "ct": base64.b64encode(ct).decode("ascii"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export encrypted snapshot.enc.json for GitHub Pages")
    parser.add_argument("--out", required=True, help="Output file path (e.g. frontend/dist/snapshot.enc.json)")
    args = parser.parse_args()

    passphrase = os.environ.get("PAGES_PASSPHRASE") or os.environ.get("STATE_ENCRYPTION_KEY") or ""
    if not passphrase:
        print("error: missing STATE_ENCRYPTION_KEY / PAGES_PASSPHRASE", file=sys.stderr)
        return 1

    db = Database(get_settings().database_path)
    payload = build_snapshot_payload(db)
    envelope = encrypt_snapshot(payload, passphrase)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(envelope, separators=(",", ":")), encoding="utf-8")
    print(f"snapshot: exported encrypted ({out_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
