"""The guide, CLAUDE.md, the changelog and the code graph on the session stream (t417: AC-45, AC-47, AC-48)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

TABLES = ("`stream_latest`", "`stream_index_latest`", "`stream_1m`", "`stream_index_1m`")


def _read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def _missing(text, terms):
    return [t for t in terms if t not in text]


def _between(text, start, end):
    found = re.search(rf"^{re.escape(start)}.*?(?=^{end}|\Z)", text, re.M | re.S)
    assert found, f"no part starting {start!r}"
    return found[0]


def _section(prefix):
    return _between(_read("HUONG_DAN.md"), prefix, "## ")


@pytest.mark.unit
def test_ac47_the_guide_has_the_section_right_after_3i():
    headings = re.findall(r"^## (\S+)", _read("HUONG_DAN.md"), re.M)

    assert headings[headings.index("3i.") + 1:headings.index("3i.") + 3] == ["3i-2.", "3j."]


@pytest.mark.unit
def test_ac47_the_guide_says_what_stream_keeps_and_how():
    assert _missing(_section("## 3i-2."), [
        # what is kept, and where
        *TABLES, "3 mức mua và bán", "trần/sàn/tham chiếu", "room", "không dựng lại được",
        # running it and turning it off
        "tradingagents stream VN30 --portfolio tcbs", "tradingagents ui", "TRADINGAGENTS_MARKET_STREAM=false",
        # one connection
        "Một kết nối cho mỗi token", "không chặn được máy khác", "Pi",
        # signing in again and gaps
        "tradingagents login tcbs", "không phải khởi động lại", "`volume` = 0", "NULL", "không nội suy",
    ]) == []


@pytest.mark.unit
def test_ac47_the_ui_section_the_database_and_the_errors_name_the_stream():
    assert _missing(_section("## 3m."), ["websocket", "TRADINGAGENTS_MARKET_STREAM=false"]) == []
    assert _missing(_section("## 3i."), TABLES) == []
    assert _missing(_section("## 3l."), TABLES) == []
    assert _missing(_section("## 7."), [
        "Một tiến trình khác đang giữ kết nối TCBS", "TCBS không nhận phiên đăng nhập", "Mất kết nối",
    ]) == []


@pytest.mark.unit
def test_ac48_claude_md_names_the_command_the_module_and_the_live_facts():
    text = _read("CLAUDE.md")
    cli = next(line for line in text.splitlines() if line.startswith(".venv/bin/tradingagents --help"))
    assert re.search(r"\bstream\b", cli)
    assert any(line.strip().startswith("- `market_stream.py`:") for line in text.splitlines())
    vendors = next(line for line in text.splitlines() if "Vendors in `dataflows/vendors/`" in line)
    assert "`tcbs_stream.py`" in vendors
    api = _between(text, "- **TCBS Open API:**", r"- \*\*")
    assert _missing(api, [
        "seen live 2026-12-29 13:31", "one token", "711", "VND", "shares", "not sent again", "`C001`",
        "`C002S60`", "`tradingDate`", "VN30", "30 s", "Not verified", "`C002S900`", "auctions", "lunch",
    ]) == []


@pytest.mark.unit
def test_the_changelog_has_the_stream_under_unreleased():
    unreleased = _between(_read("CHANGELOG.md"), "## [Unreleased]", r"## \[")

    assert "tradingagents stream" in unreleased


@pytest.mark.unit
def test_ac45_the_code_graph_maps_market_stream():
    assert "| `market_stream.py` |" in _read("docs/codegraph/MODULES.md")
    assert "## tradingagents/market_stream.py" in _read("docs/codegraph/SYMBOLS.md")
