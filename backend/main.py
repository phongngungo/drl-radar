"""FastAPI single-origin server for HUST ĐRL Radar.

Serves:
  - /api/* JSON endpoints (protected by PIN session cookie, except /api/health,
    /api/auth/login, /api/auth/status, and SYNC_API_KEY-authenticated /api/sync/import)
  - Built React/Vite PWA from frontend/dist on /
"""
from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import FRONTEND_DIST_DIR, get_settings
from .data.demo_seed import DEMO_TICKET_EVENTS
from .database import Database, utc_now_iso
from .engine.drl_solver import (
    compute_completed_flags,
    compute_group_summary,
    evaluate_and_rank_activities,
    solve_optimal_plan,
)
from .models.schemas import (
    CriterionStatusUpdate,
    DelayedTestRequest,
    PinLoginRequest,
    PlanRequest,
    RegisterStatusUpdate,
    SettingsUpdateRequest,
    SyncImportPayload,
)
from .providers.auth_manager import ICTSVAuthManager
from .providers.datve_provider import DatVeProvider
from .providers.ictsv_provider import (
    HoatDongProvider,
    generate_bookmarklet,
    generate_tampermonkey_script,
)
from .watcher.datve_watcher import process_ticket_events_scan
from .watcher.notifier import MultiChannelNotifier, format_reminder_alert, is_in_quiet_hours
from .watcher.reminder_watcher import process_upcoming_reminders
from .watcher.scheduler import RadarScheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("hust_drl_radar")

SESSION_COOKIE_NAME = "radar_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 30  # 30 days

SECRET_SETTING_KEYS = {
    "pushplus_token",
    "wxpusher_app_token",
    "telegram_bot_token",
}


def _mask_secret(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 6:
        return "••••••"
    return f"{val[:3]}••••{val[-3:]}"


def create_app() -> FastAPI:
    settings = get_settings()
    db = Database(settings.database_path)
    serializer = URLSafeTimedSerializer(settings.session_secret)
    notifier = MultiChannelNotifier(db)
    auth_manager = ICTSVAuthManager(db)
    datve_provider = DatVeProvider(db)
    hoatdong_provider = HoatDongProvider(db, auth_manager)
    scheduler = RadarScheduler(db, notifier, datve_provider, hoatdong_provider, auth_manager)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Seed demo data cleanly if DEMO_MODE is active and DB is fresh
        cfg = db.get_runtime_config()
        if cfg.get("demo_mode"):
            hoatdong_provider.seed_demo_data(force=False)
            if not db.list_ticket_events():
                await process_ticket_events_scan(
                    db, notifier, DEMO_TICKET_EVENTS, allow_initial_seed_silent=True
                )
            # Ensure baseline seen_activities exist in demo mode so watcher starts clean
            with db.connect() as conn:
                cnt = conn.execute("SELECT COUNT(*) as c FROM seen_activities").fetchone()["c"]
                if cnt == 0:
                    now_iso = utc_now_iso()
                    for act in db.list_activities():
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO seen_activities
                            (activity_id, title, first_seen_at, status, effective_gain, reason, notified_at)
                            VALUES (?, ?, ?, 'baseline_seed', 0, 'Khởi tạo dữ liệu mẫu', NULL)
                            """,
                            (act["id"], act["title"], now_iso),
                        )
        else:
            hoatdong_provider.ensure_groups_present()

        if settings.enable_scheduler:
            scheduler.start()
        yield
        scheduler.shutdown()

    app = FastAPI(title="HUST ĐRL Radar", version="1.0.0", lifespan=lifespan)

    # Local dev convenience (production is single-origin on port 8000)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Store singletons for testing / inspection
    app.state.db = db
    app.state.notifier = notifier
    app.state.scheduler = scheduler
    app.state.datve_provider = datve_provider
    app.state.hoatdong_provider = hoatdong_provider
    app.state.auth_manager = auth_manager

    def _is_authenticated(request: Request) -> bool:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        if not token:
            return False
        try:
            data = serializer.loads(token, max_age=SESSION_MAX_AGE)
            return data.get("auth") is True
        except (BadSignature, SignatureExpired):
            return False

    def require_pin(request: Request) -> None:
        if not _is_authenticated(request):
            raise HTTPException(status_code=401, detail="Cần đăng nhập bằng mã PIN.")

    def require_sync_key(
        request: Request,
        x_sync_key: str | None = Header(default=None, alias="X-Sync-Key"),
        key: str | None = Query(default=None),
    ) -> None:
        provided = x_sync_key or key or ""
        if _is_authenticated(request):
            return
        if not provided or not hmac.compare_digest(provided, settings.sync_api_key):
            raise HTTPException(status_code=401, detail="SYNC_API_KEY không hợp lệ.")

    # ── Health & Auth ───────────────────────────────────────────────
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        cfg = db.get_runtime_config()
        return {
            "status": "ok",
            "demo_mode": bool(cfg.get("demo_mode")),
            "time": utc_now_iso(),
        }

    @app.get("/api/auth/status")
    def auth_status(request: Request) -> dict[str, Any]:
        return {"authenticated": _is_authenticated(request)}

    @app.post("/api/auth/login")
    def auth_login(payload: PinLoginRequest, request: Request, response: Response) -> dict[str, Any]:
        if not hmac.compare_digest(payload.pin.strip(), settings.app_access_pin.strip()):
            raise HTTPException(status_code=401, detail="Mã PIN không đúng.")
        token = serializer.dumps({"auth": True, "ts": utc_now_iso()})
        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=SESSION_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
        )
        return {"authenticated": True}

    @app.post("/api/auth/logout")
    def auth_logout(response: Response) -> dict[str, Any]:
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return {"authenticated": False}

    # ── Radar (Đề xuất) ─────────────────────────────────────────────
    @app.get("/api/radar", dependencies=[Depends(require_pin)])
    def get_radar(
        include_zero_gain: bool = Query(default=False),
        group: str | None = Query(default=None),
        criterion: str | None = Query(default=None),
        combo_only: bool = Query(default=False),
        urgent_only: bool = Query(default=False),
    ) -> dict[str, Any]:
        cfg = db.get_runtime_config()
        count_pending = bool(cfg.get("count_pending_as_owned", True))
        groups = db.list_groups()
        criteria = db.list_criteria()
        activities = db.list_activities()
        reg_exclude = db.get_registered_activity_ids(("REGISTERED_UPCOMING", "PENDING_PROOF", "APPROVED"))
        result = evaluate_and_rank_activities(
            groups,
            criteria,
            activities,
            count_pending_as_owned=count_pending,
            include_zero_gain=include_zero_gain,
            group_filter=group,
            criterion_filter=criterion,
            combo_only=combo_only,
            urgent_only=urgent_only,
            exclude_ids=reg_exclude,
        )
        registered_count = len(db.list_registered_activities())
        sync_statuses = db.get_sync_statuses()
        return {
            **result,
            "registered_count": registered_count,
            "demo_mode": bool(cfg.get("demo_mode")),
            "count_pending_as_owned": count_pending,
            "target_score": int(cfg.get("target_score", 90)),
            "quiet_hours_active": is_in_quiet_hours(
                None,
                str(cfg.get("quiet_hours_start", "23:00")),
                str(cfg.get("quiet_hours_end", "06:30")),
                bool(cfg.get("quiet_hours_enabled", True)),
                settings.timezone,
            ),
            "sync_statuses": sync_statuses,
            "next_runs": scheduler.get_next_run_times(),
        }

    # ── Registered Activities Tracker ───────────────────────────────
    @app.get("/api/activities/registered", dependencies=[Depends(require_pin)])
    def get_registered_activities(status: str | None = Query(default=None)) -> dict[str, Any]:
        all_items = db.list_registered_activities()
        crit_map = {c["id"]: c for c in db.list_criteria()}

        def _enrich(it: dict[str, Any]) -> dict[str, Any]:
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

        enriched_all = [_enrich(x) for x in all_items]
        upcoming_cnt = sum(1 for x in enriched_all if x["reg_status"] == "REGISTERED_UPCOMING")
        pending_cnt = sum(1 for x in enriched_all if x["reg_status"] == "PENDING_PROOF")
        approved_cnt = sum(1 for x in enriched_all if x["reg_status"] == "APPROVED")
        pending_points = round(
            sum(x["effective_points"] for x in enriched_all if x["reg_status"] in ("REGISTERED_UPCOMING", "PENDING_PROOF")),
            2,
        )
        filtered = (
            [x for x in enriched_all if x["reg_status"] == status.upper()]
            if status and status.upper() != "ALL"
            else enriched_all
        )
        sync_status = db.get_sync_statuses().get("registered", {})
        return {
            "items": filtered,
            "sync_status": sync_status,
            "summary": {
                "total": len(enriched_all),
                "upcoming_count": upcoming_cnt,
                "pending_proof_count": pending_cnt,
                "approved_count": approved_cnt,
                "pending_points": pending_points,
            },
        }

    @app.post("/api/activities/{activity_id}/register-status", dependencies=[Depends(require_pin)])
    def update_registered_status(activity_id: str, payload: RegisterStatusUpdate) -> dict[str, Any]:
        updated = db.set_registered_status(
            activity_id,
            reg_status=payload.reg_status,
            reminder_muted=payload.reminder_muted,
        )
        if not updated:
            # Create entry from known activities table if marking from Radar feed
            act = next((a for a in db.list_activities() if str(a["id"]) == str(activity_id)), None)
            if not act:
                raise HTTPException(status_code=404, detail="Không tìm thấy hoạt động.")
            crit_map = {c["id"]: c for c in db.list_criteria()}
            pts_hint = sum(float(crit_map[cid]["points"]) for cid in (act.get("criteria_ids") or []) if cid in crit_map)
            updated = db.upsert_registered_activity(
                {
                    "activity_id": str(act["id"]),
                    "title": act["title"],
                    "organizer": act.get("organizer", ""),
                    "location": act.get("location", ""),
                    "start_at_iso": act.get("start_time", ""),
                    "end_at_iso": act.get("end_time", ""),
                    "url": act.get("url", "https://ctsv.hust.edu.vn/hoat-dong"),
                    "criteria_ids": act.get("criteria_ids", []),
                    "points_hint": pts_hint,
                    "reg_status": payload.reg_status or "REGISTERED_UPCOMING",
                    "reminder_muted": bool(payload.reminder_muted) if payload.reminder_muted is not None else False,
                    "is_manual": True,
                    "is_demo": bool(act.get("is_demo", False)),
                    "source": "manual",
                },
                respect_manual=False,
            )
            # Also reflect PENDING status on linked missing criteria when registering
            if updated["reg_status"] in ("REGISTERED_UPCOMING", "PENDING_PROOF"):
                for cid in updated["criteria_ids"]:
                    c = crit_map.get(cid)
                    if c and c.get("status") == "MISSING":
                        db.set_criterion_status(cid, "PENDING", manual=True)
        return {"ok": True, "item": updated}

    # ── Criteria Matrix & Optimal Planner ───────────────────────────
    @app.get("/api/criteria", dependencies=[Depends(require_pin)])
    def get_criteria() -> dict[str, Any]:
        cfg = db.get_runtime_config()
        count_pending = bool(cfg.get("count_pending_as_owned", True))
        groups = db.list_groups()
        criteria = db.list_criteria()
        activities = db.list_activities()
        reg_exclude = db.get_registered_activity_ids(("REGISTERED_UPCOMING", "PENDING_PROOF", "APPROVED"))
        ranked = evaluate_and_rank_activities(
            groups, criteria, activities,
            count_pending_as_owned=count_pending,
            include_zero_gain=True,
            exclude_ids=reg_exclude,
        )
        g_flags, totals_flags, c_flags, completed_summary = compute_completed_flags(
            groups, criteria, count_pending_as_owned=count_pending
        )
        open_counts = ranked["open_count_by_criterion"]
        enriched = [
            {
                **c,
                "open_activities_count": open_counts.get(c["id"], 0),
                "manual_override": bool(c.get("manual_override", 0)),
                "is_demo": bool(c.get("is_demo", 0)),
            }
            for c in c_flags
        ]
        return {
            "groups": g_flags,
            "totals": totals_flags,
            "criteria": enriched,
            "completed_summary": completed_summary,
            "count_pending_as_owned": count_pending,
            "demo_mode": bool(cfg.get("demo_mode")),
        }

    @app.patch("/api/criteria/{criterion_id}", dependencies=[Depends(require_pin)])
    def update_criterion(criterion_id: str, payload: CriterionStatusUpdate) -> dict[str, Any]:
        updated = db.set_criterion_status(criterion_id, payload.status, manual=True)
        if not updated:
            raise HTTPException(status_code=404, detail="Không tìm thấy tiêu chí.")
        cfg = db.get_runtime_config()
        count_pending = bool(cfg.get("count_pending_as_owned", True))
        groups, totals = compute_group_summary(db.list_groups(), db.list_criteria(), count_pending)
        return {"criterion": updated, "groups": groups, "totals": totals}

    @app.post("/api/plan", dependencies=[Depends(require_pin)])
    def compute_plan(payload: PlanRequest) -> dict[str, Any]:
        cfg = db.get_runtime_config()
        count_pending = bool(cfg.get("count_pending_as_owned", True))
        return solve_optimal_plan(
            payload.target_score,
            db.list_groups(),
            db.list_criteria(),
            db.list_activities(),
            count_pending_as_owned=count_pending,
        )

    # ── Ticket Watcher (/dat-ve) ────────────────────────────────────
    @app.get("/api/tickets", dependencies=[Depends(require_pin)])
    def get_tickets() -> dict[str, Any]:
        cfg = db.get_runtime_config()
        events = db.list_ticket_events()
        logs = db.list_notification_logs(limit=30, event_type="dat_ve")
        sync_statuses = db.get_sync_statuses()
        return {
            "events": events,
            "upcoming": [e for e in events if e.get("category") == "upcoming"],
            "past": [e for e in events if e.get("category") == "past"],
            "alert_logs": logs,
            "interval_sec": int(cfg.get("datve_interval_sec", 180)),
            "sync_status": sync_statuses.get("dat_ve", {}),
            "next_run": scheduler.get_next_run_times().get("datve_watcher"),
            "demo_mode": bool(cfg.get("demo_mode")),
        }

    @app.post("/api/tickets/scan-now", dependencies=[Depends(require_pin)])
    async def scan_tickets_now() -> dict[str, Any]:
        return await scheduler.run_datve_job(manual=True)

    @app.post("/api/activities/scan-now", dependencies=[Depends(require_pin)])
    async def scan_activities_now() -> dict[str, Any]:
        act_res = await scheduler.run_hoatdong_job(manual=True)
        crit_res = await scheduler.run_criteria_job()
        reg_items, reg_mode = await hoatdong_provider.fetch_registered_activities()
        for r in reg_items:
            db.upsert_registered_activity(r, respect_manual=True)
        db.update_sync_status(
            "registered",
            success=reg_mode not in ("auth_expired",),
            items_count=len(reg_items),
            error=None if reg_mode != "auth_expired" else "Phiên iCTSV đã hết hạn",
            mode_used=reg_mode,
        )
        rem_res = await process_upcoming_reminders(db, notifier, tz_name=settings.timezone)
        return {
            "activities": act_res,
            "criteria": crit_res,
            "registered": {"count": len(reg_items), "mode_used": reg_mode},
            "reminders": rem_res,
        }

    # ── Settings & Logs ─────────────────────────────────────────────
    @app.get("/api/settings", dependencies=[Depends(require_pin)])
    def get_app_settings() -> dict[str, Any]:
        cfg = db.get_runtime_config()
        masked = dict(cfg)
        for k in SECRET_SETTING_KEYS:
            val = str(masked.get(k) or "")
            masked[f"{k}_configured"] = bool(val)
            masked[k] = _mask_secret(val)

        return {
            "config": masked,
            "enabled_channels": notifier.get_enabled_channels(cfg),
            "auth_summary": auth_manager.get_auth_mode_summary(),
            "sync_statuses": db.get_sync_statuses(),
            "pending_queue_count": len(db.list_pending_queue()),
            "scheduled_tests": scheduler.get_active_delayed_tests(),
            "bookmarklet": generate_bookmarklet(settings.app_base_url, settings.sync_api_key),
            "tampermonkey_url": f"{settings.app_base_url.rstrip('/')}/api/sync/tampermonkey.user.js",
            "app_base_url": settings.app_base_url,
            "next_runs": scheduler.get_next_run_times(),
        }

    @app.patch("/api/settings", dependencies=[Depends(require_pin)])
    async def update_app_settings(payload: SettingsUpdateRequest) -> dict[str, Any]:
        data = payload.model_dump(exclude_none=True)
        reschedule_needed = False
        demo_toggled = False
        for k, v in data.items():
            # Skip masked placeholder strings returned by GET
            if k in SECRET_SETTING_KEYS and isinstance(v, str) and "••••" in v:
                continue
            db.set_setting(k, v)
            if k in ("hoatdong_interval_min", "datve_interval_sec", "criteria_interval_min", "quiet_hours_end"):
                reschedule_needed = True
            if k == "demo_mode":
                demo_toggled = True

        if demo_toggled:
            if data["demo_mode"]:
                hoatdong_provider.seed_demo_data(force=False)
                if not any(e.get("is_demo") for e in db.list_ticket_events()):
                    await process_ticket_events_scan(
                        db, notifier, DEMO_TICKET_EVENTS, allow_initial_seed_silent=True
                    )
            else:
                db.clear_demo_data()
                hoatdong_provider.ensure_groups_present()

        if reschedule_needed:
            scheduler.reschedule()

        return get_app_settings()

    @app.post("/api/settings/reset-auth-pause", dependencies=[Depends(require_pin)])
    def reset_auth_pause() -> dict[str, Any]:
        auth_manager.reset_pause()
        return {"ok": True, "auth_summary": auth_manager.get_auth_mode_summary()}

    @app.get("/api/logs", dependencies=[Depends(require_pin)])
    def get_logs(limit: int = Query(default=60, ge=1, le=200)) -> dict[str, Any]:
        return {
            "notifications": db.list_notification_logs(limit=limit),
            "seen_activities": db.list_seen_activities(limit=limit),
            "queued": db.list_pending_queue(),
        }

    # ── Notifications & Doze Test ───────────────────────────────────
    @app.post("/api/notifications/test-now", dependencies=[Depends(require_pin)])
    async def test_notification_now() -> dict[str, Any]:
        return await notifier.send_multi(
            event_type="test",
            ref_id="manual-test-now",
            title="[HUST ĐRL Radar] Kiểm tra thông báo thành công",
            body=(
                "• Kênh nhận tin đang hoạt động bình thường.\n"
                "• Dùng nút 'Gửi thử sau 15 phút' để test chế độ khóa màn hình (Doze mode)."
            ),
            url=settings.app_base_url,
            priority=5,
            tags="bell,white_check_mark",
            action_label="Mở HUST ĐRL Radar",
        )

    @app.post("/api/notifications/test-delayed", dependencies=[Depends(require_pin)])
    def test_notification_delayed(payload: DelayedTestRequest) -> dict[str, Any]:
        return scheduler.schedule_delayed_test(delay_minutes=payload.delay_minutes)

    @app.post("/api/notifications/test-reminder", dependencies=[Depends(require_pin)])
    async def test_reminder_notification() -> dict[str, Any]:
        sample = {
            "activity_id": "sample-reminder",
            "title": "Chương trình tham quan thực tế / Hoạt động ĐRL (Mẫu)",
            "start_at_iso": "2026-12-25T07:00:00+07:00",
            "end_at_iso": "2026-12-25T15:00:00+07:00",
            "location": "Sảnh C1 — ĐH Bách khoa Hà Nội",
            "points_hint": 4,
            "criteria_ids": ["Nhóm 2"],
            "url": "https://ctsv.hust.edu.vn/hoat-dong",
        }
        title, body = format_reminder_alert(sample, "2h")
        return await notifier.send_multi(
            event_type="reminder",
            ref_id="sample-reminder-2h",
            title=title,
            body=body,
            url=sample["url"],
            priority=5,
            tags="alarm_clock,calendar",
            action_label="Mở trên CTSV",
        )

    @app.post("/api/notifications/flush-digest", dependencies=[Depends(require_pin)])
    async def flush_digest_now() -> dict[str, Any]:
        return await notifier.flush_morning_digest()

    # ── Mode C Sync (Tampermonkey + Bookmarklet + Upload) ───────────
    @app.get("/api/sync/tampermonkey.user.js", dependencies=[Depends(require_sync_key)])
    def get_tampermonkey_script() -> PlainTextResponse:
        script = generate_tampermonkey_script(settings.app_base_url, settings.sync_api_key)
        return PlainTextResponse(script, media_type="application/javascript; charset=utf-8")

    @app.post("/api/sync/import", dependencies=[Depends(require_sync_key)])
    async def import_sync_data(payload: SyncImportPayload) -> dict[str, Any]:
        counts = hoatdong_provider.import_payload(payload.model_dump())
        db.update_sync_status(
            "hoat_dong",
            success=True,
            items_count=counts["imported_activities"],
            error=None,
            mode_used=payload.source,
        )
        # Switch off demo mode automatically when real data arrives
        if counts["imported_activities"] > 0 or counts["imported_criteria"] > 0:
            if db.get_runtime_config().get("demo_mode"):
                db.set_setting("demo_mode", False)
                db.clear_demo_data()
                hoatdong_provider.import_payload(payload.model_dump())
        return {"ok": True, **counts}

    # ── Single-Origin Static PWA Serving ────────────────────────────
    if FRONTEND_DIST_DIR.exists():
        assets_dir = FRONTEND_DIST_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> Response:
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            target = (FRONTEND_DIST_DIR / full_path).resolve()
            try:
                target.relative_to(FRONTEND_DIST_DIR.resolve())
                if full_path and target.is_file():
                    return FileResponse(str(target))
            except ValueError:
                pass
            index_file = FRONTEND_DIST_DIR / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file))
            return JSONResponse({"status": "ok", "message": "Frontend not built yet."})

    return app


app = create_app()
