"""/hoat-dong & personal ĐRL criteria provider wired to REAL HUST CTSV endpoints.

Verified live against https://ctsv.hust.edu.vn (2026-12-23):
  - Public activities: POST https://ctsv.hust.edu.vn/CTSV/Activity/GetPublishActivity
      Body: {"NumberRow": 50, "PageNumber": 1}
      Returns: RespCode, Activities[] (AId, ACode, AName, AType, StartTime, FinishTime, APlace, GName, AStatus, Deadline)
  - Activity criteria details (public!): POST https://ctsv.hust.edu.vn/CTSV/Activity/GetActivityById
      Body: {"AId": <int>}
      Returns: Activities[0].CriteriaLst (list of dicts with CId, CName, CMaxPoint)
  - Personal ĐRL 5-group criteria tree (via saved Office 365 browser profile — zero password stored!):
      POST https://ctsv.hust.edu.vn/CTSV/Criteria/GetCriteriaTypeDetails
      Body: {"UserCode": "<MSSV>", "Semester": "2026-1", "UserName": "<MSSV>"}
      Returns: RespCode, CriteriaTypeDetailsLst[] (CTId=6..10 -> TC1..TC5, CTName, CTPoint, TCTPoint, CTMaxPoint,
               CriteriaGroupDetailsLst[] -> UserCriteriaDetailsLst[] (UCId, CId, CName, UCPoint, TCPoint, CMaxPoint,
               Proof, UserCriteriaActivityLst[]))
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from ..config import CONFIG_DIR, get_settings
from ..demo_seed import DEMO_ACTIVITIES, DEMO_CRITERIA, DEMO_GROUPS
from ..database import Database
from ..engine.time_utils import now_vn, parse_vn_datetime
from .auth_manager import ICTSVAuthManager

logger = logging.getLogger(__name__)

CTSV_PUBLISH_ACTIVITY_URL = "https://ctsv.hust.edu.vn/CTSV/Activity/GetPublishActivity"
CTSV_ACTIVITY_BY_ID_URL = "https://ctsv.hust.edu.vn/CTSV/Activity/GetActivityById"
CTSV_CRITERIA_URL = "https://ctsv.hust.edu.vn/CTSV/Criteria/GetCriteriaTypeDetails"
CTSV_SEMESTER_URL = "https://ctsv.hust.edu.vn/CTSV/Point/GetSemester"

# Real HUST CTId -> 5-group mapping verified live
CTID_TO_GROUP: dict[int, tuple[str, str, str, int]] = {
    6: ("TC1", "TC1", "Pháp luật & Quy chế", 1),
    7: ("TC2", "TC2", "Học tập & NCKH", 2),
    8: ("TC3", "TC3", "CT-XH & Kỹ năng", 3),
    9: ("TC4", "TC4", "Cộng đồng", 4),
    10: ("TC5", "TC5", "Đoàn thể & Khen thưởng", 5),
}


def _extract_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("Activities", "ActivityLst", "Data", "data", "items", "list", "List", "CriteriaLst", "results"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
        nested = payload.get("data") or payload.get("Data")
        if isinstance(nested, dict):
            return _extract_list(nested)
    return []


def _parse_iso_vietnam(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if "T" in s:
        return s
    try:
        dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
        return dt.strftime("%Y-%m-%dT%H:%M:%S+07:00")
    except ValueError:
        return s


def parse_criteria_lst(raw_val: Any) -> list[str]:
    """Parse real CTSV CriteriaLst field (list of dicts or stringified list) into CId strings."""
    if not raw_val:
        return []
    items: list[Any] = []
    if isinstance(raw_val, list):
        items = raw_val
    elif isinstance(raw_val, str):
        s = raw_val.strip()
        if not s:
            return []
        try:
            items = json.loads(s)
        except json.JSONDecodeError:
            # Handle Python-repr string if API returns single quotes
            found = re.findall(r"['\"]?CId['\"]?\s*:\s*(\d+)", s)
            if found:
                return list(dict.fromkeys(found))
            return [x.strip() for x in re.split(r"[,;\s]+", s) if x.strip()]

    out: list[str] = []
    for c in items:
        if isinstance(c, dict):
            cid = c.get("CId") or c.get("id") or c.get("Code") or c.get("CCode")
            if cid is not None and str(cid).strip():
                out.append(str(cid).strip())
        elif c is not None and str(c).strip():
            out.append(str(c).strip())
    return list(dict.fromkeys(out))


def normalize_activity(raw: dict[str, Any], source: str = "ictsv") -> dict[str, Any] | None:
    aid = (
        raw.get("AId")
        or raw.get("id")
        or raw.get("ActivityId")
        or raw.get("activity_id")
        or raw.get("AGId")
    )
    title = (
        raw.get("AName")
        or raw.get("title")
        or raw.get("ActivityName")
        or raw.get("Name")
        or raw.get("name")
    )
    if not aid or not title:
        return None

    criteria_ids = parse_criteria_lst(
        raw.get("CriteriaLst") or raw.get("criteria_ids") or raw.get("ACriteriaLst") or raw.get("CIds")
    )

    slots_total = raw.get("slots_total") or raw.get("MaxMember") or raw.get("Quantity")
    slots_registered = raw.get("Registered") or raw.get("CurrentMember")
    slots_remaining = raw.get("slots_remaining") or raw.get("RemainSlot")
    if slots_remaining is None and slots_total is not None and slots_registered is not None:
        try:
            slots_remaining = max(0, int(slots_total) - int(slots_registered))
        except (TypeError, ValueError):
            slots_remaining = None

    def _to_int(v: Any) -> int | None:
        try:
            return int(v) if v is not None and v != "" else None
        except (TypeError, ValueError):
            return None

    deadline_raw = str(raw.get("Deadline") or raw.get("deadline") or raw.get("EndRegister") or "").strip()
    start_raw = str(raw.get("StartTime") or raw.get("start_time") or raw.get("BeginTime") or "").strip()
    end_raw = str(raw.get("FinishTime") or raw.get("end_time") or raw.get("EndTime") or "").strip()

    # Determine OPEN vs CLOSED using AStatus and Deadline
    status_str = "OPEN"
    raw_status = raw.get("AStatus", raw.get("status", "OPEN"))
    if str(raw_status).upper() in ("CLOSED", "ENDED", "PAST", "0", "2"):
        status_str = "CLOSED"
    elif deadline_raw:
        try:
            dl = datetime.fromisoformat(_parse_iso_vietnam(deadline_raw).replace("Z", "+00:00"))
            if dl.tzinfo is None:
                dl = dl.replace(tzinfo=timezone.utc)
            if dl.timestamp() < datetime.now(timezone.utc).timestamp():
                status_str = "CLOSED"
        except ValueError:
            pass

    url = raw.get("url") or raw.get("Link") or f"https://ctsv.hust.edu.vn/hoat-dong/{aid}"
    if isinstance(url, str) and url.startswith("/"):
        url = f"https://ctsv.hust.edu.vn{url}"

    # Zero-auth backup signal: detect /dat-ve ticket events announced inside public activity description
    desc_low = str(raw.get("ADesc") or "").lower()
    mentions_ticket = any(k in desc_low for k in ("/dat-ve", "dat-ve", "đặt vé tại", "đặt vé online"))

    return {
        "id": str(aid),
        "title": str(title).strip(),
        "organizer": str(raw.get("GName") or raw.get("organizer") or raw.get("GroupName") or raw.get("Organizer") or "").strip(),
        "location": str(raw.get("APlace") or raw.get("location") or raw.get("Place") or raw.get("Address") or "").strip(),
        "deadline": _parse_iso_vietnam(deadline_raw),
        "start_time": _parse_iso_vietnam(start_raw),
        "end_time": _parse_iso_vietnam(end_raw),
        "url": str(url),
        "status": status_str,
        "slots_remaining": _to_int(slots_remaining),
        "slots_total": _to_int(slots_total),
        "criteria_ids": criteria_ids,
        "source": source,
        "is_demo": False,
        "raw": {
            "AId": aid,
            "AType": raw.get("AType"),
            "UAStatus": raw.get("UAStatus"),
            "AStatus": raw.get("AStatus"),
            "mentions_ticket": mentions_ticket,
        },
    }


def parse_criteria_tree(data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse REAL CTSV GetCriteriaTypeDetails response into (groups, criteria)."""
    groups: list[dict[str, Any]] = []
    criteria: list[dict[str, Any]] = []
    type_list = data.get("CriteriaTypeDetailsLst") or []

    for idx, ct in enumerate(type_list, start=1):
        ct_id = int(ct.get("CTId", idx + 5))
        gid, code, short_name, sort_order = CTID_TO_GROUP.get(
            ct_id, (f"TC{idx}", f"TC{idx}", f"Nhóm {idx}", idx)
        )
        groups.append(
            {
                "id": gid,
                "code": code,
                "name": str(ct.get("CTName") or short_name).strip(),
                "short_name": short_name,
                "max_points": float(ct.get("CTMaxPoint") or 20.0),
                "sort_order": sort_order,
            }
        )

        for cg in ct.get("CriteriaGroupDetailsLst") or []:
            cg_name = str(cg.get("CGName") or "").strip()
            for uc in cg.get("UserCriteriaDetailsLst") or []:
                cid = uc.get("CId")
                if cid is None:
                    continue
                max_pts = float(uc.get("CMaxPoint") or 0.0)
                uc_pts = float(uc.get("UCPoint") or 0.0)
                tc_pts = float(uc.get("TCPoint") or 0.0)
                act_lst = uc.get("UserCriteriaActivityLst") or []

                has_approved_act = any(int(a.get("UCAStatus") or 0) == 1 for a in act_lst)
                has_pending_act = any(int(a.get("UCAStatus") or 0) == 0 for a in act_lst)

                if tc_pts >= max_pts and max_pts > 0:
                    status = "EARNED"
                elif uc_pts >= max_pts and max_pts > 0:
                    status = "EARNED"
                elif has_approved_act and uc_pts > 0:
                    status = "EARNED"
                elif tc_pts > 0 or uc_pts > 0:
                    status = "EARNED"
                elif has_pending_act:
                    status = "PENDING"
                else:
                    status = "MISSING"

                criteria.append(
                    {
                        "id": str(cid),
                        "group_id": gid,
                        "code": f"{code}.{cid}",
                        "name": str(uc.get("CName") or f"Tiêu chí {cid}").strip(),
                        "description": cg_name,
                        "points": max_pts,
                        "status": status,
                        "is_demo": False,
                    }
                )
    return groups, criteria


def normalize_criterion(raw: dict[str, Any]) -> dict[str, Any] | None:
    cid = raw.get("CId") or raw.get("id") or raw.get("Code") or raw.get("code")
    name = raw.get("CName") or raw.get("name") or raw.get("Name") or raw.get("Title")
    if not cid or not name:
        return None
    gid = raw.get("group_id") or raw.get("CGId") or raw.get("GroupId") or raw.get("GroupCode") or "TC1"
    gid_str = str(gid).strip()
    if re.fullmatch(r"[1-5]", gid_str):
        gid_str = f"TC{gid_str}"
    elif not gid_str.upper().startswith("TC"):
        m = re.search(r"([1-5])", str(cid))
        gid_str = f"TC{m.group(1)}" if m else "TC1"

    try:
        points = float(raw.get("CMaxPoint") or raw.get("points") or raw.get("MaxPoint") or raw.get("Point") or 0)
    except (TypeError, ValueError):
        points = 0.0

    raw_status = str(raw.get("status") or raw.get("Status") or "").upper()
    if raw_status in ("EARNED", "APPROVED", "DONE", "COMPLETED", "DA_DUYET", "2"):
        status = "EARNED"
    elif raw_status in ("PENDING", "WAITING", "REGISTERED", "CHO_DUYET", "1"):
        status = "PENDING"
    elif raw.get("earned") is True or raw.get("IsEarned") is True:
        status = "EARNED"
    elif raw.get("pending") is True or raw.get("IsPending") is True:
        status = "PENDING"
    else:
        status = "MISSING"

    return {
        "id": str(cid).strip(),
        "group_id": gid_str,
        "code": str(raw.get("code") or cid).strip(),
        "name": str(name).strip(),
        "description": str(raw.get("description") or raw.get("Description") or "").strip(),
        "points": points,
        "status": status,
        "is_demo": False,
    }


def generate_tampermonkey_script(app_base_url: str, sync_api_key: str) -> str:
    endpoint = f"{app_base_url.rstrip('/')}/api/sync/import"
    return f"""// ==UserScript==
// @name         HUST ĐRL Radar — Silent Auto Sync
// @namespace    https://hust-drl-radar.local
// @version      1.1.0
// @description  Tự động đồng bộ hoạt động & tiêu chí ĐRL từ ctsv.hust.edu.vn về HUST ĐRL Radar
// @match        https://ctsv.hust.edu.vn/*
// @grant        GM_xmlhttpRequest
// @connect      *
// @run-at       document-start
// ==/UserScript==

(function () {{
  'use strict';
  const RADAR_URL = {json.dumps(endpoint)};
  const SYNC_KEY = {json.dumps(sync_api_key)};
  const captured = [];
  let flushTimer = null;

  function looksRelevant(url) {{
    return /(GetPublishActivity|GetActivityByUser|GetCriteriaTypeDetails|Event\\/GetEvents)/i.test(url || '');
  }}

  function scheduleFlush() {{
    if (flushTimer) clearTimeout(flushTimer);
    flushTimer = setTimeout(() => {{
      if (!captured.length) return;
      const batch = captured.splice(0, captured.length);
      const body = JSON.stringify({{
        source: 'tampermonkey',
        url: location.href,
        raw_payloads: batch,
      }});
      if (typeof GM_xmlhttpRequest === 'function') {{
        GM_xmlhttpRequest({{
          method: 'POST',
          url: RADAR_URL,
          headers: {{ 'Content-Type': 'application/json', 'X-Sync-Key': SYNC_KEY }},
          data: body,
        }});
      }} else {{
        fetch(RADAR_URL, {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json', 'X-Sync-Key': SYNC_KEY }},
          body,
        }}).catch(() => {{}});
      }}
    }}, 1500);
  }}

  const origFetch = window.fetch;
  window.fetch = async function (...args) {{
    const res = await origFetch.apply(this, args);
    try {{
      const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
      if (looksRelevant(url)) {{
        res.clone().json().then(data => {{
          captured.push({{ url, data, ts: new Date().toISOString() }});
          scheduleFlush();
        }}).catch(() => {{}});
      }}
    }} catch (e) {{}}
    return res;
  }};

  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {{
    this.__radarUrl = url;
    return origOpen.apply(this, arguments);
  }};
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {{
    this.addEventListener('load', function () {{
      try {{
        if (looksRelevant(this.__radarUrl) && this.responseText && /^[\\{{\\[]/.test(this.responseText.trim())) {{
          captured.push({{ url: this.__radarUrl, data: JSON.parse(this.responseText), ts: new Date().toISOString() }});
          scheduleFlush();
        }}
      }} catch (e) {{}}
    }});
    return origSend.apply(this, arguments);
  }};
}})();
"""


def generate_bookmarklet(app_base_url: str, sync_api_key: str) -> str:
    endpoint = f"{app_base_url.rstrip('/')}/api/sync/import"
    js = (
        f"(() => {{"
        f"const cards = Array.from(document.querySelectorAll('a[href*=\"hoat-dong\"], .activity-item, .el-card')).slice(0,80)"
        f".map((el,i) => ({{id:'bm-'+i+'-'+(el.getAttribute('href')||el.innerText).slice(0,16).replace(/\\W/g,''),"
        f"title:(el.innerText||'').trim().split('\\n')[0].slice(0,140),url:el.href||location.href}}))"
        f".filter(x => x.title.length > 5);"
        f"fetch({json.dumps(endpoint)},{{method:'POST',headers:{{'Content-Type':'application/json','X-Sync-Key':{json.dumps(sync_api_key)}}},"
        f"body:JSON.stringify({{source:'bookmarklet',url:location.href,activities:cards}})}})"
        f".then(r=>r.json()).then(d=>alert('HUST ĐRL Radar: Đã đồng bộ '+(d.imported_activities||0)+' hoạt động.'))"
        f".catch(e=>alert('Lỗi đồng bộ: '+e));"
        f"}})()"
    )
    return "javascript:" + js


class HoatDongProvider:
    def __init__(self, db: Database, auth_manager: ICTSVAuthManager) -> None:
        self.db = db
        self.auth = auth_manager
        self.settings = get_settings()
        self.discovered_path: Path = CONFIG_DIR / "discovered_ictsv.json"

    def seed_demo_data(self, force: bool = False) -> dict[str, int]:
        existing_groups = self.db.list_groups()
        if not existing_groups or force:
            for g in DEMO_GROUPS:
                self.db.upsert_group(g)
        existing_criteria = self.db.list_criteria()
        if not existing_criteria or force:
            for c in DEMO_CRITERIA:
                self.db.upsert_criterion(c, respect_manual_override=not force)
        existing_activities = self.db.list_activities()
        if not existing_activities or force:
            for a in DEMO_ACTIVITIES:
                self.db.upsert_activity(a)
        return {
            "groups": len(DEMO_GROUPS),
            "criteria": len(DEMO_CRITERIA),
            "activities": len(DEMO_ACTIVITIES),
        }

    def ensure_groups_present(self) -> None:
        if not self.db.list_groups():
            for g in DEMO_GROUPS:
                self.db.upsert_group(g)

    def normalize_registered_activity(self, raw: dict[str, Any], source: str = "ictsv_user") -> dict[str, Any] | None:
        aid = raw.get("AId") or raw.get("id") or raw.get("ActivityId") or raw.get("activity_id")
        title = raw.get("AName") or raw.get("title") or raw.get("ActivityName") or raw.get("Name")
        if not aid or not title:
            return None
        start_dt = parse_vn_datetime(raw.get("StartTime") or raw.get("start_at_iso") or raw.get("start_time"))
        end_dt = parse_vn_datetime(raw.get("FinishTime") or raw.get("end_at_iso") or raw.get("end_time"))
        ua_status = raw.get("UAStatus")
        now = now_vn()

        if str(raw.get("reg_status") or "") in ("REGISTERED_UPCOMING", "PENDING_PROOF", "APPROVED", "REJECTED"):
            reg_status = str(raw["reg_status"])
        elif ua_status == 2:
            reg_status = "APPROVED"
        elif ua_status == 3:
            reg_status = "REJECTED"
        elif end_dt and end_dt < now:
            reg_status = "PENDING_PROOF"
        elif start_dt and start_dt < now and not end_dt:
            reg_status = "PENDING_PROOF"
        else:
            reg_status = "REGISTERED_UPCOMING"

        criteria_ids = parse_criteria_lst(raw.get("CriteriaLst") or raw.get("criteria_ids") or raw.get("ACriteriaLst"))
        url = raw.get("url") or f"https://ctsv.hust.edu.vn/hoat-dong/{aid}"
        return {
            "activity_id": str(aid),
            "title": str(title).strip(),
            "organizer": str(raw.get("GName") or raw.get("organizer") or "").strip(),
            "location": str(raw.get("APlace") or raw.get("location") or "").strip(),
            "start_at_iso": start_dt.isoformat() if start_dt else "",
            "end_at_iso": end_dt.isoformat() if end_dt else "",
            "url": str(url),
            "criteria_ids": criteria_ids,
            "points_hint": float(raw.get("points_hint") or 0.0),
            "reg_status": reg_status,
            "is_demo": bool(raw.get("is_demo", False)),
            "source": source,
        }

    async def fetch_registered_activities(self) -> tuple[list[dict[str, Any]], str]:
        """Fetch user's registered activities via saved Office 365 browser profile."""
        cfg = self.db.get_runtime_config()
        if cfg.get("demo_mode"):
            return [], "demo_seed"
        if not self.auth.has_browser_profile:
            return [], "no_browser_profile"

        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return [], "playwright_unavailable"

        captured: dict[str, Any] = {}
        try:
            async with async_playwright() as p:
                launch_opts: dict[str, Any] = {}
                try:
                    tb = await p.chromium.launch(headless=True)
                    await tb.close()
                except Exception:
                    for ch in ("msedge", "chrome"):
                        try:
                            tb = await p.chromium.launch(headless=True, channel=ch)
                            await tb.close()
                            launch_opts["channel"] = ch
                            break
                        except Exception:
                            continue

                ctx = await p.chromium.launch_persistent_context(
                    user_data_dir=self.settings.browser_profile_dir,
                    headless=True,
                    locale="vi-VN",
                    **launch_opts,
                )
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()

                async def on_response(resp) -> None:
                    if "GetActivityByUser" in resp.url:
                        try:
                            body = await resp.json()
                            if isinstance(body, dict) and body.get("RespCode") == 0:
                                captured["items"] = body.get("Activities") or []
                            elif isinstance(body, dict) and body.get("RespCode") in (104, 401, 403):
                                captured["auth_expired"] = True
                        except Exception:
                            pass

                page.on("response", lambda resp: asyncio.create_task(on_response(resp)))
                await page.goto("https://ctsv.hust.edu.vn/cham-diem-ren-luyen", wait_until="networkidle", timeout=30000)
                await page.wait_for_timeout(2000)

                if "/login" in page.url.lower():
                    await ctx.close()
                    return [], "auth_expired"

                # Invoke GetActivityByUser inside browser context using ADAL Bearer token from localStorage
                if "items" not in captured and not captured.get("auth_expired"):
                    cookies = await ctx.cookies("https://ctsv.hust.edu.vn")
                    cmap = {c["name"]: c["value"] for c in cookies}
                    user_code = cmap.get("UserName", "")
                    adal_token = await page.evaluate(
                        "() => window.localStorage.getItem('adal.access.token.keyhttps://ctsv.hust.edu.vn') || ''"
                    )
                    if user_code and adal_token:
                        res = await page.evaluate(
                            """async (args) => {
                                const r = await fetch('/CTSV/Activity/GetActivityByUser', {
                                    method: 'POST',
                                    headers: {
                                        'Content-Type': 'application/json',
                                        'Authorization': 'Bearer ' + args.tok,
                                    },
                                    body: JSON.stringify({
                                        UserCode: args.user,
                                        UserName: args.user,
                                        TokenCode: '',
                                        Search: '',
                                        NumberRow: 30,
                                        PageNumber: 1,
                                    }),
                                });
                                return await r.json();
                            }""",
                            {"user": user_code, "tok": adal_token},
                        )
                        if isinstance(res, dict) and res.get("RespCode") == 0:
                            captured["items"] = res.get("Activities") or []
                        elif isinstance(res, dict) and res.get("RespCode") in (104, 401, 403):
                            captured["auth_expired"] = True
                    else:
                        captured["auth_expired"] = True

                await ctx.close()
        except Exception as exc:
            logger.warning("Playwright registered activities sync failed: %s", exc)
            return [], f"error:{exc}"

        if captured.get("auth_expired"):
            return [], "auth_expired"

        raw_items = captured.get("items") or []
        # Enrich with real CriteriaLst from public GetActivityById
        if raw_items:
            sem = asyncio.Semaphore(8)
            async with httpx.AsyncClient(timeout=15.0) as client:
                async def _enrich_reg(raw_a: dict[str, Any]) -> dict[str, Any]:
                    aid = raw_a.get("AId")
                    if aid and not raw_a.get("CriteriaLst"):
                        async with sem:
                            try:
                                dr = await client.post(
                                    CTSV_ACTIVITY_BY_ID_URL,
                                    json={"AId": aid},
                                    headers={"Content-Type": "application/json"},
                                )
                                if dr.status_code == 200:
                                    detail = (dr.json().get("Activities") or [{}])[0]
                                    if detail.get("CriteriaLst"):
                                        return {**raw_a, "CriteriaLst": detail["CriteriaLst"]}
                            except Exception:
                                pass
                    return raw_a

                raw_items = list(await asyncio.gather(*(_enrich_reg(a) for a in raw_items)))

        parsed = []
        for r in raw_items:
            norm = self.normalize_registered_activity(r, source="ctsv_user_api")
            if norm:
                parsed.append(norm)
        return parsed, "ctsv_user_api" if parsed else "empty"

    async def fetch_activities(self, notifier: Any = None, max_items: int = 30) -> tuple[list[dict[str, Any]], str]:
        """Fetch REAL published activities from CTSV (public endpoint!) and enrich each with CriteriaLst."""
        cfg = self.db.get_runtime_config()
        if cfg.get("demo_mode"):
            self.seed_demo_data(force=False)
            return list(DEMO_ACTIVITIES), "demo_seed"

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.post(
                    CTSV_PUBLISH_ACTIVITY_URL,
                    json={"NumberRow": max_items, "PageNumber": 1},
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                )
                if r.status_code != 200:
                    return [], f"http_{r.status_code}"
                data = r.json()
                raw_acts = data.get("Activities") or []

                # Enrich with real CriteriaLst from public GetActivityById (concurrent, capped at 8)
                sem = asyncio.Semaphore(8)

                async def _enrich(raw_a: dict[str, Any]) -> dict[str, Any] | None:
                    aid = raw_a.get("AId")
                    if aid and not raw_a.get("CriteriaLst"):
                        async with sem:
                            try:
                                dr = await client.post(
                                    CTSV_ACTIVITY_BY_ID_URL,
                                    json={"AId": aid},
                                    headers={"Content-Type": "application/json"},
                                )
                                if dr.status_code == 200:
                                    detail = (dr.json().get("Activities") or [{}])[0]
                                    if detail.get("CriteriaLst"):
                                        raw_a = {**raw_a, "CriteriaLst": detail["CriteriaLst"]}
                            except Exception:
                                pass
                    return normalize_activity(raw_a, source="ctsv_public_api")

                enriched = await asyncio.gather(*(_enrich(a) for a in raw_acts))
                parsed = [x for x in enriched if x is not None]
                return parsed, "ctsv_public_api"
        except Exception as exc:
            logger.warning("Failed to fetch real CTSV activities: %s", exc)
            return [], f"error:{exc}"

    async def fetch_personal_criteria(self, notifier: Any = None) -> tuple[list[dict[str, Any]], str]:
        """Fetch REAL 5-group personal ĐRL criteria tree via saved Office 365 browser profile."""
        cfg = self.db.get_runtime_config()
        if cfg.get("demo_mode"):
            self.seed_demo_data(force=False)
            return list(DEMO_CRITERIA), "demo_seed"

        if not self.auth.has_browser_profile:
            return [], "no_browser_profile"

        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return [], "playwright_unavailable"

        captured: dict[str, Any] = {}
        try:
            async with async_playwright() as p:
                launch_opts: dict[str, Any] = {}
                try:
                    tb = await p.chromium.launch(headless=True)
                    await tb.close()
                except Exception:
                    for ch in ("msedge", "chrome"):
                        try:
                            tb = await p.chromium.launch(headless=True, channel=ch)
                            await tb.close()
                            launch_opts["channel"] = ch
                            break
                        except Exception:
                            continue

                ctx = await p.chromium.launch_persistent_context(
                    user_data_dir=self.settings.browser_profile_dir,
                    headless=True,
                    locale="vi-VN",
                    **launch_opts,
                )
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()

                async def on_response(resp) -> None:
                    if "GetCriteriaTypeDetails" in resp.url:
                        try:
                            body = await resp.json()
                            if isinstance(body, dict) and body.get("RespCode") == 0:
                                captured["criteria_tree"] = body
                        except Exception:
                            pass

                page.on("response", lambda resp: asyncio.create_task(on_response(resp)))
                await page.goto("https://ctsv.hust.edu.vn/cham-diem-ren-luyen", wait_until="networkidle", timeout=30000)
                await page.wait_for_timeout(2500)
                await ctx.close()
        except Exception as exc:
            logger.warning("Playwright criteria sync failed: %s", exc)
            return [], f"error:{exc}"

        tree = captured.get("criteria_tree")
        if not tree:
            return [], "auth_expired_or_empty"

        groups, criteria = parse_criteria_tree(tree)
        for g in groups:
            self.db.upsert_group(g)
        return criteria, "ctsv_profile_api"

    def import_payload(self, payload: dict[str, Any]) -> dict[str, int]:
        """Parse imported JSON from Tampermonkey, Bookmarklet, or manual upload."""
        self.ensure_groups_present()
        imported_groups = 0
        imported_criteria = 0
        imported_activities = 0

        for g in payload.get("groups") or []:
            if isinstance(g, dict) and g.get("id") and g.get("name"):
                self.db.upsert_group(g)
                imported_groups += 1

        raw_criteria_list = list(payload.get("criteria") or [])
        raw_activity_list = list(payload.get("activities") or [])

        for rp in payload.get("raw_payloads") or []:
            url_low = str(rp.get("url") or "").lower()
            data = rp.get("data")
            if isinstance(data, dict) and "CriteriaTypeDetailsLst" in data:
                gs, cs = parse_criteria_tree(data)
                for g in gs:
                    self.db.upsert_group(g)
                    imported_groups += 1
                for c in cs:
                    self.db.upsert_criterion(c, respect_manual_override=True)
                    imported_criteria += 1
            elif any(k in url_low for k in ("activity", "hoat-dong", "hoatdong")):
                raw_activity_list.extend(_extract_list(data))
            elif any(k in url_low for k in ("criteria", "tieu-chi", "ren-luyen")):
                raw_criteria_list.extend(_extract_list(data))

        for raw_c in raw_criteria_list:
            if not isinstance(raw_c, dict):
                continue
            norm = normalize_criterion(raw_c)
            if norm:
                self.db.upsert_criterion(norm, respect_manual_override=True)
                imported_criteria += 1

        for raw_a in raw_activity_list:
            if not isinstance(raw_a, dict):
                continue
            norm = normalize_activity(raw_a, source=str(payload.get("source") or "import"))
            if norm:
                self.db.upsert_activity(norm)
                imported_activities += 1

        return {
            "imported_groups": imported_groups,
            "imported_criteria": imported_criteria,
            "imported_activities": imported_activities,
        }
