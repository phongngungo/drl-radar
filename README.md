# HUST ĐRL Radar

Ứng dụng PWA + watcher nền 24/7 cho sinh viên Đại học Bách khoa Hà Nội (HUST):
- **Đề xuất hoạt động theo điểm thực nhận:** tự động lọc bỏ tiêu chí đã có / đang chờ duyệt / chạm trần nhóm theo khung 5 nhóm 100đ (Thông tư 40/2026/TT-BGDĐT).
- **Cảnh báo tức thì hoạt động mới khớp tiêu chí thiếu** trên `/hoat-dong`.
- **Săn vé `/dat-ve` 24/7** với cảnh báo ưu tiên cao (Priority 5, vượt qua giờ im lặng).
- **Đa kênh thông báo chống trễ cho Android ROM Trung Quốc** (`ntfy.sh` WebSocket trực tiếp, `PushPlus` / `WxPusher` qua WeChat, `Telegram Direct APK`).
- **Tích hợp sẵn kiểm tra Doze mode 15 phút**, **Lộ trình tối ưu ít việc nhất** (80/90/100đ), và bảo vệ bằng **mã PIN**.

---

## 1. Kết quả khảo sát thực tế `ctsv.hust.edu.vn/dat-ve`
- Công cụ: `backend/tools/inspect_endpoints.py` (đã ghi vào `backend/config/discovered_datve.json`).
- Kiến trúc: **Vue 2 + Element UI SPA**.
- API thật đã xác minh: `POST https://ctsv.hust.edu.vn/bknexus/Event/GetEvents` (các trường: `EventId`, `Title`, `Content`, `StartTime`, `EndTime`, `CloseTime`, `Location`, `Capacity`, `Registered`, `Remaining`, `State`, `StateText`, `MyTicket`, `TicketCode`).
- Lưu ý quan trọng: Endpoint `bknexus/Event/GetEvents` yêu cầu phiên đăng nhập Office 365 (`@sis.hust.edu.vn`), nếu chưa đăng nhập sẽ trả `{"RespCode": 401, "RespText": "Phiên đăng nhập không hợp lệ"}`. Chạy chế độ `--with-login` một lần để lưu phiên vào `./data/browser_profile`.

---

## 2. Chạy nhanh trên Windows (1 chạm)
1. Sao chép `.env.example` → `.env` và đổi `APP_ACCESS_PIN`, `SESSION_SECRET`, `SYNC_API_KEY`.
2. Nhấp đúp `start.bat` (tự tạo venv, build PWA và chạy tại `http://localhost:8000`).
3. Để mở trên điện thoại qua HTTPS: chạy `start_tunnel.bat` (dùng Cloudflare Tunnel), rồi **Thêm vào màn hình chính** trên trình duyệt điện thoại để cài như app.

---

## 3. Khám phá endpoint iCTSV & lưu phiên đăng nhập
```bash
# Chế độ công khai (/dat-ve)
backend\.venv\Scripts\python.exe backend\tools\inspect_endpoints.py

# Chế độ đăng nhập (mở trình duyệt lưu ./data/browser_profile)
backend\.venv\Scripts\python.exe backend\tools\inspect_endpoints.py --with-login
```

Ngoài ra, bạn có thể dùng **Tampermonkey Userscript** (`GET /api/sync/tampermonkey.user.js`) hoặc **Bookmarklet 1 chạm** ngay trong mục **Cài đặt** để đồng bộ thụ động không cần lưu mật khẩu.

---

## 4. Triển khai VPS 24/7 (Docker)
```bash
cp .env.example .env
# Chỉnh sửa .env (APP_ACCESS_PIN, NTFY_TOPIC, ...)
docker compose up -d --build
```

Hoặc chạy từng lượt bằng cron / Windows Task Scheduler:
```bash
backend/.venv/bin/python -m backend.run_once --target all
```

---

## 5. Checklist nhận thông báo không trễ trên máy Android nội địa / ROM Trung Quốc
1. **Tự khởi chạy (Autostart):** bật cho `ntfy` / `Telegram` / `WeChat`.
2. **Không hạn chế pin (No restrictions):** tắt tối ưu pin nền / ngủ sâu ứng dụng.
3. **Khóa đa nhiệm (Lock in Recents):** khóa ứng dụng trong màn hình đa nhiệm.
4. **Bật Instant delivery / Keep-Alive:** trong `ntfy` bật *Instant delivery*; trong *Telegram Direct APK* bật *Keep-Alive Service*.
5. Vào **Cài đặt → Gửi thử sau 15 phút (Test khóa màn hình)** để xác nhận thông báo vẫn nổ ngay khi tắt màn hình.

---

## 6. Chạy kiểm thử
```bash
backend\.venv\Scripts\python.exe -m pytest -v
```
