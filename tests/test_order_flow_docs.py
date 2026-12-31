"""User and contributor documentation for the Market Analyst order-flow tool."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.unit
def test_huong_dan_documents_order_flow_behavior_and_storage():
    guide = (ROOT / "HUONG_DAN.md").read_text(encoding="utf-8")
    section4 = guide.split("## 4. Phân tích sâu một mã", 1)[1].split("## 5.", 1)[0]
    section3i = guide.split("## 3i. Thu thập dữ liệu thị trường", 1)[1].split("## 3i-2.", 1)[0]
    sources = guide.split("## 6. Nguồn dữ liệu theo loại", 1)[1].split("## 7.", 1)[0]

    assert all(term.casefold() in section4.casefold() for term in (
        "Market Analyst", "dòng tiền", "ngày quá khứ", "đã lưu", "trong phiên", "tạm tính",
        "request", "ước tính",
    ))
    assert all(term.casefold() in section3i.casefold() for term in (
        "sau giờ đóng cửa", "market.db", "không thay thế `collect`",
        "thỏa thuận", "không lưu được vào ngày sau",
    ))
    assert "Dòng tiền và cung cầu cho Market Analyst (`get_order_flow`)".casefold() in sources.casefold()


@pytest.mark.unit
def test_claude_md_names_order_flow_tool_and_write_timing():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "order_flow.py" in text
    assert "get_order_flow" in text
    assert "analysis writes to `market.db` only after the close" in text
