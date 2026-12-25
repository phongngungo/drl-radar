"""One-click /dat-ve token refresher.

Opens Edge/Chromium with the persistent Office 365 profile directly on /dat-ve,
automatically intercepts the fresh bknexus Token + UserName from Event/GetEvents
(NO manual Enter prompt!), saves them into SQLite, verifies with pure httpx,
and — when STATE_ENCRYPTION_KEY is set — re-encrypts state.enc and pushes it
to the GitHub `radar-state` branch.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

from backend.config import PROJECT_ROOT, get_settings
from backend.database import Database
from backend.providers.datve_provider import DATVE_PAGE_URL, REAL_GET_EVENTS_URL, normalize_bknexus_event
from backend.watcher.datve_watcher import process_ticket_events_scan
from backend.watcher.notifier import MultiChannelNotifier


def _find_openssl() -> str | None:
    found = shutil.which("openssl")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\Git\usr\bin\openssl.exe",
        r"C:\Program Files (x86)\Git\usr\bin\openssl.exe",
    ):
        if Path(candidate).exists():
            return candidate
    return None


def _push_encrypted_state(db_path: Path, enc_key: str) -> None:
    openssl = _find_openssl()
    if not openssl:
        print("[WARN] Khong tim thay openssl.exe — bo qua buoc day state.enc len GitHub.")
        return

    with tempfile.TemporaryDirectory(prefix="drl-refresh-") as tmp:
        tmp_path = Path(tmp)
        snap = tmp_path / "hust_drl_radar.db"
        tar_path = tmp_path / "state.tar.gz"
        enc_path = tmp_path / "state.enc"

        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(snap))
        src.backup(dst)
        dst.close()
        src.close()

        with tarfile.open(tar_path, "w:gz") as tf:
            tf.add(snap, arcname="hust_drl_radar.db")

        env = dict(os.environ)
        env["STATE_ENCRYPTION_KEY"] = enc_key
        subprocess.check_call(
            [openssl, "enc", "-aes-256-cbc", "-pbkdf2", "-pass", "env:STATE_ENCRYPTION_KEY", "-in", str(tar_path), "-out", str(enc_path)],
            env=env,
        )

        wt = tmp_path / "radar-state-wt"
        subprocess.check_call(["git", "fetch", "origin", "radar-state"], cwd=str(PROJECT_ROOT))
        subprocess.check_call(["git", "worktree", "add", "-B", "radar-state", str(wt), "origin/radar-state"], cwd=str(PROJECT_ROOT))
        try:
            for item in wt.iterdir():
                if item.name == ".git":
                    continue
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
            shutil.copy2(enc_path, wt / "state.enc")
            subprocess.check_call(["git", "add", "state.enc"], cwd=str(wt))
            diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(wt))
            if diff.returncode != 0:
                subprocess.check_call(["git", "commit", "-m", "chore(state): refresh /dat-ve token"], cwd=str(wt))
                subprocess.check_call(["git", "push", "origin", "radar-state"], cwd=str(wt))
                print("[OK] Da ma hoa va day state.enc moi len nhanh radar-state (GitHub Actions se quet ngay!).")
            else:
                print("[INFO] state.enc khong thay doi.")
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(PROJECT_ROOT), check=False)


async def run_refresh(timeout_sec: int = 180) -> int:
    settings = get_settings()
    profile_dir = Path(settings.browser_profile_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)
    db = Database(settings.database_path)

    captured: dict[str, str] = {}
    events_body: dict = {}

    async with async_playwright() as p:
        launch_opts: dict = {}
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
            user_data_dir=str(profile_dir),
            headless=False,
            locale="vi-VN",
            viewport={"width": 1280, "height": 820},
            **launch_opts,
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        def on_request(req) -> None:
            if "Event/GetEvents" in req.url and req.post_data:
                try:
                    pd = json.loads(req.post_data)
                    if pd.get("Token"):
                        captured["token"] = str(pd["Token"])
                    if pd.get("UserName"):
                        captured["username"] = str(pd["UserName"])
                except Exception:
                    pass

        async def on_response(resp) -> None:
            if "Event/GetEvents" in resp.url:
                try:
                    body = await resp.json()
                    if isinstance(body, dict) and body.get("RespCode") == 0:
                        events_body["data"] = body
                except Exception:
                    pass

        page.on("request", on_request)
        page.on("response", lambda resp: asyncio.create_task(on_response(resp)))

        print("[INFO] Mo https://ctsv.hust.edu.vn/dat-ve — neu can, hay dang nhap Office 365...")
        await page.goto(DATVE_PAGE_URL, wait_until="domcontentloaded", timeout=45000)

        for _ in range(timeout_sec):
            if captured.get("token") and events_body.get("data"):
                break
            await page.wait_for_timeout(1000)
        await ctx.close()

    token = captured.get("token", "")
    username = captured.get("username", "")
    if not token:
        print("[LOI] Khong bat duoc token moi trong thoi gian cho.")
        return 1

    # Verify with pure httpx
    r = httpx.post(
        REAL_GET_EVENTS_URL,
        json={"Token": token, "UserName": username},
        headers={"Content-Type": "application/json", "Origin": "https://ctsv.hust.edu.vn", "Referer": DATVE_PAGE_URL},
        timeout=15,
    )
    data = r.json()
    if data.get("RespCode") != 0:
        print(f"[LOI] Token kiem tra that bai: RespCode={data.get('RespCode')}")
        return 1

    db.set_setting("bknexus_token", token)
    db.set_setting("bknexus_username", username)
    db.set_setting("datve_token_alert_sent", False)
    raw_events = data.get("Events") or []
    parsed = [e for raw in raw_events if (e := normalize_bknexus_event(raw))]
    await process_ticket_events_scan(db, MultiChannelNotifier(db), parsed, allow_initial_seed_silent=True)
    db.update_sync_status("dat_ve", success=True, items_count=len(parsed), error=None, mode_used="bknexus_api")
    print(f"[OK] Da lam moi token /dat-ve & dong bo {len(parsed)} su kien.")

    enc_key = os.environ.get("STATE_ENCRYPTION_KEY", "")
    if enc_key:
        _push_encrypted_state(Path(settings.database_path), enc_key)
    else:
        print("[INFO] Muon day len GitHub tu dong, dat bien moi truong STATE_ENCRYPTION_KEY roi chay lai refresh_token.bat.")
    return 0


def main() -> int:
    return asyncio.run(run_refresh())


if __name__ == "__main__":
    sys.exit(main())
