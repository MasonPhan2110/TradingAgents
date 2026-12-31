"""Documentation checks for the t420 money-flow and live-scan additions."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8")


@pytest.mark.unit
def test_guide_explains_flow_inputs_alerts_missing_line_and_today_location():
    guide = _read("HUONG_DAN.md")
    for text in (
        "Dòng tiền", "mua chủ động", "khối ngoại", "collect" , "trước `evening`",
        "websocket", "REST", "bán chủ động", "65%", "15%", "10 tỷ", "bên mua cạn",
        "20%", "giá sàn", "ước lượng ban đầu", "Cần xem bây giờ", "Thiếu số liệu",
        "không phải cảnh báo",
    ):
        assert text.casefold() in guide.casefold(), text


@pytest.mark.unit
def test_claude_describes_new_inputs_and_preserves_plan_invariants():
    text = _read("CLAUDE.md")
    for term in ("rank.py", "daily.py", "scan.py", "money_flow.py", "scores", "order sizes", "plan"):
        assert term.casefold() in text.casefold(), term
    assert "never changes scores, order sizes or the plan" in text


@pytest.mark.unit
def test_live_check_records_safe_replacements_without_secrets():
    text = _read("docs/office/t420/live-check.md")
    for term in ("results_dir", "websocket", "REST", "Dòng tiền", "flow lines", "not checked live", "alert"):
        assert term.casefold() in text.casefold(), term
    assert "token" not in text.casefold() and "cổ phiếu đang giữ" not in text.casefold()


@pytest.mark.unit
def test_guide_today_screen_section_places_the_new_alerts():
    """AC-49: 3m says where the three alerts appear on Hôm nay."""
    section = _read("HUONG_DAN.md").split("\n## 3m.")[1].split("\n## 3n.")[0]
    row = next(line for line in section.splitlines() if line.startswith("| Cần xem bây giờ"))
    assert "bên mua cạn" in row
    assert "bán mạnh" in row or "bán chủ động" in row
    assert "ngoại bán ròng" in section


@pytest.mark.unit
def test_live_check_holds_the_flow_entry_and_card_lines_themselves():
    """AC-48: the record shows the evening entry and one card's flow lines, not only test names."""
    text = _read("docs/office/t420/live-check.md")
    assert "Latest session " in text and "Foreign room" in text
    assert "Nguồn:" in text


@pytest.mark.unit
def test_live_check_records_the_whole_of_one_card_s_flow_lines():
    """AC-48: all the card's flow lines, with their figures, not fragments cut off by "..."."""
    text = _read("docs/office/t420/live-check.md")
    for start in ("Latest session ", "Large institutions (shark) net:", "Foreign net:", "Foreign room:"):
        assert start in text, start
    assert "buy ratio ..." not in text


@pytest.mark.unit
def test_live_check_evening_entry_is_the_one_the_evening_report_writes():
    """AC-48: the evening reads with ``day_totals=True``, so its entry always names a day, never "không rõ"."""
    text = _read("docs/office/t420/live-check.md")
    assert "của ngày không rõ" not in text
    assert "- **Mua chủ động ròng**: TCB +60.0 tỷ (mua 71%)" in text
    assert "- **Bán chủ động ròng**: FPT -60.0 tỷ (mua 43%)" in text

