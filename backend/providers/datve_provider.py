"""Live /dat-ve ticket event provider wired to the REAL verified bknexus endpoint.

Verified live against https://ctsv.hust.edu.vn/dat-ve with Office 365 profile (2026-12-23):
  - Endpoint: POST https://ctsv.hust.edu.vn/bknexus/Event/GetEvents
  - Response: {"RespCode": 0, "Events": [...], "OnlineLock": ...}
  - Real event item keys: Id, Title, Content, Location, StartTime, EndTime,
    OpenTime, CloseTime, Capacity, Registered, IsOpen, AllowCancel, Status,
    GroupName, SoldOut, Remaining, State ("ENDED"|"OPEN"|...), StateText, MyTicket.
  - Primary live sync uses the saved Playwright persistent profile (./data/browser_profile)
    so Office 365 SSO session stays valid without storing any plaintext password.
  - Direct httpx is also supported whenever a bknexus token is provided.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import Any

import httpx

from ..config import CONFIG_DIR, get_settings
from ..demo_seed import DEMO_TICKET_EVENTS
from ..database import Database

logger = logging.getLogger(__name__)

REAL_GET_EVENTS_URL = "https://ctsv.hust.edu.vn/bknexus/Event/GetEvents"
DATVE_PAGE_URL = "https://ctsv.hust.edu.vn/dat-ve"


def _map_state_to_vietnamese(state: str, state_text: str = "", sold_out: bool = False) -> tuple[str, str]:
    st_upper = (state or "").upper()
    if st_upper == "OPEN":
        if sold_out:
            return state_text or "Hết chỗ", "upcoming"
        return state_text or "Đang mở đăng ký", "upcoming"
    if st_upper in ("ENDED", "PAST", "FINISHED", "DONE"):
        return state_text or "Đã diễn ra", "past"
    if st_upper in ("CLOSED", "FULL", "SOLDOUT", "SOLD_OUT"):
        return state_text or "Đã đóng đăng ký", "upcoming"
    if st_upper in ("UPCOMING", "SOON", "SCHEDULED", "DRAFT", "PENDING"):
        return state_text or "Sắp mở đăng ký", "upcoming"
    low = (state_text or "").lower()
    if "đã diễn ra" in low or "kết thúc" in low:
        return state_text, "past"
    return state_text or state or "Sắp mở đăng ký", "upcoming"


def normalize_bknexus_event(raw: dict[str, Any]) -> dict[str, Any] | None:
    eid = raw.get("Id") or raw.get("EventId") or raw.get("event_id") or raw.get("id")
    title = raw.get("Title") or raw.get("title") or raw.get("Name")
    if not eid or not title:
        return None

    sold_out = bool(raw.get("SoldOut", False))
    status_text, category = _map_state_to_vietnamese(
        str(raw.get("State") or ""),
        str(raw.get("StateText") or ""),
        sold_out=sold_out,
    )

    start_time = str(raw.get("StartTime") or "").strip()
    end_time = str(raw.get("EndTime") or "").strip()
    time_text = start_time
    if start_time and end_time and end_time != start_time:
        # Compact same-day display: YYYY-MM-DD HH:MM – HH:MM
        if start_time[:10] == end_time[:10]:
            time_text = f"{start_time[:16]} – {end_time[11:16]}"
        else:
            time_text = f"{start_time[:16]} – {end_time[:16]}"

    def _to_int(v: Any) -> int | None:
        try:
            return int(v) if v is not None and v != "" else None
        except (TypeError, ValueError):
            return None

    capacity = _to_int(raw.get("Capacity"))
    registered = _to_int(raw.get("Registered"))
    remaining = _to_int(raw.get("Remaining"))
    if remaining is None and capacity is not None and registered is not None:
        remaining = max(0, capacity - registered)

    return {
        "event_id": f"bknexus-{eid}",
        "title": str(title).strip(),
        "time_text": time_text,
        "location": str(raw.get("Location") or "").strip(),
        "status": status_text,
        "remaining_slots": remaining,
        "total_slots": capacity,
        "url": DATVE_PAGE_URL,
        "image_url": str(raw.get("ImageUrl") or raw.get("BannerUrl") or ""),
        "category": category,
        "is_demo": False,
        "raw": {
            "Id": eid,
            "State": raw.get("State"),
            "GroupName": raw.get("GroupName"),
            "MyTicket": bool(raw.get("MyTicket")),
            "Registered": registered,
            "SoldOut": sold_out,
        },
    }


def _extract_event_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("Events", "Data", "data", "EventLst", "List", "items"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def detect_playwright_launch_opts(playwright_sync_or_async: Any) -> dict[str, Any]:
    return {}


class DatVeProvider:
    def __init__(self, db: Database, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.db = db
        self.settings = get_settings()
        self._transport = transport
        self.discovered_path: Path = CONFIG_DIR / "discovered_datve.json"

    def _get_endpoint_url(self) -> str:
        if self.discovered_path.exists():
            try:
                cfg = json.loads(self.discovered_path.read_text(encoding="utf-8"))
                url = cfg.get("endpoints", {}).get("get_events", {}).get("url")
                if url:
                    return str(url)
            except Exception:
                pass
        return REAL_GET_EVENTS_URL

    def _get_saved_bknexus_auth(self) -> tuple[str, str]:
        import os
        token = str(self.db.get_setting("bknexus_token", "") or os.environ.get("BKNEXUS_TOKEN", "") or "")
        user = str(self.db.get_setting("bknexus_username", "") or os.environ.get("BKNEXUS_USERNAME", "") or "")
        return token, user

    def _has_browser_profile(self) -> bool:
        profile_dir = Path(self.settings.browser_profile_dir)
        return profile_dir.exists() and any(profile_dir.iterdir())

    async def fetch_events(self) -> tuple[list[dict[str, Any]], str]:
        cfg = self.db.get_runtime_config()
        if cfg.get("demo_mode"):
            return list(DEMO_TICKET_EVENTS), "demo_seed"

        # 1. Primary lightweight path (works 24/7 on GitHub Actions with ZERO browser/cookies!):
        #    Direct httpx POST to bknexus/Event/GetEvents using saved opaque Token + UserName.
        endpoint = self._get_endpoint_url()
        token, username = self._get_saved_bknexus_auth()
        if token or self._transport is not None:
            payload: dict[str, Any] = {}
            if token:
                payload["Token"] = token
            if username:
                payload["UserName"] = username

            headers = {
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Origin": "https://ctsv.hust.edu.vn",
                "Referer": DATVE_PAGE_URL,
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
            }
            try:
                async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
                    resp = await client.post(endpoint, json=payload, headers=headers)
                if resp.status_code == 200 and "application/json" in resp.headers.get("content-type", ""):
                    data = resp.json()
                    resp_code = data.get("RespCode", 0)
                    if resp_code == 0 or resp_code is None:
                        self.db.set_setting("datve_token_alert_sent", False)
                        raw_events = _extract_event_list(data)
                        parsed = [e for raw in raw_events if (e := normalize_bknexus_event(raw))]
                        return parsed, "bknexus_api"
                    if resp_code in (104, 401):
                        if self._transport is not None or not self._has_browser_profile():
                            return [], "token_expired"
            except Exception as exc:
                logger.warning("Primary /dat-ve API call failed: %s", exc)
                if self._transport is not None or not self._has_browser_profile():
                    return [], f"error:{exc}"

        # 2. Fallback: saved Office 365 browser profile (also refreshes saved bknexus_token!)
        if self._has_browser_profile() and self._transport is None:
            pw_events, mode = await self._fetch_via_playwright_profile()
            if mode == "bknexus_profile_api":
                self.db.set_setting("datve_token_alert_sent", False)
                return pw_events, mode
            if pw_events:
                return pw_events, mode

        return [], "token_expired" if token else "requires_office365_token"

    async def _fetch_via_playwright_profile(self) -> tuple[list[dict[str, Any]], str]:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return [], "playwright_unavailable"

        profile_dir = Path(self.settings.browser_profile_dir)
        captured_json: dict[str, Any] = {}
        results: list[dict[str, Any]] = []

        try:
            async with async_playwright() as p:
                launch_opts: dict[str, Any] = {}
                try:
                    test_b = await p.chromium.launch(headless=True)
                    await test_b.close()
                except Exception:
                    for ch in ("msedge", "chrome"):
                        try:
                            test_b = await p.chromium.launch(headless=True, channel=ch)
                            await test_b.close()
                            launch_opts["channel"] = ch
                            break
                        except Exception:
                            continue

                ctx = await p.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir),
                    headless=True,
                    locale="vi-VN",
                    **launch_opts,
                )
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()

                def on_request(req) -> None:
                    if "Event/GetEvents" in req.url and req.post_data:
                        try:
                            req_json = json.loads(req.post_data)
                            if req_json.get("Token"):
                                self.db.set_setting("bknexus_token", str(req_json["Token"]))
                            if req_json.get("UserName"):
                                self.db.set_setting("bknexus_username", str(req_json["UserName"]))
                        except Exception:
                            pass

                async def on_response(resp) -> None:
                    if "Event/GetEvents" in resp.url:
                        try:
                            data = await resp.json()
                            captured_json["body"] = data
                        except Exception:
                            pass

                page.on("request", on_request)
                page.on("response", lambda resp: asyncio.create_task(on_response(resp)))
                await page.goto(DATVE_PAGE_URL, wait_until="domcontentloaded", timeout=30000)
                for _ in range(20):
                    if "body" in captured_json:
                        break
                    await page.wait_for_timeout(1000)

                body = captured_json.get("body")
                if isinstance(body, dict) and body.get("RespCode") == 0:
                    for raw in _extract_event_list(body):
                        norm = normalize_bknexus_event(raw)
                        if norm:
                            results.append(norm)
                    await ctx.close()
                    return results, "bknexus_profile_api"

                # DOM fallback if JSON listener missed
                for tab_label, category in (("Sự kiện sắp tới", "upcoming"), ("Đã diễn ra", "past")):
                    await page.evaluate(
                        """(label) => {
                            const btn = Array.from(document.querySelectorAll('button.ev-tab'))
                                .find(b => (b.innerText || '').includes(label));
                            if (btn) btn.click();
                        }""",
                        tab_label,
                    )
                    await page.wait_for_timeout(1200)
                    rows = await page.evaluate(
                        """() => Array.from(document.querySelectorAll('.ev-row')).map((row, idx) => {
                            const title = (row.querySelector('.ev-row__title')?.innerText || '').trim();
                            const chip = (row.querySelector('.ev-chip')?.innerText || '').trim();
                            const text = (row.innerText || '').replace(/\\s+/g, ' ').trim();
                            return { idx, title, chip, text };
                        }).filter(r => r.title)"""
                    )
                    for r in rows:
                        m = re.search(r"(\d+)\s*/\s*(\d+)", r["text"])
                        rem, tot = (int(m.group(1)), int(m.group(2))) if m else (None, None)
                        eid = re.sub(r"\W+", "-", r["title"].lower()).strip("-")[:60]
                        results.append(
                            {
                                "event_id": f"ev-{category}-{eid}",
                                "title": r["title"],
                                "time_text": "",
                                "location": "",
                                "status": r["chip"] or ("Đã diễn ra" if category == "past" else "Đang mở đăng ký"),
                                "remaining_slots": rem,
                                "total_slots": tot,
                                "url": DATVE_PAGE_URL,
                                "image_url": "",
                                "category": category,
                                "is_demo": False,
                                "raw": r,
                            }
                        )
                await ctx.close()
                return results, "playwright_dom" if results else "requires_office365_token"
        except Exception as exc:
            logger.warning("Playwright /dat-ve sync error: %s", exc)
            return [], "playwright_error"
