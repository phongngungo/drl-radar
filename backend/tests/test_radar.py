"""Comprehensive pytest suite for HUST ĐRL Radar."""
from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.demo_seed import DEMO_ACTIVITIES, DEMO_CRITERIA, DEMO_GROUPS
from backend.database import Database
from backend.engine.drl_solver import (
    compute_group_summary,
    evaluate_activity,
    evaluate_and_rank_activities,
    solve_optimal_plan,
)
from backend.main import create_app
from backend.watcher.datve_watcher import process_ticket_events_scan
from backend.watcher.hoatdong_watcher import process_activities_scan
from backend.watcher.notifier import MultiChannelNotifier, is_in_quiet_hours

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


@pytest.fixture
def temp_db(tmp_path) -> Database:
    db = Database(tmp_path / "test_radar.db")
    for g in DEMO_GROUPS:
        db.upsert_group(g)
    for c in DEMO_CRITERIA:
        db.upsert_criterion(c, respect_manual_override=False)
    return db


def test_marginal_gain_zero_for_earned_pending_and_capped():
    groups = DEMO_GROUPS
    criteria = DEMO_CRITERIA

    # 1. Parent group TC1 is already 25/25 (maxed!) even though TC1.4 is MISSING -> effective gain MUST be 0
    capped_act = {"id": "a-cap", "title": "Legal", "criteria_ids": ["TC1.4"], "status": "OPEN"}
    ev_cap = evaluate_activity(capped_act, groups, criteria, count_pending_as_owned=True)
    assert ev_cap["effective_gain"] == 0
    assert ev_cap["is_hidden_by_default"] is True
    assert "TC1" in ev_cap["filter_reason"]

    # 2. Criterion TC3.2 is already EARNED -> effective gain MUST be 0
    earned_act = {"id": "a-earn", "title": "Sport", "criteria_ids": ["TC3.2"], "status": "OPEN"}
    ev_earn = evaluate_activity(earned_act, groups, criteria, count_pending_as_owned=True)
    assert ev_earn["effective_gain"] == 0
    assert ev_earn["is_hidden_by_default"] is True

    # 3. Criterion TC2.4 is PENDING -> 0 when count_pending_as_owned=True, +3 when False
    pending_act = {"id": "a-pend", "title": "NCKH", "criteria_ids": ["TC2.4"], "status": "OPEN"}
    ev_p_true = evaluate_activity(pending_act, groups, criteria, count_pending_as_owned=True)
    ev_p_false = evaluate_activity(pending_act, groups, criteria, count_pending_as_owned=False)
    assert ev_p_true["effective_gain"] == 0
    assert ev_p_false["effective_gain"] == 3.0

    # Verify default ranking hides zero-gain activities
    ranked = evaluate_and_rank_activities(groups, criteria, DEMO_ACTIVITIES, count_pending_as_owned=True)
    ids = {a["id"] for a in ranked["activities"]}
    assert "demo-act-201" not in ids  # TC1 capped
    assert "demo-act-202" not in ids  # TC3.2 earned
    assert "demo-act-203" not in ids  # TC2.4 pending
    assert ranked["hidden_count"] == 3


def test_multi_group_combo_caps_independently():
    groups = [
        {"id": "TC1", "code": "TC1", "name": "G1", "short_name": "G1", "max_points": 25, "sort_order": 1},
        {"id": "TC2", "code": "TC2", "name": "G2", "short_name": "G2", "max_points": 20, "sort_order": 2},
        {"id": "TC3", "code": "TC3", "name": "G3", "short_name": "G3", "max_points": 20, "sort_order": 3},
    ]
    criteria = [
        {"id": "TC1.a", "group_id": "TC1", "code": "TC1.a", "name": "E1", "points": 24, "status": "EARNED"},
        {"id": "TC1.b", "group_id": "TC1", "code": "TC1.b", "name": "M1", "points": 5, "status": "MISSING"},  # capped to 1!
        {"id": "TC2.a", "group_id": "TC2", "code": "TC2.a", "name": "E2", "points": 17, "status": "EARNED"},
        {"id": "TC2.b", "group_id": "TC2", "code": "TC2.b", "name": "M2", "points": 6, "status": "MISSING"},  # capped to 3!
        {"id": "TC3.a", "group_id": "TC3", "code": "TC3.a", "name": "E3", "points": 5, "status": "EARNED"},
        {"id": "TC3.b", "group_id": "TC3", "code": "TC3.b", "name": "M3", "points": 4, "status": "MISSING"},  # full 4!
    ]
    combo = {
        "id": "combo-1",
        "title": "Mega Combo",
        "criteria_ids": ["TC1.b", "TC2.b", "TC3.b"],
        "status": "OPEN",
    }
    ev = evaluate_activity(combo, groups, criteria, count_pending_as_owned=True)
    # 1 (from TC1) + 3 (from TC2) + 4 (from TC3) = 8 (NOT 5+6+4=15)
    assert ev["effective_gain"] == 8.0
    breakdown = {b["group_id"]: b["effective_gain"] for b in ev["group_breakdown"]}
    assert breakdown == {"TC1": 1.0, "TC2": 3.0, "TC3": 4.0}


def test_optimal_target_planner_selects_minimum_subset():
    groups = [
        {"id": "TC2", "code": "TC2", "name": "G2", "short_name": "G2", "max_points": 20, "sort_order": 1},
        {"id": "TC3", "code": "TC3", "name": "G3", "short_name": "G3", "max_points": 20, "sort_order": 2},
    ]
    criteria = [
        {"id": "TC2.e", "group_id": "TC2", "code": "TC2.e", "name": "E", "points": 10, "status": "EARNED"},
        {"id": "TC2.m1", "group_id": "TC2", "code": "TC2.m1", "name": "M1", "points": 5, "status": "MISSING"},
        {"id": "TC2.m2", "group_id": "TC2", "code": "TC2.m2", "name": "M2", "points": 5, "status": "MISSING"},
        {"id": "TC3.e", "group_id": "TC3", "code": "TC3.e", "name": "E", "points": 10, "status": "EARNED"},
        {"id": "TC3.m1", "group_id": "TC3", "code": "TC3.m1", "name": "M1", "points": 5, "status": "MISSING"},
        {"id": "TC3.m2", "group_id": "TC3", "code": "TC3.m2", "name": "M2", "points": 5, "status": "MISSING"},
    ]
    activities = [
        {"id": "a1", "title": "Small 1", "criteria_ids": ["TC2.m1"], "status": "OPEN"},
        {"id": "a2", "title": "Small 2", "criteria_ids": ["TC2.m2"], "status": "OPEN"},
        {"id": "a3", "title": "Small 3", "criteria_ids": ["TC3.m1"], "status": "OPEN"},
        {"id": "combo", "title": "Big Combo", "criteria_ids": ["TC2.m1", "TC3.m1"], "status": "OPEN"},  # +10 in 1 act!
    ]
    # Current score = 20. Target = 30 -> needs +10 -> minimum subset size MUST be 1 ("combo")
    plan = solve_optimal_plan(30, groups, criteria, activities, count_pending_as_owned=True)
    assert plan["reached"] is True
    assert plan["algorithm"] == "exact_bnb"
    assert len(plan["selected_activities"]) == 1
    assert plan["selected_activities"][0]["id"] == "combo"
    assert plan["projected_score"] == 30.0


@pytest.mark.asyncio
async def test_baseline_seeding_and_duplicate_suppression(temp_db: Database):
    sent_calls: list[dict] = []

    class FakeNotifier(MultiChannelNotifier):
        async def send_multi(self, **kwargs):
            sent_calls.append(kwargs)
            return {"status": "sent", "channels": [{"channel": "ntfy", "ok": True}], "delivered_count": 1}

    notifier = FakeNotifier(temp_db)
    temp_db.set_setting("quiet_hours_enabled", False)
    temp_db.set_setting("min_notify_points", 1)

    # First run: baseline seeding MUST send ZERO notifications
    res1 = await process_activities_scan(temp_db, notifier, DEMO_ACTIVITIES[:4])
    assert res1["mode"] == "baseline_seed"
    assert res1["notified"] == 0
    assert len(sent_calls) == 0

    # Duplicate scan: MUST still send ZERO notifications
    res2 = await process_activities_scan(temp_db, notifier, DEMO_ACTIVITIES[:4])
    assert res2["mode"] == "incremental"
    assert res2["notified"] == 0
    assert len(sent_calls) == 0

    # Add 1 zero-gain activity (TC1 capped) + 1 valid positive-gain activity (TC2.6 +2đ)
    new_batch = DEMO_ACTIVITIES[:4] + [
        DEMO_ACTIVITIES[6],  # demo-act-201 (TC1.4 capped -> 0đ)
        DEMO_ACTIVITIES[4],  # demo-act-105 (TC2.6 -> +2đ)
    ]
    res3 = await process_activities_scan(temp_db, notifier, new_batch)
    assert res3["notified"] == 1
    assert res3["skipped"] == 1
    assert len(sent_calls) == 1
    assert "[+2đ ĐRL]" in sent_calls[0]["title"]

    # Re-scan same batch -> 0 repeat alerts
    res4 = await process_activities_scan(temp_db, notifier, new_batch)
    assert res4["notified"] == 0
    assert len(sent_calls) == 1


@pytest.mark.asyncio
async def test_quiet_hours_queue_hoatdong_and_bypass_datve(temp_db: Database):
    sent_calls: list[dict] = []

    class FakeNotifier(MultiChannelNotifier):
        async def send_multi(self, **kwargs):
            sent_calls.append(kwargs)
            return {"status": "sent", "channels": [{"channel": "ntfy", "ok": True}], "delivered_count": 1}

    notifier = FakeNotifier(temp_db)
    temp_db.set_setting("quiet_hours_enabled", True)
    temp_db.set_setting("quiet_hours_start", "23:00")
    temp_db.set_setting("quiet_hours_end", "06:30")
    temp_db.set_setting("bypass_quiet_for_datve", True)

    night_dt = datetime(2026, 12, 24, 1, 30, tzinfo=VN_TZ)
    assert is_in_quiet_hours(night_dt, "23:00", "06:30", True) is True

    # Seed baseline first
    await process_activities_scan(temp_db, notifier, [DEMO_ACTIVITIES[0]], now_local=night_dt)
    assert len(sent_calls) == 0

    # New /hoat-dong during quiet hours -> MUST be queued, NOT sent immediately
    res_hd = await process_activities_scan(
        temp_db, notifier, [DEMO_ACTIVITIES[0], DEMO_ACTIVITIES[4]], now_local=night_dt
    )
    assert res_hd["queued"] == 1
    assert res_hd["notified"] == 0
    assert len(sent_calls) == 0
    assert len(temp_db.list_pending_queue()) == 1

    # New /dat-ve during quiet hours with bypass=True -> MUST send immediately with Priority 5!
    new_event = [
        {
            "event_id": "ev-urgent-1",
            "title": "Đêm nhạc Chào Xuân",
            "status": "Đang mở đăng ký",
            "remaining_slots": 50,
            "total_slots": 500,
            "category": "upcoming",
            "url": "https://ctsv.hust.edu.vn/dat-ve",
        }
    ]
    res_dv = await process_ticket_events_scan(temp_db, notifier, new_event, now_local=night_dt)
    assert res_dv["notified"] == 1
    assert res_dv["bypassed_quiet"] is True
    assert len(sent_calls) == 1
    assert sent_calls[0]["priority"] == 5
    assert sent_calls[0]["event_type"] == "dat_ve"

    # Flushing morning digest sends queued /hoat-dong item and clears queue
    flush = await notifier.flush_morning_digest()
    assert flush["flushed"] == 1
    assert len(temp_db.list_pending_queue()) == 0
    assert len(sent_calls) == 2
    assert sent_calls[1]["event_type"] == "digest"


@pytest.mark.asyncio
async def test_multichannel_notifier_continues_when_one_channel_fails(temp_db: Database):
    temp_db.set_setting("ntfy_enabled", True)
    temp_db.set_setting("ntfy_server", "https://ntfy.test")
    temp_db.set_setting("ntfy_topic", "hust-test-topic")
    temp_db.set_setting("pushplus_enabled", True)
    temp_db.set_setting("pushplus_token", "pp-token")
    temp_db.set_setting("telegram_enabled", True)
    temp_db.set_setting("telegram_bot_token", "123:abc")
    temp_db.set_setting("telegram_chat_id", "9999")

    called_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_urls.append(str(request.url))
        if "ntfy.test" in str(request.url):
            # Simulate ntfy network error / 500
            return httpx.Response(500, text="ntfy down")
        if "pushplus.plus" in str(request.url):
            return httpx.Response(200, json={"code": 200, "msg": "ok"})
        if "api.telegram.org" in str(request.url):
            return httpx.Response(200, json={"ok": True, "result": {}})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    notifier = MultiChannelNotifier(temp_db, transport=transport)
    res = await notifier.send_multi(
        event_type="dat_ve",
        title="[SĂN VÉ] Test parallel",
        body="Body text",
        url="https://ctsv.hust.edu.vn/dat-ve",
        priority=5,
        tags="rotating_light,ticket",
    )

    assert len(called_urls) == 3
    assert res["status"] == "partial"
    assert res["delivered_count"] == 2
    by_ch = {c["channel"]: c["ok"] for c in res["channels"]}
    assert by_ch == {"ntfy": False, "pushplus": True, "telegram": True}


def test_fastapi_pin_auth_and_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "api_test.db"))
    monkeypatch.setenv("APP_ACCESS_PIN", "1234")
    monkeypatch.setenv("ENABLE_SCHEDULER", "false")
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as client:
        # Public health works
        assert client.get("/api/health").status_code == 200

        # Protected endpoint rejects unauthenticated
        assert client.get("/api/radar").status_code == 401

        # Wrong PIN rejected
        assert client.post("/api/auth/login", json={"pin": "0000"}).status_code == 401

        # Correct PIN sets session cookie
        r_login = client.post("/api/auth/login", json={"pin": "1234"})
        assert r_login.status_code == 200
        assert r_login.json()["authenticated"] is True

        # Radar returns filtered recommendations & totals
        r_radar = client.get("/api/radar")
        assert r_radar.status_code == 200
        data = r_radar.json()
        assert data["demo_mode"] is True
        assert data["hidden_count"] == 3
        assert all(a["effective_gain"] > 0 for a in data["activities"])

        # Criteria cycling works
        r_crit = client.patch("/api/criteria/TC2.5", json={"status": "EARNED"})
        assert r_crit.status_code == 200
        assert r_crit.json()["criterion"]["status"] == "EARNED"

        # Optimal plan endpoint works
        r_plan = client.post("/api/plan", json={"target_score": 90})
        assert r_plan.status_code == 200
        assert "selected_activities" in r_plan.json()

        # Tickets endpoint works
        r_tickets = client.get("/api/tickets")
        assert r_tickets.status_code == 200
        assert len(r_tickets.json()["upcoming"]) >= 1

        # Delayed test endpoint schedules properly
        r_delay = client.post("/api/notifications/test-delayed", json={"delay_minutes": 15})
        assert r_delay.status_code == 200
        assert r_delay.json()["delay_minutes"] == 15
        assert r_delay.json()["status"] == "scheduled"

        # Settings never leak raw secret tokens
        client.patch("/api/settings", json={"pushplus_token": "super-secret-token-12345"})
        r_set = client.get("/api/settings")
        assert r_set.status_code == 200
        assert "super-secret-token-12345" not in json.dumps(r_set.json())
        assert "••••" in r_set.json()["config"]["pushplus_token"]

        # SYNC_API_KEY authenticates import endpoint
        r_import = client.post(
            "/api/sync/import",
            json={
                "source": "tampermonkey",
                "activities": [{"id": "sync-1", "title": "Imported Activity", "criteria_ids": ["TC3.4"]}],
            },
        )
        assert r_import.status_code == 200
        assert r_import.json()["imported_activities"] == 1

    get_settings.cache_clear()

def test_real_hust_ctsv_and_bknexus_normalizers():
    from backend.providers.datve_provider import normalize_bknexus_event
    from backend.providers.ictsv_provider import normalize_activity, parse_criteria_lst, parse_criteria_tree

    # Real CriteriaLst string format returned by GetActivityById
    raw_crit_str = "[{'CGroupId': 0, 'CId': 123, 'CName': 'Hướng nghiệp', 'CMaxPoint': 3.0}, {'CId': 115, 'CName': 'SHCD', 'CMaxPoint': 6.0}]"
    assert parse_criteria_lst(raw_crit_str) == ["123", "115"]

    raw_act = {
        "AId": 16125,
        "AName": "Tham quan LG Electronics",
        "GName": "Tổ hỗ trợ việc làm",
        "APlace": "Sảnh C1",
        "Deadline": "2099-12-25 15:00:00",
        "StartTime": "2099-12-25 07:00:00",
        "FinishTime": "2099-12-25 15:00:00",
        "AStatus": 1,
        "CriteriaLst": raw_crit_str,
    }
    norm_act = normalize_activity(raw_act, source="ctsv_public_api")
    assert norm_act is not None
    assert norm_act["id"] == "16125"
    assert norm_act["criteria_ids"] == ["123", "115"]
    assert norm_act["status"] == "OPEN"

    # Real GetCriteriaTypeDetails response structure
    tree = {
        "RespCode": 0,
        "CriteriaTypeDetailsLst": [
            {
                "CTId": 6,
                "CTName": "Chấp hành pháp luật",
                "CTPoint": 25.0,
                "TCTPoint": 0.0,
                "CTMaxPoint": 25.0,
                "CriteriaGroupDetailsLst": [
                    {
                        "CGName": "Nhóm 1.1",
                        "UserCriteriaDetailsLst": [
                            {
                                "CId": 114,
                                "CName": "Hiểu biết pháp luật",
                                "UCPoint": 6.0,
                                "TCPoint": 0.0,
                                "CMaxPoint": 6.0,
                                "UserCriteriaActivityLst": [{"UCAStatus": 1}],
                            },
                            {
                                "CId": 115,
                                "CName": "Sinh hoạt công dân",
                                "UCPoint": 0.0,
                                "TCPoint": 0.0,
                                "CMaxPoint": 6.0,
                                "UserCriteriaActivityLst": [{"UCAStatus": 0}],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    gs, cs = parse_criteria_tree(tree)
    assert gs[0]["id"] == "TC1" and gs[0]["max_points"] == 25.0
    assert {c["id"]: c["status"] for c in cs} == {"114": "EARNED", "115": "PENDING"}

    # Real bknexus/Event/GetEvents item
    ev = normalize_bknexus_event({
        "Id": 27,
        "Title": "Sự kiện thật",
        "Location": "C2",
        "StartTime": "2026-10-26 08:00:00",
        "EndTime": "2026-10-26 11:30:00",
        "Capacity": 300,
        "Registered": 269,
        "Remaining": 0,
        "SoldOut": True,
        "State": "ENDED",
        "StateText": "Đã diễn ra",
    })
    assert ev is not None
    assert ev["event_id"] == "bknexus-27"
    assert ev["category"] == "past"
    assert ev["total_slots"] == 300
    assert ev["remaining_slots"] == 0


def test_registered_exclusion_full_flags_and_ci_anonymous_output(tmp_path, monkeypatch):
    from backend.engine.drl_solver import compute_completed_flags
    from backend.run_once import format_ci_summary

    # 1. is_criterion_full & is_group_full flags
    g_flags, _, c_flags, completed = compute_completed_flags(
        DEMO_GROUPS, DEMO_CRITERIA, count_pending_as_owned=True
    )
    tc1 = next(g for g in g_flags if g["id"] == "TC1")
    tc2 = next(g for g in g_flags if g["id"] == "TC2")
    assert tc1["is_group_full"] is True
    assert tc2["is_group_full"] is False
    assert completed["full_groups_count"] == 1
    assert any("TC1: 25/25" in lbl for lbl in completed["full_groups_labels"])
    tc1_4 = next(c for c in c_flags if c["id"] == "TC1.4")
    assert tc1_4["is_parent_group_full"] is True
    assert tc1_4["is_criterion_full"] is False  # group full hides it in UI!
    tc2_4 = next(c for c in c_flags if c["id"] == "TC2.4")
    assert tc2_4["is_criterion_full"] is True  # PENDING when count_pending_as_owned=True

    # 2. Registered activities appear in /api/activities/registered & excluded from /api/radar
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "reg_test.db"))
    monkeypatch.setenv("APP_ACCESS_PIN", "202211")
    monkeypatch.setenv("ENABLE_SCHEDULER", "false")
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as client:
        assert client.post("/api/auth/login", json={"pin": "202211"}).status_code == 200
        # Before registering, demo-act-101 is in radar recommendations
        before_ids = {a["id"] for a in client.get("/api/radar").json()["activities"]}
        assert "demo-act-101" in before_ids

        r_mark = client.post(
            "/api/activities/demo-act-101/register-status",
            json={"reg_status": "REGISTERED_UPCOMING"},
        )
        assert r_mark.status_code == 200

        # Excluded from radar recommendations
        after_ids = {a["id"] for a in client.get("/api/radar").json()["activities"]}
        assert "demo-act-101" not in after_ids

        # Appears in /api/activities/registered
        reg_resp = client.get("/api/activities/registered").json()
        assert reg_resp["summary"]["upcoming_count"] == 1
        assert reg_resp["items"][0]["activity_id"] == "demo-act-101"

        # /api/criteria returns completed_summary & full flags
        # Registering demo-act-101 unlocked TC2.5 (+3 -> TC2 reaches 20/20!), so both TC1 and TC2 are now full
        crit_resp = client.get("/api/criteria").json()
        assert crit_resp["completed_summary"]["full_groups_count"] == 2
        assert any(g["id"] == "TC1" and g["is_group_full"] for g in crit_resp["groups"])
        assert any(g["id"] == "TC2" and g["is_group_full"] for g in crit_resp["groups"])
    get_settings.cache_clear()

    # 3. CI_MODE summary output contains ZERO secrets / personal identifiers
    line = format_ci_summary({
        "dat_ve": {"new": 0, "notified": 0, "secret_title": "Hội thảo mật"},
        "hoat_dong": {"total": 18, "notified": 1, "mssv": "209999999"},
        "reminders": {"checked": 4, "sent": 1, "location": "C2"},
    })
    assert line == "dat-ve: 0 scanned, 0 new, 0 alerted () | hoat-dong: 18 scanned, 1 alerted | reminders: checked=4 sent=1"
    for forbidden in ("209999999", "Hội thảo mật", "C2", "ntfy"):
        assert forbidden not in line


@pytest.mark.asyncio
async def test_public_hoatdong_datve_mention_triggers_urgent_alert(temp_db: Database):
    from backend.providers.ictsv_provider import normalize_activity

    sent_calls: list[dict] = []

    class FakeNotifier(MultiChannelNotifier):
        async def send_multi(self, **kwargs):
            sent_calls.append(kwargs)
            return {"status": "sent", "channels": [{"channel": "ntfy", "ok": True}], "delivered_count": 1}

    notifier = FakeNotifier(temp_db)
    temp_db.set_setting("quiet_hours_enabled", False)

    # Seed baseline with 1 activity
    await process_activities_scan(temp_db, notifier, [DEMO_ACTIVITIES[0]])
    assert len(sent_calls) == 0

    # New public activity whose ADesc links to /dat-ve (even with NO ĐRL criteria!) -> Priority 5 alert!
    ticket_act = normalize_activity(
        {
            "AId": 99999,
            "AName": "Talkshow đặc biệt — mở đăng ký vé",
            "ADesc": '<p>Sinh viên đặt vé tại: <a href="../../dat-ve">đây</a></p>',
            "AStatus": 1,
            "Deadline": "2099-12-30 17:00:00",
        },
        source="ctsv_public_api",
    )
    assert ticket_act is not None and ticket_act["raw"]["mentions_ticket"] is True

    res = await process_activities_scan(temp_db, notifier, [DEMO_ACTIVITIES[0], ticket_act])
    assert res["notified"] == 1
    assert len(sent_calls) == 1
    assert sent_calls[0]["priority"] == 5
    assert sent_calls[0]["event_type"] == "dat_ve"
    assert "SĂN VÉ" in sent_calls[0]["title"]
