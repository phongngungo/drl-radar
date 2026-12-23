"""Anti-delay parallel multi-channel notifier.

Designed for imported / Chinese-ROM Android phones (HyperOS/MIUI, ColorOS, OriginOS)
where Google FCM push gets frozen in Doze mode:
  - Channel 1: ntfy.sh direct WebSocket (Priority 5 urgent for /dat-ve, 4 high for /hoat-dong)
  - Channel 2: PushPlus and/or WxPusher (WeChat native Chinese push)
  - Channel 3: Telegram Bot API (for Telegram Direct APK with Keep-Alive)

Dispatches concurrently across all enabled channels; if one fails, others still deliver.
Also implements quiet hours checking & high-signal Vietnamese message formatters.
"""
from __future__ import annotations

import asyncio
import html
import logging
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from ..config import get_settings
from ..database import Database
from ..engine.time_utils import format_vn_range

logger = logging.getLogger(__name__)

TIER_LABELS = {
    "3d": "3 ngày",
    "24h": "24 giờ",
    "2h": "2 giờ",
    "30m": "30 phút",
}


def format_reminder_alert(activity: dict[str, Any], tier: str) -> tuple[str, str]:
    label = TIER_LABELS.get(tier, tier)
    title = f"[NHẮC LỊCH · Còn {label}] Hoạt động sắp diễn ra"
    time_line = format_vn_range(activity.get("start_at_iso", ""), activity.get("end_at_iso", ""))
    location = activity.get("location") or "Xem trên CTSV"
    pts = float(activity.get("points_hint") or 0.0)
    crit_ids = activity.get("criteria_ids") or []
    if pts > 0:
        crit_note = f" (+{pts:g}đ ĐRL)" if not crit_ids else f"+{pts:g}đ ({', '.join(crit_ids[:2])})"
        pts_line = crit_note.strip()
    elif crit_ids:
        pts_line = f"Tiêu chí: {', '.join(crit_ids[:3])}"
    else:
        pts_line = "Xem chi tiết trên CTSV"
    body = (
        f"• Tên: {activity.get('title', 'Hoạt động đã đăng ký')}\n"
        f"• Thời gian: {time_line}\n"
        f"• Địa điểm: {location}\n"
        f"• Điểm ĐRL: {pts_line}"
    )
    return title, body


def is_in_quiet_hours(
    now_local: datetime | None,
    start_hhmm: str,
    end_hhmm: str,
    enabled: bool = True,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> bool:
    if not enabled:
        return False
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Ho_Chi_Minh")
    now = now_local.astimezone(tz) if now_local else datetime.now(tz)
    try:
        sh, sm = (int(x) for x in start_hhmm.split(":"))
        eh, em = (int(x) for x in end_hhmm.split(":"))
    except ValueError:
        return False

    cur = now.hour * 60 + now.minute
    start = sh * 60 + sm
    end = eh * 60 + em
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    # Wraps across midnight (e.g., 23:00 -> 06:30)
    return cur >= start or cur < end


def format_hoatdong_alert(evaluated: dict[str, Any], current_score: float, max_points: float = 100.0) -> tuple[str, str]:
    gain = evaluated.get("effective_gain", 0)
    gain_str = f"{gain:g}"
    title = f"[+{gain_str}đ ĐRL] Hoạt động mới khớp tiêu chí thiếu"

    missing = evaluated.get("missing_criteria", [])
    grouped_parts: list[str] = []
    by_group: dict[str, list[dict[str, Any]]] = {}
    for mc in missing:
        by_group.setdefault(mc["group_id"], []).append(mc)
    for gid, items in sorted(by_group.items()):
        gnum = gid.replace("TC", "")
        names = ", ".join(f"{it['name']} (+{it['points']:g}đ)" for it in items)
        grouped_parts.append(f"Nhóm {gnum} — {names}")

    unlock_line = "; ".join(grouped_parts) if grouped_parts else "Tiêu chí còn thiếu"
    deadline = evaluated.get("deadline") or "Xem trên CTSV"
    if "T" in deadline:
        try:
            dt = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
            deadline = dt.strftime("%H:%M %d/%m/%Y")
        except ValueError:
            pass
    projected = evaluated.get("projected_total", min(max_points, current_score + gain))
    body = (
        f"• Tên: {evaluated.get('title', 'Hoạt động mới')}\n"
        f"• Mở khóa: {unlock_line}\n"
        f"• Hạn ĐK: {deadline}\n"
        f"• Dự kiến ĐRL: {current_score:g} → {projected:g}/{max_points:g}"
    )
    return title, body


def format_datve_alert(event: dict[str, Any], reason: str = "new") -> tuple[str, str]:
    if reason == "opened":
        title = "[SĂN VÉ] Sự kiện vừa MỞ ĐĂNG KÝ trên /dat-ve"
    elif reason == "low_slots":
        title = "[SẮP HẾT VÉ] Sự kiện /dat-ve còn ít chỗ"
    else:
        title = "[SĂN VÉ] Sự kiện mới mở đăng ký trên /dat-ve"

    rem = event.get("remaining_slots")
    tot = event.get("total_slots")
    if rem is not None and tot is not None:
        slot_str = f"{rem}/{tot} (Hết suất đóng ngay)"
    elif rem is not None:
        slot_str = f"Còn {rem} chỗ"
    else:
        slot_str = event.get("status") or "Đang cập nhật"

    time_loc = " · ".join(p for p in [event.get("time_text", ""), event.get("location", "")] if p) or "Xem trên CTSV"
    body = (
        f"• Sự kiện: {event.get('title', 'Sự kiện mới')}\n"
        f"• Thời gian & Địa điểm: {time_loc}\n"
        f"• Số chỗ: {slot_str}"
    )
    return title, body


class MultiChannelNotifier:
    def __init__(self, db: Database, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.db = db
        self.settings = get_settings()
        self._transport = transport

    def get_enabled_channels(self, cfg: dict[str, Any] | None = None) -> list[str]:
        c = cfg or self.db.get_runtime_config()
        channels: list[str] = []
        if c.get("ntfy_enabled") and c.get("ntfy_topic"):
            channels.append("ntfy")
        if c.get("pushplus_enabled") and c.get("pushplus_token"):
            channels.append("pushplus")
        if c.get("wxpusher_enabled") and c.get("wxpusher_app_token") and c.get("wxpusher_uid"):
            channels.append("wxpusher")
        if c.get("telegram_enabled") and c.get("telegram_bot_token") and c.get("telegram_chat_id"):
            channels.append("telegram")
        return channels

    async def send_multi(
        self,
        *,
        event_type: str,
        title: str,
        body: str,
        url: str = "",
        priority: int = 4,
        tags: str = "bell",
        ref_id: str = "",
        action_label: str = "Mở trên CTSV ngay",
    ) -> dict[str, Any]:
        cfg = self.db.get_runtime_config()
        enabled = self.get_enabled_channels(cfg)

        if not enabled:
            self.db.log_notification(
                event_type=event_type,
                ref_id=ref_id,
                title=title,
                body=body,
                url=url,
                status="no_channel_configured",
                channels=[],
            )
            return {"status": "no_channel_configured", "channels": [], "delivered_count": 0}

        tasks = []
        for ch in enabled:
            if ch == "ntfy":
                tasks.append(self._send_ntfy(cfg, title, body, url, priority, tags, action_label))
            elif ch == "pushplus":
                tasks.append(self._send_pushplus(cfg, title, body, url))
            elif ch == "wxpusher":
                tasks.append(self._send_wxpusher(cfg, title, body, url))
            elif ch == "telegram":
                tasks.append(self._send_telegram(cfg, title, body, url, action_label))

        results = await asyncio.gather(*tasks, return_exceptions=True)
        channel_reports: list[dict[str, Any]] = []
        delivered = 0
        for ch, res in zip(enabled, results):
            if isinstance(res, Exception):
                channel_reports.append({"channel": ch, "ok": False, "error": str(res), "latency_ms": None})
            else:
                channel_reports.append(res)
                if res.get("ok"):
                    delivered += 1

        if delivered == len(enabled):
            overall = "sent"
        elif delivered > 0:
            overall = "partial"
        else:
            overall = "failed"

        self.db.log_notification(
            event_type=event_type,
            ref_id=ref_id,
            title=title,
            body=body,
            url=url,
            status=overall,
            channels=channel_reports,
        )
        return {"status": overall, "channels": channel_reports, "delivered_count": delivered}

    def _make_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=15.0, transport=self._transport)

    async def _send_ntfy(
        self,
        cfg: dict[str, Any],
        title: str,
        body: str,
        url: str,
        priority: int,
        tags: str,
        action_label: str,
    ) -> dict[str, Any]:
        server = (cfg.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
        topic = (cfg.get("ntfy_topic") or "").strip("/")
        # Use ntfy JSON publish API so Vietnamese UTF-8 titles/actions never fail HTTP header latin-1 encoding
        json_payload: dict[str, Any] = {
            "topic": topic,
            "title": title,
            "message": body,
            "priority": int(priority),
            "tags": [t.strip() for t in tags.split(",") if t.strip()],
        }
        if url:
            json_payload["click"] = url
            json_payload["actions"] = [
                {
                    "action": "view",
                    "label": action_label,
                    "url": url,
                    "clear": True,
                }
            ]

        t0 = time.perf_counter()
        async with self._make_client() as client:
            resp = await client.post(server, json=json_payload)
        latency = int((time.perf_counter() - t0) * 1000)
        ok = 200 <= resp.status_code < 300
        return {
            "channel": "ntfy",
            "ok": ok,
            "status_code": resp.status_code,
            "latency_ms": latency,
            "error": None if ok else resp.text[:200],
        }

    async def _send_pushplus(
        self, cfg: dict[str, Any], title: str, body: str, url: str
    ) -> dict[str, Any]:
        token = cfg.get("pushplus_token", "")
        html_body = f"<pre style='font-family:sans-serif;white-space:pre-wrap;line-height:1.5'>{html.escape(body)}</pre>"
        if url:
            html_body += f"<p><a href='{html.escape(url)}'>Mở liên kết CTSV</a></p>"
        payload = {
            "token": token,
            "title": title,
            "content": html_body,
            "template": "html",
        }
        t0 = time.perf_counter()
        async with self._make_client() as client:
            resp = await client.post("http://www.pushplus.plus/send", json=payload)
        latency = int((time.perf_counter() - t0) * 1000)
        ok = False
        err = None
        if 200 <= resp.status_code < 300:
            try:
                data = resp.json()
                ok = data.get("code") == 200
                if not ok:
                    err = str(data.get("msg") or data)[:200]
            except Exception:
                ok = True
        else:
            err = resp.text[:200]
        return {"channel": "pushplus", "ok": ok, "status_code": resp.status_code, "latency_ms": latency, "error": err}

    async def _send_wxpusher(
        self, cfg: dict[str, Any], title: str, body: str, url: str
    ) -> dict[str, Any]:
        payload = {
            "appToken": cfg.get("wxpusher_app_token", ""),
            "summary": title[:100],
            "content": f"<pre>{html.escape(body)}</pre>" + (f"<p><a href='{html.escape(url)}'>Mở CTSV</a></p>" if url else ""),
            "contentType": 2,
            "uids": [cfg.get("wxpusher_uid", "")],
            "url": url or None,
        }
        t0 = time.perf_counter()
        async with self._make_client() as client:
            resp = await client.post("https://wxpusher.zjiecode.com/api/send/message", json=payload)
        latency = int((time.perf_counter() - t0) * 1000)
        ok = False
        err = None
        if 200 <= resp.status_code < 300:
            try:
                data = resp.json()
                ok = data.get("code") == 1000
                if not ok:
                    err = str(data.get("msg") or data)[:200]
            except Exception:
                ok = True
        else:
            err = resp.text[:200]
        return {"channel": "wxpusher", "ok": ok, "status_code": resp.status_code, "latency_ms": latency, "error": err}

    async def _send_telegram(
        self,
        cfg: dict[str, Any],
        title: str,
        body: str,
        url: str,
        action_label: str,
    ) -> dict[str, Any]:
        token = cfg.get("telegram_bot_token", "")
        chat_id = cfg.get("telegram_chat_id", "")
        endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
        text = f"<b>{html.escape(title)}</b>\n{html.escape(body)}"

        buttons: list[list[dict[str, str]]] = []
        row: list[dict[str, str]] = []
        if url:
            row.append({"text": action_label, "url": url})
        app_url = self.settings.app_base_url
        if app_url and app_url.startswith("http"):
            row.append({"text": "Mở HUST ĐRL Radar", "url": app_url})
        if row:
            buttons.append(row)

        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}

        t0 = time.perf_counter()
        async with self._make_client() as client:
            resp = await client.post(endpoint, json=payload)
        latency = int((time.perf_counter() - t0) * 1000)
        ok = 200 <= resp.status_code < 300
        return {
            "channel": "telegram",
            "ok": ok,
            "status_code": resp.status_code,
            "latency_ms": latency,
            "error": None if ok else resp.text[:200],
        }

    async def flush_morning_digest(self) -> dict[str, Any]:
        pending = self.db.list_pending_queue()
        if not pending:
            return {"flushed": 0, "status": "empty"}

        lines = [f"Tổng hợp {len(pending)} hoạt động mới khớp tiêu chí thiếu trong đêm:"]
        for item in pending[:15]:
            gain = item.get("effective_gain", 0)
            lines.append(f"\n• [+{gain:g}đ] {item['title']}\n{item['body']}")
        if len(pending) > 15:
            lines.append(f"\n... và {len(pending) - 15} hoạt động khác trong HUST ĐRL Radar.")

        title = f"[Bản tin sáng] {len(pending)} hoạt động mới cần cày ĐRL"
        body = "\n".join(lines)
        res = await self.send_multi(
            event_type="digest",
            ref_id=f"digest-{len(pending)}",
            title=title,
            body=body,
            url=self.settings.app_base_url,
            priority=4,
            tags="sunrise,memo",
            action_label="Mở HUST ĐRL Radar",
        )
        self.db.mark_queue_flushed([int(p["id"]) for p in pending])
        return {"flushed": len(pending), "status": res["status"], "delivery": res}
