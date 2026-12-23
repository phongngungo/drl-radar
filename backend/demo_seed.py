"""Realistic HUST 2026 ĐRL seed data (Thông tư 40/2026/TT-BGDĐT, 5 groups = 100đ).

Clearly flagged with is_demo=True so the UI displays the 'DỮ LIỆU MẪU' badge
before the user completes their first live iCTSV sync.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def _iso_plus(days: int, hour: int = 17, minute: int = 0) -> str:
    dt = datetime.now(timezone(timedelta(hours=7))).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    ) + timedelta(days=days)
    return dt.isoformat()


DEMO_GROUPS: list[dict[str, Any]] = [
    {
        "id": "TC1",
        "code": "TC1",
        "name": "Chấp hành pháp luật, nội quy, quy chế Đại học",
        "short_name": "Pháp luật & Quy chế",
        "max_points": 25.0,
        "sort_order": 1,
    },
    {
        "id": "TC2",
        "code": "TC2",
        "name": "Tinh thần và thái độ học tập, NCKH, ngoại ngữ, hướng nghiệp",
        "short_name": "Học tập & NCKH",
        "max_points": 20.0,
        "sort_order": 2,
    },
    {
        "id": "TC3",
        "code": "TC3",
        "name": "Hoạt động chính trị - xã hội, văn hóa, văn nghệ, thể thao, kỹ năng mềm, CLB",
        "short_name": "CT-XH & Kỹ năng",
        "max_points": 20.0,
        "sort_order": 3,
    },
    {
        "id": "TC4",
        "code": "TC4",
        "name": "Trách nhiệm công dân trong quan hệ cộng đồng",
        "short_name": "Cộng đồng",
        "max_points": 15.0,
        "sort_order": 4,
    },
    {
        "id": "TC5",
        "code": "TC5",
        "name": "Công tác cán bộ lớp, đoàn thể, hỗ trợ hoạt động, khen thưởng",
        "short_name": "Đoàn thể & Khen thưởng",
        "max_points": 20.0,
        "sort_order": 5,
    },
]

# Starting total: TC1=25/25 (maxed!), TC2=14/20, TC3=13/20, TC4=9/15, TC5=10/20 -> EARNED = 71, PENDING = 6 (TC5: 3 + TC2: 3) -> 77 w/ pending
DEMO_CRITERIA: list[dict[str, Any]] = [
    # TC1 (Max 25 — already maxed out to demonstrate hard cap filtering!)
    {
        "id": "TC1.1", "group_id": "TC1", "code": "TC1.1",
        "name": "Chấp hành đầy đủ quy chế đào tạo, thi và kiểm tra",
        "description": "Không vi phạm quy chế học tập và thi cử trong học kỳ.",
        "points": 10.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC1.2", "group_id": "TC1", "code": "TC1.2",
        "name": "Hoàn thành bài kiểm tra pháp luật / Tuần sinh hoạt công dân",
        "description": "Đạt yêu cầu bài thu hoạch hoặc quiz pháp luật đầu kỳ.",
        "points": 8.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC1.3", "group_id": "TC1", "code": "TC1.3",
        "name": "Tham gia hội thảo an toàn giao thông & an ninh mạng",
        "description": "Điểm danh sự kiện tuyên truyền pháp luật tại Đại học.",
        "points": 7.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC1.4", "group_id": "TC1", "code": "TC1.4",
        "name": "Ký cam kết nội quy phòng chống tệ nạn học đường",
        "description": "Hoàn thành khảo sát/cam kết trực tuyến trên iCTSV.",
        "points": 4.0, "status": "MISSING", "is_demo": True,
    },

    # TC2 (Max 20 — 14 EARNED, 3 PENDING, 3 headroom left -> or 6 if pending excluded)
    {
        "id": "TC2.1", "group_id": "TC2", "code": "TC2.1",
        "name": "Tham gia sinh hoạt học thuật / seminar chuyên ngành",
        "description": "Tham dự hội thảo chuyên môn do Trường/Viện/Khoa tổ chức.",
        "points": 6.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC2.2", "group_id": "TC2", "code": "TC2.2",
        "name": "Hoàn thành khóa học kỹ năng tự học hoặc ngoại ngữ",
        "description": "Minh chứng chứng chỉ ngoại ngữ hoặc bài kiểm tra định kỳ.",
        "points": 5.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC2.3", "group_id": "TC2", "code": "TC2.3",
        "name": "Tham gia ngày hội việc làm / hướng nghiệp HUST",
        "description": "Check-in tại Job Fair hoặc tọa đàm doanh nghiệp.",
        "points": 3.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC2.4", "group_id": "TC2", "code": "TC2.4",
        "name": "Tham dự buổi tập huấn nghiên cứu khoa học sinh viên",
        "description": "Hội thảo phương pháp NCKH, viết báo cáo khoa học.",
        "points": 3.0, "status": "PENDING", "is_demo": True,
    },
    {
        "id": "TC2.5", "group_id": "TC2", "code": "TC2.5",
        "name": "Tham gia cuộc thi học thuật / hackathon cấp Trường",
        "description": "Có giấy chứng nhận tham gia thi Olympic, Hackathon, Robocon.",
        "points": 3.0, "status": "MISSING", "is_demo": True,
    },
    {
        "id": "TC2.6", "group_id": "TC2", "code": "TC2.6",
        "name": "Hoàn thành đánh giá chuẩn đầu ra ngoại ngữ / CV workshop",
        "description": "Tham gia buổi sửa CV và phỏng vấn thử cùng doanh nghiệp.",
        "points": 2.0, "status": "MISSING", "is_demo": True,
    },

    # TC3 (Max 20 — 13 EARNED, 7 headroom)
    {
        "id": "TC3.1", "group_id": "TC3", "code": "TC3.1",
        "name": "Tham gia hoạt động văn hóa, văn nghệ chào tân / hội diễn",
        "description": "Điểm danh khán giả hoặc biểu diễn chương trình văn nghệ.",
        "points": 5.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC3.2", "group_id": "TC3", "code": "TC3.2",
        "name": "Tham gia giải thể thao sinh viên Bách khoa",
        "description": "Giải chạy, bóng đá, cầu lông, eSports cấp Khoa/Đại học.",
        "points": 4.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC3.3", "group_id": "TC3", "code": "TC3.3",
        "name": "Tham dự sinh hoạt chuyên đề chính trị - xã hội",
        "description": "Học tập nghị quyết, tọa đàm truyền thống Bách khoa.",
        "points": 4.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC3.4", "group_id": "TC3", "code": "TC3.4",
        "name": "Tham gia workshop kỹ năng mềm (thuyết trình, quản lý thời gian)",
        "description": "Hoàn thành workshop do Ban CTSV hoặc CLB kỹ năng tổ chức.",
        "points": 4.0, "status": "MISSING", "is_demo": True,
    },
    {
        "id": "TC3.5", "group_id": "TC3", "code": "TC3.5",
        "name": "Tham gia sinh hoạt câu lạc bộ sở thích / học thuật",
        "description": "Hoạt động định kỳ của CLB trực thuộc Hội Sinh viên.",
        "points": 3.0, "status": "MISSING", "is_demo": True,
    },

    # TC4 (Max 15 — 9 EARNED, 6 headroom)
    {
        "id": "TC4.1", "group_id": "TC4", "code": "TC4.1",
        "name": "Chấp hành quy định cư trú ngoại trú / nội trú KTX",
        "description": "Khai báo đầy đủ thông tin cư trú trên hệ thống iCTSV.",
        "points": 5.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC4.2", "group_id": "TC4", "code": "TC4.2",
        "name": "Tham gia chương trình bảo vệ môi trường / Chủ nhật xanh",
        "description": "Chiến dịch dọn vệ sinh khuôn viên hoặc phân loại rác.",
        "points": 4.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC4.3", "group_id": "TC4", "code": "TC4.3",
        "name": "Hiến máu tình nguyện (Giọt Hồng Bách Khoa)",
        "description": "Có giấy chứng nhận hiến máu nhân đạo trong học kỳ.",
        "points": 4.0, "status": "MISSING", "is_demo": True,
    },
    {
        "id": "TC4.4", "group_id": "TC4", "code": "TC4.4",
        "name": "Tham gia hoạt động tình nguyện cộng đồng / hỗ trợ thí sinh",
        "description": "Tình nguyện mùa thi, quyên góp sách vở, dạy học cộng đồng.",
        "points": 3.0, "status": "MISSING", "is_demo": True,
    },

    # TC5 (Max 20 — 10 EARNED, 3 PENDING, 7 headroom)
    {
        "id": "TC5.1", "group_id": "TC5", "code": "TC5.1",
        "name": "Hoàn thành tốt nhiệm vụ thành viên lớp / chi đoàn",
        "description": "Đánh giá cuối kỳ bởi tập thể lớp và cố vấn học tập.",
        "points": 6.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC5.2", "group_id": "TC5", "code": "TC5.2",
        "name": "Hỗ trợ công tác tổ chức sự kiện cấp Khoa/Trường",
        "description": "Cộng tác viên check-in, truyền thông hoặc hậu cần sự kiện.",
        "points": 4.0, "status": "EARNED", "is_demo": True,
    },
    {
        "id": "TC5.3", "group_id": "TC5", "code": "TC5.3",
        "name": "Tham gia đại hội chi đoàn / khảo sát lấy ý kiến người học",
        "description": "Hoàn thành đánh giá môn học và khảo sát chất lượng đào tạo.",
        "points": 3.0, "status": "PENDING", "is_demo": True,
    },
    {
        "id": "TC5.4", "group_id": "TC5", "code": "TC5.4",
        "name": "Làm cộng tác viên hỗ trợ tân sinh viên / ngày hội Open Day",
        "description": "Được xác nhận hoàn thành nhiệm vụ từ đơn vị tổ chức.",
        "points": 4.0, "status": "MISSING", "is_demo": True,
    },
    {
        "id": "TC5.5", "group_id": "TC5", "code": "TC5.5",
        "name": "Nhận giấy khen / thành tích hoạt động Đoàn - Hội",
        "description": "Giấy khen cấp Trường/Khoa hoặc danh hiệu Sinh viên 5 tốt.",
        "points": 4.0, "status": "MISSING", "is_demo": True,
    },
]

DEMO_ACTIVITIES: list[dict[str, Any]] = [
    {
        "id": "demo-act-101",
        "title": "HUST AI & Embedded Hackathon 2026 — Vòng Sơ Loại",
        "organizer": "Trường CNTT&TT (SoICT)",
        "location": "Hội trường C2, ĐH Bách khoa Hà Nội",
        "deadline": _iso_plus(2, 23, 59),
        "start_time": _iso_plus(4, 8, 0),
        "end_time": _iso_plus(4, 17, 0),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 14,
        "slots_total": 120,
        "criteria_ids": ["TC2.5", "TC3.4"],  # +3 (TC2 cap 3) + 4 (TC3 cap 7) = +7đ combo!
        "source": "demo",
        "is_demo": True,
    },
    {
        "id": "demo-act-102",
        "title": "Ngày hội Hiến máu Toàn trường — Giọt Hồng Bách Khoa Đợt 2",
        "organizer": "Hội Thanh niên Vận động Hiến máu HUST",
        "location": "Sảnh nhà C1 — Sân Parabol",
        "deadline": _iso_plus(5, 18, 0),
        "start_time": _iso_plus(7, 7, 30),
        "end_time": _iso_plus(7, 16, 30),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 48,
        "slots_total": 300,
        "criteria_ids": ["TC4.3", "TC4.4"],  # 4 + 3 = 7, capped to TC4 headroom 6 -> +6đ!
        "source": "demo",
        "is_demo": True,
    },
    {
        "id": "demo-act-103",
        "title": "Workshop Kỹ năng Thuyết trình Kỹ thuật & Sinh hoạt CLB Học thuật",
        "organizer": "Ban CTSV & Liên CLB Kỹ năng mềm",
        "location": "Phòng 301 - D9",
        "deadline": _iso_plus(3, 21, 0),
        "start_time": _iso_plus(5, 18, 0),
        "end_time": _iso_plus(5, 20, 30),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 9,
        "slots_total": 60,
        "criteria_ids": ["TC3.4", "TC3.5"],  # 4 + 3 = +7đ
        "source": "demo",
        "is_demo": True,
    },
    {
        "id": "demo-act-104",
        "title": "Tuyển CTV hỗ trợ Ngày hội Tư vấn Tuyển sinh — Open Day",
        "organizer": "Ban Tuyển sinh — Hướng nghiệp & Đoàn Thanh niên",
        "location": "Quảng trường C1 & Nhà thi đấu",
        "deadline": _iso_plus(6, 23, 59),
        "start_time": _iso_plus(10, 6, 30),
        "end_time": _iso_plus(10, 17, 0),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 22,
        "slots_total": 80,
        "criteria_ids": ["TC5.4", "TC5.5"],  # 4 + 4 = 8, capped to TC5 headroom 7 -> +7đ!
        "source": "demo",
        "is_demo": True,
    },
    {
        "id": "demo-act-105",
        "title": "CV Review & Phỏng vấn thử cùng Kỹ sư Bosch / Viettel",
        "organizer": "Trung tâm Hợp tác Doanh nghiệp HUST",
        "location": "Tầng 2 Thư viện Tạ Quang Bửu",
        "deadline": _iso_plus(1, 20, 0),
        "start_time": _iso_plus(3, 13, 30),
        "end_time": _iso_plus(3, 16, 30),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 5,
        "slots_total": 40,
        "criteria_ids": ["TC2.6"],  # +2đ
        "source": "demo",
        "is_demo": True,
    },
    {
        "id": "demo-act-106",
        "title": "Chiến dịch Mùa Đông Ấm — Quyên góp & Hỗ trợ cộng đồng",
        "organizer": "Đội Sinh viên Tình nguyện Đồng hương",
        "location": "Sân thư viện Tạ Quang Bửu",
        "deadline": _iso_plus(8, 22, 0),
        "start_time": _iso_plus(12, 8, 0),
        "end_time": _iso_plus(12, 16, 0),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 30,
        "slots_total": 100,
        "criteria_ids": ["TC4.4"],  # +3đ
        "source": "demo",
        "is_demo": True,
    },
    # Zero effective gain activities (hidden by default to prove hard filtering!)
    {
        "id": "demo-act-201",
        "title": "Tọa đàm An toàn Giao thông & Phòng chống Lừa đảo trực tuyến",
        "organizer": "Ban Công tác Sinh viên",
        "location": "Hội trường C2",
        "deadline": _iso_plus(4, 17, 0),
        "start_time": _iso_plus(6, 14, 0),
        "end_time": _iso_plus(6, 16, 0),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 80,
        "slots_total": 400,
        "criteria_ids": ["TC1.4"],  # TC1 is 25/25 maxed -> 0 effective gain!
        "source": "demo",
        "is_demo": True,
    },
    {
        "id": "demo-act-202",
        "title": "Giải Cầu lông Sinh viên Bách khoa mở rộng",
        "organizer": "Khoa Giáo dục Thể chất",
        "location": "Nhà thi đấu Bách khoa",
        "deadline": _iso_plus(5, 17, 0),
        "start_time": _iso_plus(9, 7, 30),
        "end_time": _iso_plus(9, 17, 0),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 18,
        "slots_total": 64,
        "criteria_ids": ["TC3.2"],  # Already EARNED -> 0 effective gain!
        "source": "demo",
        "is_demo": True,
    },
    {
        "id": "demo-act-203",
        "title": "Tập huấn Phương pháp NCKH dành cho K68–K70",
        "organizer": "Ban Đào tạo & NCKH",
        "location": "Hội trường D8",
        "deadline": _iso_plus(3, 17, 0),
        "start_time": _iso_plus(5, 14, 0),
        "end_time": _iso_plus(5, 16, 0),
        "url": "https://ctsv.hust.edu.vn/hoat-dong",
        "status": "OPEN",
        "slots_remaining": 40,
        "slots_total": 150,
        "criteria_ids": ["TC2.4"],  # PENDING -> 0 when count_pending_as_owned=True, +3 when False!
        "source": "demo",
        "is_demo": True,
    },
]

DEMO_TICKET_EVENTS: list[dict[str, Any]] = [
    {
        "event_id": "demo-ticket-01",
        "title": "Đêm nhạc Chào Xuân Bách Khoa 2026 — Sóng Trẻ",
        "time_text": "19:00 · Thứ Bảy, 26/12/2026",
        "location": "Sân khấu C1 — ĐH Bách khoa Hà Nội",
        "status": "Đang mở đăng ký",
        "remaining_slots": 12,
        "total_slots": 500,
        "url": "https://ctsv.hust.edu.vn/dat-ve",
        "image_url": "",
        "category": "upcoming",
        "is_demo": True,
    },
    {
        "event_id": "demo-ticket-02",
        "title": "Talkshow Cùng Kỹ sư Google & OpenAI: Con đường AI 2027",
        "time_text": "14:00 · Thứ Ba, 29/12/2026",
        "location": "Hội trường B1",
        "status": "Sắp mở đăng ký",
        "remaining_slots": 250,
        "total_slots": 250,
        "url": "https://ctsv.hust.edu.vn/dat-ve",
        "image_url": "",
        "category": "upcoming",
        "is_demo": True,
    },
    {
        "event_id": "demo-ticket-03",
        "title": "Lễ Trao giải Cuộc thi Sáng tạo Khởi nghiệp HUST 2026",
        "time_text": "08:30 · 15/12/2026",
        "location": "Hội trường C2",
        "status": "Đã diễn ra",
        "remaining_slots": 0,
        "total_slots": 300,
        "url": "https://ctsv.hust.edu.vn/dat-ve",
        "image_url": "",
        "category": "past",
        "is_demo": True,
    },
]
