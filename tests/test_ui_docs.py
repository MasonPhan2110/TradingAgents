"""HUONG_DAN.md section 3m must describe the two screens, "Hôm nay" and a listing's detail, and where
the old addresses lead."""

import re
from pathlib import Path

import pytest

GUIDE = Path(__file__).resolve().parents[1] / "HUONG_DAN.md"


@pytest.fixture(scope="module")
def section():
    found = re.search(r"^## 3m\..*?(?=^## )", GUIDE.read_text(encoding="utf-8"), re.M | re.S)
    assert found, "HUONG_DAN.md has no section 3m"
    return found[0]


def _missing(text, terms):
    return [t for t in terms if t not in text]


@pytest.mark.unit
def test_the_today_screen_is_described(section):
    assert _missing(section, [
        "Hôm nay", "Cần xem bây giờ", "Kế hoạch còn mở", "Việc theo kế hoạch", "Chờ điều kiện", "Chỉ giữ",
        "Theo dõi", "Không có trong kế hoạch", "Chưa đủ tiền mặt để mua", "KILL đang bật",
        "Chưa có mức cắt lỗ", "Đăng nhập", "14:15", "14:30", "14:45", "cảnh báo hôm nay", "Tổng kết",
        "Chạy báo cáo chiều", "Đã chạy thì không hủy được", "Đọc báo cáo", "giá 01/12",
        "Danh mục và kế hoạch",
    ]) == []


@pytest.mark.unit
def test_the_detail_screen_is_described(section):
    assert _missing(section, [
        "#/chart/", "Nến ngày", "1 tháng", "3 tháng", "Phiên trước", "Phiên sau", "Dữ liệu đến",
        "Thu thập dữ liệu", "Các mức giá", "Đang giữ", "Khớp thật", "Giả lập", "Cảnh báo hôm nay",
    ]) == []


@pytest.mark.unit
def test_the_shell_and_what_waits_for_part_4_are_described(section):
    assert _missing(section, [
        "Ctrl+K", "⌘K", "Tối → Sáng → Theo hệ thống → Tối", "LLM: <provider>", "chỉ đọc",
        "danh sách agent", "Đang diễn ra", "nghiêng mua/bán",
    ]) == []
