"""The guide, CLAUDE.md and the code graph on the day's other data ``collect`` keeps (t416: AC-39, AC-40)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def _missing(text, terms):
    return [t for t in terms if t not in text]


def _between(text, start, end):
    found = re.search(rf"^{re.escape(start)}.*?(?=^{end}|\Z)", text, re.M | re.S)
    assert found, f"no part starting {start!r}"
    return found[0]


@pytest.mark.unit
def test_ac39_the_guide_says_what_collect_keeps_and_how():
    guide = _between(_read("HUONG_DAN.md"), "## 3i.", "## ")
    assert _missing(guide, [
        # what is kept
        "Cung cầu theo khung 15 phút", "khối ngoại", "room", "sổ lệnh", "thỏa thuận",
        # on the day
        "Phải chạy trong ngày",
        # requests and time
        "124 request", "40 giây", "120 request",
        # the month has no volume
        "chỉ có tỷ lệ, không có khối lượng", "bsa-month",
        # statuses
        "`ok`", "`partial`", "`empty`", "`undated`", "`mismatch`",
        # --status and tables
        "collect --status", "Cung cầu, khối ngoại và thỏa thuận",
        "`flow_15m`", "`flow_ratio_1d`", "`day_summary`", "`put_through`",
    ]) == []


@pytest.mark.unit
def test_ac40_claude_md_names_the_new_data_the_vendor_and_the_live_facts():
    text = _read("CLAUDE.md")
    collect_line = next(line for line in text.splitlines() if line.strip().startswith("- `collect.py`:"))
    assert _missing(collect_line, ["supply and demand", "foreign trading", "room", "put-through"]) == []
    vendors = next(line for line in text.splitlines() if "Vendors in `dataflows/vendors/`" in line)
    assert "`tcbs_market.py`" in vendors
    api = _between(text, "- **TCBS Open API:**", r"- \*\*")
    assert _missing(api, ["tcbs_market.py", "seen live 2026-12-29", "shares", "VND", "`tradingDate`",
                          "no date", "tickers", "600", "order book", "after the close"]) == []


@pytest.mark.unit
def test_ac40_the_code_graph_maps_tcbs_market():
    assert "| `tcbs_market.py` |" in _read("docs/codegraph/MODULES.md")
    assert "## tradingagents/dataflows/vendors/tcbs_market.py" in _read("docs/codegraph/SYMBOLS.md")
