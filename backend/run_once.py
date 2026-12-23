"""Standalone single-pass CLI runner for Windows Task Scheduler / Public GitHub Actions cron.

When CI_MODE=true, prints ONLY anonymous summary counters (never student names, MSSV,
cookies, tokens, activity titles, locations, or ntfy topics).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from backend.config import get_settings
from backend.database import Database
from backend.providers.auth_manager import ICTSVAuthManager
from backend.providers.datve_provider import DatVeProvider
from backend.providers.ictsv_provider import HoatDongProvider
from backend.watcher.datve_watcher import process_ticket_events_scan
from backend.watcher.hoatdong_watcher import process_activities_scan
from backend.watcher.notifier import MultiChannelNotifier
from backend.watcher.reminder_watcher import process_upcoming_reminders


def format_ci_summary(summary: dict) -> str:
    parts: list[str] = []
    if "dat_ve" in summary:
        dv = summary["dat_ve"]
        mode = dv.get("mode_used", "")
        parts.append(f"dat-ve: {dv.get('total', 0)} scanned, {dv.get('new', 0)} new, {dv.get('notified', 0)} alerted ({mode})")
    if "hoat_dong" in summary:
        hd = summary["hoat_dong"]
        parts.append(f"hoat-dong: {hd.get('total', 0)} scanned, {hd.get('notified', 0)} alerted")
    if "criteria" in summary:
        cr = summary["criteria"]
        parts.append(f"criteria: {cr.get('total', 0)} synced")
    if "reminders" in summary:
        rm = summary["reminders"]
        parts.append(f"reminders: checked={rm.get('checked', 0)} sent={rm.get('sent', 0)}")
    if "digest" in summary:
        dg = summary["digest"]
        parts.append(f"digest: {dg.get('flushed', 0)} flushed")
    return " | ".join(parts) if parts else "ok"


async def run_pass(target: str) -> dict:
    settings = get_settings()
    db = Database(settings.database_path)
    notifier = MultiChannelNotifier(db)
    auth = ICTSVAuthManager(db)
    datve = DatVeProvider(db)
    hoatdong = HoatDongProvider(db, auth)

    summary = {}
    if target in ("all", "datve"):
        events, mode = await datve.fetch_events()
        if mode == "token_expired":
            if not db.get_setting("datve_token_alert_sent", False):
                await notifier.send_multi(
                    event_type="auth",
                    ref_id="datve_token_expired",
                    title="[CẢNH BÁO] Token săn vé /dat-ve đã hết hạn",
                    body=(
                        "Phiên bknexus để quét /dat-ve tự động đã hết hạn.\n"
                        "• Hãy mở lại ctsv.hust.edu.vn/dat-ve (hoặc chạy inspect_endpoints.py --with-login) để làm mới token."
                    ),
                    url="https://ctsv.hust.edu.vn/dat-ve",
                    priority=4,
                    tags="warning,ticket",
                    action_label="Mở /dat-ve",
                )
                db.set_setting("datve_token_alert_sent", True)
            summary["dat_ve"] = {"total": 0, "new": 0, "notified": 0, "mode_used": mode}
        else:
            res = await process_ticket_events_scan(db, notifier, events, tz_name=settings.timezone)
            summary["dat_ve"] = {**res, "mode_used": mode}

    if target in ("all", "hoatdong"):
        acts, mode = await hoatdong.fetch_activities(notifier=notifier)
        if acts:
            res = await process_activities_scan(db, notifier, acts, tz_name=settings.timezone)
            summary["hoat_dong"] = {**res, "mode_used": mode}
        else:
            summary["hoat_dong"] = {"mode_used": mode, "total": 0, "notified": 0}

    if target in ("all", "criteria"):
        crits, mode = await hoatdong.fetch_personal_criteria(notifier=notifier)
        for c in crits:
            db.upsert_criterion(c, respect_manual_override=True)
        summary["criteria"] = {"mode_used": mode, "total": len(crits)}

    if target in ("all", "reminders"):
        rem_res = await process_upcoming_reminders(db, notifier, tz_name=settings.timezone)
        summary["reminders"] = rem_res

    if target == "digest":
        summary["digest"] = await notifier.flush_morning_digest()

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a single watcher pass for HUST ĐRL Radar")
    parser.add_argument(
        "--target",
        choices=("all", "datve", "hoatdong", "criteria", "reminders", "digest"),
        default="all",
    )
    args = parser.parse_args()
    result = asyncio.run(run_pass(args.target))

    ci_mode = os.environ.get("CI_MODE", "").lower() in ("1", "true", "yes")
    if ci_mode:
        print(format_ci_summary(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
