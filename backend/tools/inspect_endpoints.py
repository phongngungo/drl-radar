"""Live Playwright endpoint sniffer for ctsv.hust.edu.vn.

Modes:
  - Public mode (default): inspects https://ctsv.hust.edu.vn/dat-ve and writes
    discovered XHR/Fetch JSON endpoints, headers, and DOM selectors to
    backend/config/discovered_datve.json.
  - Authenticated mode (--with-login): opens a headed Chromium browser with a
    persistent profile (./data/browser_profile), waits for the user to log in
    to iCTSV / Office 365, visits /hoat-dong and the personal ĐRL criteria page,
    and records real endpoints/field mappings into
    backend/config/discovered_ictsv.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import Response, async_playwright

ROOT_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR.parent / "data"
PROFILE_DIR = DATA_DIR / "browser_profile"

BASE_URL = "https://ctsv.hust.edu.vn"
DATVE_URL = f"{BASE_URL}/dat-ve"
HOATDONG_URL = f"{BASE_URL}/hoat-dong"
DRL_CANDIDATE_URLS = [
    f"{BASE_URL}/diem-ren-luyen",
    f"{BASE_URL}/ren-luyen",
    f"{BASE_URL}/tieu-chi-ren-luyen",
    f"{BASE_URL}/cham-diem-ren-luyen",
]

IGNORE_EXTENSIONS = (
    ".js", ".css", ".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp",
    ".woff", ".woff2", ".ttf", ".ico", ".map",
)
IGNORE_HOSTS = ("fonts.googleapis.com", "fonts.gstatic.com", "www.google-analytics.com")


def _truncate_sample(value: Any, max_list: int = 2, max_str: int = 160, depth: int = 0) -> Any:
    if depth > 4:
        return "..."
    if isinstance(value, str):
        return value if len(value) <= max_str else value[:max_str] + "..."
    if isinstance(value, list):
        return [_truncate_sample(item, max_list, max_str, depth + 1) for item in value[:max_list]]
    if isinstance(value, dict):
        return {
            str(k): _truncate_sample(v, max_list, max_str, depth + 1)
            for k, v in list(value.items())[:25]
        }
    return value


def _extract_keys(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        summary: dict[str, Any] = {"type": "object", "keys": list(payload.keys())[:40]}
        for k, v in payload.items():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                summary["list_field"] = k
                summary["item_count"] = len(v)
                summary["item_keys"] = list(v[0].keys())[:40]
                break
        return summary
    if isinstance(payload, list):
        return {
            "type": "array",
            "item_count": len(payload),
            "item_keys": list(payload[0].keys())[:40] if payload and isinstance(payload[0], dict) else [],
        }
    return {"type": type(payload).__name__}


def _should_record(url: str, resource_type: str, content_type: str) -> bool:
    parsed = urlparse(url)
    if parsed.hostname in IGNORE_HOSTS:
        return False
    path_lower = parsed.path.lower()
    if path_lower.endswith(IGNORE_EXTENSIONS):
        return False
    if resource_type in ("xhr", "fetch"):
        return True
    if "application/json" in (content_type or "").lower():
        return True
    return False


def _sanitize_headers(headers: dict[str, str]) -> dict[str, str]:
    sensitive = {"authorization", "cookie", "set-cookie", "x-csrf-token"}
    sanitized: dict[str, str] = {}
    for k, v in headers.items():
        kl = k.lower()
        if kl in sensitive:
            sanitized[k] = "<REDACTED>"
        elif kl in (
            "accept", "content-type", "origin", "referer", "user-agent",
            "x-requested-with", "api-key", "token",
        ):
            sanitized[k] = v
    return sanitized


async def _attach_recorder(page, records: list[dict[str, Any]]) -> None:
    seen_keys: set[str] = set()

    async def on_response(response: Response) -> None:
        try:
            req = response.request
            headers = await response.all_headers()
            content_type = headers.get("content-type", "")
            if not _should_record(response.url, req.resource_type, content_type):
                return

            dedup_key = f"{req.method} {response.url}"
            if dedup_key in seen_keys:
                return
            seen_keys.add(dedup_key)

            post_data = req.post_data
            if post_data and len(post_data) > 500:
                post_data = post_data[:500] + "..."

            entry: dict[str, Any] = {
                "method": req.method,
                "url": response.url,
                "status": response.status,
                "resource_type": req.resource_type,
                "content_type": content_type,
                "request_headers": _sanitize_headers(req.headers),
                "post_data": post_data,
                "schema": None,
                "sample": None,
            }

            if "json" in content_type.lower() or req.resource_type in ("xhr", "fetch"):
                try:
                    raw_text = await response.text()
                    if raw_text and raw_text.lstrip().startswith(("{", "[")):
                        data = json.loads(raw_text)
                        entry["schema"] = _extract_keys(data)
                        entry["sample"] = _truncate_sample(data)
                    elif raw_text:
                        entry["sample"] = raw_text[:300]
                except Exception as exc:
                    entry["read_error"] = str(exc)

            records.append(entry)
        except Exception:
            pass

    page.on("response", lambda resp: asyncio.create_task(on_response(resp)))


async def _inspect_dom_datve(page) -> dict[str, Any]:
    return await page.evaluate(
        """() => {
            const textIncludes = (el, kw) => (el.innerText || '').toLowerCase().includes(kw.toLowerCase());
            const headingMatches = [];
            for (const el of document.querySelectorAll('h1,h2,h3,h4,h5,div,span,p,button,a,[role="tab"]')) {
                const txt = (el.innerText || '').trim();
                if (!txt || txt.length > 80) continue;
                const lower = txt.toLowerCase();
                if (
                    lower.includes('sự kiện sắp tới') ||
                    lower.includes('đã diễn ra') ||
                    lower.includes('đặt vé') ||
                    lower.includes('sự kiện')
                ) {
                    const cls = typeof el.className === 'string' ? el.className.slice(0, 100) : '';
                    headingMatches.push({ tag: el.tagName.toLowerCase(), text: txt, class: cls });
                }
            }
            const links = Array.from(document.querySelectorAll('a[href]'))
                .map(a => ({ text: (a.innerText || '').trim().slice(0, 80), href: a.getAttribute('href') }))
                .filter(l => l.href && (l.href.includes('dat-ve') || l.href.includes('su-kien') || l.href.includes('hoat-dong') || l.href.includes('event')))
                .slice(0, 30);

            const bodyText = (document.body.innerText || '').replace(/\\s+/g, ' ').trim();
            const frameworkHints = {
                has_next: !!document.getElementById('__NEXT_DATA__'),
                has_nuxt: !!window.__NUXT__,
                has_app_root: !!document.getElementById('app') || !!document.getElementById('root'),
                title: document.title,
                meta_count: document.querySelectorAll('meta').length,
            };
            const nextData = document.getElementById('__NEXT_DATA__')
                ? document.getElementById('__NEXT_DATA__').textContent.slice(0, 1000)
                : null;
            const scriptSrcs = Array.from(document.querySelectorAll('script[src]'))
                .map(s => s.getAttribute('src'))
                .slice(0, 20);

            const cardCandidates = Array.from(document.querySelectorAll('[class*="card"], [class*="event"], [class*="item"], article, li'))
                .filter(el => {
                    const t = (el.innerText || '').trim();
                    return t.length > 30 && t.length < 600;
                })
                .slice(0, 10)
                .map(el => ({
                    tag: el.tagName.toLowerCase(),
                    class: typeof el.className === 'string' ? el.className.slice(0, 120) : '',
                    text: (el.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 250),
                }));

            return {
                url: location.href,
                framework_hints: frameworkHints,
                next_data_preview: nextData,
                heading_matches: headingMatches.slice(0, 30),
                event_links: links,
                card_candidates: cardCandidates,
                script_srcs: scriptSrcs,
                body_preview: bodyText.slice(0, 1200),
                body_length: bodyText.length,
            };
        }"""
    )


async def _detect_channel_or_executable(playwright) -> dict[str, Any]:
    """Use Playwright's bundled Chromium if installed, otherwise fall back to Edge/Chrome."""
    try:
        browser = await playwright.chromium.launch(headless=True)
        await browser.close()
        return {}
    except Exception:
        for ch in ("msedge", "chrome"):
            try:
                browser = await playwright.chromium.launch(headless=True, channel=ch)
                await browser.close()
                return {"channel": ch}
            except Exception:
                continue
    raise RuntimeError("No Chromium/Edge/Chrome browser available for Playwright.")


async def inspect_public(output_path: Path, wait_ms: int = 6000) -> dict[str, Any]:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    tab_records: dict[str, Any] = {}

    async with async_playwright() as p:
        launch_opts = await _detect_channel_or_executable(p)
        browser = await p.chromium.launch(headless=True, **launch_opts)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="vi-VN",
        )
        page = await context.new_page()
        await _attach_recorder(page, records)

        print(f"[inspect] Navigating to {DATVE_URL} ...")
        nav_error = None
        try:
            await page.goto(DATVE_URL, wait_until="networkidle", timeout=45000)
        except Exception as exc:
            nav_error = str(exc)
            print(f"[inspect] networkidle warning: {exc}")
            try:
                await page.goto(DATVE_URL, wait_until="domcontentloaded", timeout=30000)
            except Exception as exc2:
                nav_error = f"{nav_error} | {exc2}"

        await page.wait_for_timeout(wait_ms)
        dom_upcoming = await _inspect_dom_datve(page)
        final_url = page.url

        # Try clicking "Đã diễn ra" tab if present to capture its endpoint
        clicked_past = False
        for label in ("Đã diễn ra", "Sự kiện đã diễn ra"):
            try:
                locator = page.get_by_text(label, exact=False).first
                if await locator.is_visible(timeout=2000):
                    await locator.click(timeout=3000)
                    await page.wait_for_timeout(3000)
                    clicked_past = True
                    tab_records["past_tab_clicked"] = label
                    tab_records["past_dom"] = await _inspect_dom_datve(page)
                    break
            except Exception:
                continue

        await browser.close()

    result = {
        "mode": "public",
        "target_url": DATVE_URL,
        "final_url": final_url,
        "inspected_at": datetime.now(timezone.utc).isoformat(),
        "navigation_error": nav_error,
        "clicked_past_tab": clicked_past,
        "discovered_endpoints": records,
        "dom_summary": dom_upcoming,
        "tab_records": tab_records,
    }
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[inspect] Captured {len(records)} XHR/Fetch endpoints -> {output_path}")
    return result


async def inspect_with_login(output_path: Path) -> dict[str, Any]:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    visited_pages: list[dict[str, Any]] = []

    async with async_playwright() as p:
        launch_opts = await _detect_channel_or_executable(p)
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
            locale="vi-VN",
            viewport={"width": 1366, "height": 860},
            **launch_opts,
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await _attach_recorder(page, records)

        print(f"[inspect] Opening {BASE_URL} in headed Chromium with profile {PROFILE_DIR}")
        await page.goto(BASE_URL, wait_until="domcontentloaded", timeout=45000)
        print()
        print(">>> Hãy đăng nhập iCTSV hoặc Office 365 trong cửa sổ trình duyệt vừa mở.")
        print(">>> Sau khi đăng nhập xong, quay lại terminal này và nhấn Enter.")
        await asyncio.to_thread(input)

        # Visit /hoat-dong
        for url in [HOATDONG_URL, *DRL_CANDIDATE_URLS]:
            try:
                print(f"[inspect] Visiting {url} ...")
                await page.goto(url, wait_until="networkidle", timeout=30000)
                await page.wait_for_timeout(4000)
                title = await page.title()
                visited_pages.append({"requested": url, "final_url": page.url, "title": title})
            except Exception as exc:
                visited_pages.append({"requested": url, "error": str(exc)})

        print(">>> Nếu trang điểm rèn luyện nằm ở đường dẫn khác, hãy mở nó trong trình duyệt.")
        print(">>> Nhấn Enter để lưu kết quả khám phá.")
        await asyncio.to_thread(input)

        cookies = await context.cookies()
        cookie_names = sorted({c["name"] for c in cookies})
        local_storage_keys = await page.evaluate("() => Object.keys(window.localStorage || {})")
        await context.close()

    result = {
        "mode": "authenticated",
        "base_url": BASE_URL,
        "profile_dir": str(PROFILE_DIR),
        "inspected_at": datetime.now(timezone.utc).isoformat(),
        "visited_pages": visited_pages,
        "cookie_names": cookie_names,
        "local_storage_keys": local_storage_keys,
        "discovered_endpoints": records,
    }
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[inspect] Captured {len(records)} authenticated endpoints -> {output_path}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Live endpoint inspector for ctsv.hust.edu.vn")
    parser.add_argument(
        "--with-login",
        action="store_true",
        help="Open headed Chromium with persistent profile to capture authenticated iCTSV endpoints.",
    )
    parser.add_argument("--wait-ms", type=int, default=6000, help="Extra wait after page load (ms).")
    args = parser.parse_args()

    if args.with_login:
        out = CONFIG_DIR / "discovered_ictsv.json"
        asyncio.run(inspect_with_login(out))
    else:
        out = CONFIG_DIR / "discovered_datve.json"
        asyncio.run(inspect_public(out, wait_ms=args.wait_ms))
    return 0


if __name__ == "__main__":
    sys.exit(main())
