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
def test_hom_nay_without_a_plan_links_to_the_ranking(section):
    today = {line.split("|")[1].strip() if line.startswith("|") else line.split(":")[0]: line
             for line in section.splitlines()}
    empty = today["Chưa có tài khoản, kế hoạch lẫn lần quét"]
    assert _missing(empty, ["liên kết \"Mở Chạy lệnh để xếp hạng\"", "mục Chạy lệnh"]) == []
    plan = today["- **Kế hoạch**"]
    assert _missing(plan, [
        "Chưa có kế hoạch thì có liên kết \"Mở Chạy lệnh để xếp hạng\"",
        "mục Chạy lệnh của màn Tác vụ và hệ thống", "bấm liên kết chưa chạy gì",
    ]) == []
    assert "hiện lệnh để chép" not in section


@pytest.mark.unit
def test_the_guide_keeps_the_ranking_commands_of_the_terminal():
    guide = GUIDE.read_text(encoding="utf-8")
    assert "| `tradingagents rank VN30 --portfolio tcbs` | Lập lại kế hoạch" in guide
    assert "\ntradingagents rank VN30 --portfolio tcbs                 # top 10" in guide


@pytest.mark.unit
def test_the_changelog_says_the_home_screen_links_to_the_re_ranking():
    changelog = (GUIDE.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    entries = [line for line in changelog.splitlines() if line.startswith("- The web UI can run a re-ranking")]
    assert len(entries) == 1
    assert "its block without a plan and its first steps link to it instead of showing the terminal command" in entries[0]


@pytest.mark.unit
def test_the_detail_screen_is_described(section):
    assert _missing(section, [
        "#/chart/", "Nến ngày", "1 tháng", "3 tháng", "Phiên trước", "Phiên sau", "Dữ liệu đến",
        "Thu thập dữ liệu", "Các mức giá", "Đang giữ", "Khớp thật", "Giả lập", "Cảnh báo hôm nay",
    ]) == []


@pytest.mark.unit
def test_the_shell_is_described(section):
    assert _missing(section, ["Ctrl+K", "⌘K", "Tối → Sáng → Theo hệ thống → Tối", "chỉ đọc", "Dải lệnh"]) == []


@pytest.mark.unit
def test_the_tasks_and_run_screens_are_described(section):
    assert _missing(section, [
        "#/control", "#/run", "Phân tích một mã", "Trạng thái tác vụ", "Hoạt động hôm nay",
        "nhà cung cấp AI", "nghiêng mua, trung lập, nghiêng bán", "5 phòng với 12 agent", "Bỏ qua",
        "Chạy lại từ đầu", "Log chạy", "Lệnh chạy từ terminal không hiện",
    ]) == []
    assert "Tạm thời chưa có" not in section


@pytest.mark.unit
def test_the_reports_screens_are_described(section):
    assert _missing(section, [
        "Màn Báo cáo", "#/reports", "Mã hoặc ngày", "21/12", "Mục lục", "Các file", "Trước", "Tiếp", "Quyết định của CIO",
        "#/reports?report=…&file=…",
    ]) == []


@pytest.mark.unit
def test_the_backtest_screen_is_described(section):
    assert _missing(section, [
        "Màn Backtest", "#/replay", "300.000.000", "10.000.000", "×10", "Tua tới phiên", "Dừng hẳn", "21 phiên", "08:30",
        "không gọi model", "trước 23/12/2026",
    ]) == []
