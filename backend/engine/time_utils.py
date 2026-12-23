"""Timezone-safe Vietnamese datetime parser (strictly Asia/Ho_Chi_Minh / UTC+7).

Supports:
  - "07:00 25/12/2026 - 15:00 25/12/2026"
  - "25/12/2026 07:00 - 15:00"
  - "25/12/2026 07:00"
  - "07:00 25/12/2026"
  - "2026-12-25 07:00:00"
  - ISO-8601 strings with or without offset (naive datetimes assumed Asia/Ho_Chi_Minh)
"""
from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def now_vn() -> datetime:
    return datetime.now(VN_TZ)


def parse_vn_datetime(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=VN_TZ) if value.tzinfo is None else value.astimezone(VN_TZ)

    raw = str(value).strip()
    if not raw:
        return None

    # Normalize Unicode dashes/spaces
    s = raw.replace("–", "-").replace("—", "-").strip()

    # Pattern 1: HH:MM DD/MM/YYYY
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s+(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        hh, mm, ss, dd, mo, yyyy = m.groups()
        return datetime(int(yyyy), int(mo), int(dd), int(hh), int(mm), int(ss or 0), tzinfo=VN_TZ)

    # Pattern 2: DD/MM/YYYY HH:MM[:SS]
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m:
        dd, mo, yyyy, hh, mm, ss = m.groups()
        return datetime(int(yyyy), int(mo), int(dd), int(hh), int(mm), int(ss or 0), tzinfo=VN_TZ)

    # Pattern 3: DD/MM/YYYY (date only -> 00:00)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        dd, mo, yyyy = m.groups()
        return datetime(int(yyyy), int(mo), int(dd), 0, 0, 0, tzinfo=VN_TZ)

    # Pattern 4: YYYY-MM-DD HH:MM[:SS] (CTSV API default)
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m:
        yyyy, mo, dd, hh, mm, ss = m.groups()
        return datetime(int(yyyy), int(mo), int(dd), int(hh), int(mm), int(ss or 0), tzinfo=VN_TZ)

    # Pattern 5: ISO-8601
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.replace(tzinfo=VN_TZ) if dt.tzinfo is None else dt.astimezone(VN_TZ)
    except ValueError:
        pass

    return None


def parse_vn_range(value: str | None) -> tuple[datetime | None, datetime | None]:
    """Parse combined Vietnamese time ranges like '07:00 25/12/2026 - 15:00 25/12/2026'."""
    if not value:
        return None, None
    s = str(value).replace("–", "-").replace("—", "-").strip()
    if " - " in s:
        left, right = s.split(" - ", 1)
        start_dt = parse_vn_datetime(left.strip())
        right_clean = right.strip()
        # Handle "25/12/2026 07:00 - 15:00"
        end_dt = parse_vn_datetime(right_clean)
        if end_dt is None and start_dt is not None:
            m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", right_clean)
            if m:
                hh, mm, ss = m.groups()
                end_dt = start_dt.replace(hour=int(hh), minute=int(mm), second=int(ss or 0))
        return start_dt, end_dt
    return parse_vn_datetime(s), None


def to_vn_iso(value: str | datetime | None) -> str:
    dt = parse_vn_datetime(value)
    return dt.isoformat() if dt else ""


def format_vn_range(start_iso: str, end_iso: str = "") -> str:
    s = parse_vn_datetime(start_iso)
    e = parse_vn_datetime(end_iso)
    if not s and not e:
        return "Chưa rõ thời gian"
    if s and not e:
        return s.strftime("%H:%M (%d/%m/%Y)")
    if s and e:
        if s.date() == e.date():
            return f"{s.strftime('%H:%M')} - {e.strftime('%H:%M')} ({s.strftime('%d/%m/%Y')})"
        return f"{s.strftime('%H:%M %d/%m/%Y')} - {e.strftime('%H:%M %d/%m/%Y')}"
    return e.strftime("%H:%M (%d/%m/%Y)") if e else ""
