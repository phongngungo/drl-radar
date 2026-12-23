"""Zero-touch iCTSV authentication manager.

Supports:
- Mode A (Primary): Headless auto-login/refresh via ICTSV_USERNAME / ICTSV_PASSWORD
  stored strictly in local .env (never returned by any API). Automatically retries
  once on HTTP 401/403; after 2 consecutive failures pauses personal polling and
  emits exactly one alert.
- Mode B (Fallback): Reuses persistent Playwright profile at ./data/browser_profile.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import httpx

from ..config import CONFIG_DIR, get_settings
from ..database import Database

logger = logging.getLogger(__name__)


class ICTSVAuthManager:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.settings = get_settings()
        self._client: httpx.AsyncClient | None = None
        self._auth_headers: dict[str, str] = {}
        self._cookies: dict[str, str] = {}
        self._discovered_path: Path = CONFIG_DIR / "discovered_ictsv.json"

    @property
    def has_credentials(self) -> bool:
        return bool(self.settings.ictsv_username and self.settings.ictsv_password)

    @property
    def has_browser_profile(self) -> bool:
        profile_dir = Path(self.settings.browser_profile_dir)
        return profile_dir.exists() and any(profile_dir.iterdir())

    @property
    def discovered_config(self) -> dict[str, Any]:
        if self._discovered_path.exists():
            try:
                return json.loads(self._discovered_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def get_auth_mode_summary(self) -> dict[str, Any]:
        sync_states = self.db.get_sync_statuses()
        ictsv_state = sync_states.get("ictsv_auth", {})
        return {
            "mode_a_configured": self.has_credentials,
            "mode_b_profile_present": self.has_browser_profile,
            "mode_c_enabled": True,
            "discovered_ictsv_exists": self._discovered_path.exists(),
            "auth_fail_count": int(ictsv_state.get("auth_fail_count", 0)),
            "auth_alert_sent": bool(ictsv_state.get("auth_alert_sent", 0)),
            "paused": int(ictsv_state.get("auth_fail_count", 0)) >= 2,
            "last_error": ictsv_state.get("last_error"),
        }

    def is_paused(self) -> bool:
        state = self.db.get_sync_statuses().get("ictsv_auth", {})
        return int(state.get("auth_fail_count", 0)) >= 2

    def reset_pause(self) -> None:
        self.db.update_sync_status(
            "ictsv_auth",
            success=True,
            items_count=0,
            error=None,
            mode_used="manual_reset",
            reset_auth_fail=True,
        )

    def get_headers(self) -> dict[str, str]:
        return {
            "Accept": "application/json, text/plain, */*",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Referer": f"{self.settings.ictsv_base_url}/",
            **self._auth_headers,
        }

    def get_cookies(self) -> dict[str, str]:
        return dict(self._cookies)

    async def login_mode_a(self) -> bool:
        """Attempt auto-login using real discovered login endpoint if recorded."""
        if not self.has_credentials:
            return False

        cfg = self.discovered_config
        login_endpoint = self._find_login_endpoint(cfg)
        if not login_endpoint:
            logger.info("No discovered iCTSV login endpoint yet; run inspect_endpoints.py --with-login")
            return False

        url = login_endpoint["url"]
        payload_template = login_endpoint.get("payload_template") or {
            "UserName": self.settings.ictsv_username,
            "Password": self.settings.ictsv_password,
        }
        payload = {}
        for k, v in payload_template.items():
            kl = k.lower()
            if "user" in kl or "email" in kl or "mssv" in kl or "account" in kl:
                payload[k] = self.settings.ictsv_username
            elif "pass" in kl:
                payload[k] = self.settings.ictsv_password
            else:
                payload[k] = v

        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.post(url, json=payload, headers=self.get_headers())
            if resp.status_code != 200:
                logger.warning("iCTSV login failed with HTTP %s", resp.status_code)
                return False

            # Capture cookies
            self._cookies = dict(resp.cookies)
            # Capture token if returned in JSON
            try:
                data = resp.json()
                token = (
                    data.get("Token")
                    or data.get("token")
                    or data.get("TokenCode")
                    or (data.get("data", {}) if isinstance(data.get("data"), dict) else {}).get("token")
                )
                if token:
                    self._auth_headers["Authorization"] = f"Bearer {token}"
            except Exception:
                pass
            return bool(self._cookies or self._auth_headers)

    async def record_auth_failure(self, reason: str, notifier: Any = None) -> None:
        state = self.db.update_sync_status(
            "ictsv_auth",
            success=False,
            error=reason,
            mode_used="mode_a",
            auth_failed=True,
        )
        fail_count = int(state.get("auth_fail_count", 0))
        already_sent = bool(state.get("auth_alert_sent", 0))
        if fail_count >= 2 and not already_sent:
            self.db.update_sync_status(
                "ictsv_auth",
                success=False,
                error=reason,
                mode_used="paused",
                auth_alert_sent=True,
            )
            if notifier is not None:
                await notifier.send_multi(
                    event_type="auth",
                    ref_id="ictsv_relogin_required",
                    title="Phiên iCTSV cần đăng nhập lại",
                    body=(
                        "Phiên iCTSV cần đăng nhập lại — mở Cài đặt để kiểm tra.\n"
                        f"• Lý do: {reason}\n"
                        "• Tự động quét cá nhân đã tạm dừng để tránh gửi lỗi liên tục."
                    ),
                    url=f"{self.settings.app_base_url}/#settings",
                    priority=4,
                    tags="warning,lock",
                )

    def _find_login_endpoint(self, cfg: dict[str, Any]) -> dict[str, Any] | None:
        if "login_endpoint" in cfg and isinstance(cfg["login_endpoint"], dict):
            return cfg["login_endpoint"]
        for ep in cfg.get("discovered_endpoints", []):
            url = (ep.get("url") or "").lower()
            method = (ep.get("method") or "").upper()
            if method == "POST" and any(k in url for k in ("login", "signin", "auth/token", "userlogin")):
                return ep
        return None
