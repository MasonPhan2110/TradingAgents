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

