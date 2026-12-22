"""The user guide, .env.example and changelog texts on settings (t331: AC-34 to AC-40)."""

import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "HUONG_DAN.md").read_text(encoding="utf-8")
STORE_HEADING = "## 3n. Kho cài đặt mã hóa"


def _section(prefix):
    found = re.search(rf"^{re.escape(prefix)}.*?(?=^## |\Z)", GUIDE, re.M | re.S)
    assert found, f"HUONG_DAN.md has no section {prefix}"
    return found[0]


def _missing(text, terms):
    return [t for t in terms if t not in text]


def _slug(heading):
    return re.sub(r"[^\w\- ]", "", heading.lstrip("# ").lower()).replace(" ", "-")


@pytest.mark.unit
def test_ac34_store_section_describes_page_files_and_protection():
    assert re.findall(r"^## .*Kho cài đặt.*$", GUIDE, re.M) == [STORE_HEADING]
    store = _section(STORE_HEADING)
    assert _missing(store, [
        "Cài đặt", "#/settings", "HỆ THỐNG", "(#3m-giao-diện-web-ui)",
        "~/.tradingagents", "settings.enc", "settings.key", "settings-audit.log", "Fernet",
        "Keychain", "`keyring` đã được cài và dùng được", "0600",
        "không phải là gói phụ thuộc",
        "không bao giờ được gửi lại đầy đủ cho trình duyệt",
        "127.0.0.1", "X-TradingAgents-Settings: 1",
        "nhật ký không chứa giá trị",
        "biến môi trường thật > `.env` > kho",
    ]) == []


@pytest.mark.unit
def test_ac35_store_section_shows_the_commands_and_the_migration():
    store = _section(STORE_HEADING)
    assert _missing(store, [
        "tradingagents settings list", "tradingagents settings set ",
        "tradingagents settings unset ", "tradingagents settings migrate",
        "lịch sử shell", "xác nhận", ".env.bak", "quyền 0600", "chữ thường", "xóa nó",
        # what stays in .env
        "không hợp lệ", "xuống dòng", "TRADINGAGENTS_DATA_DIR", "${TÊN}", ".env.enterprise",
        "Docker vẫn cần `.env`",
    ]) == []


@pytest.mark.unit
def test_ac36_store_section_says_to_back_up_the_key_separately():
    store = _section(STORE_HEADING)
    assert _missing(store, [
        "sao lưu khóa", "settings.key", "Keychain", "**tách riêng** khỏi `settings.enc`",
        "Mất khóa thì không đọc được kho", "ai có cả khóa và `settings.enc` thì đọc được mọi giá trị",
        "`tradingagents backup` không sao lưu khóa và cũng không sao lưu `settings.enc`",
    ]) == []


@pytest.mark.unit
def test_ac37_one_time_setup_gives_the_three_ways_and_links():
    setup = _section("## 1. Cấu hình một lần")
    assert _missing(setup, [
        "**Cài đặt**", "tradingagents settings set", "`.env`", "`.env` thắng",
        "tradingagents settings migrate", f"(#{_slug(STORE_HEADING)})",
    ]) == []
    headings = {_slug(h) for h in re.findall(r"^#{2,4} .*$", GUIDE, re.M)}
    links = re.findall(r"\]\(#([^)/]+)\)", setup)
    assert links and [a for a in links if a not in headings] == []


@pytest.mark.unit
def test_ac38_web_section_keeps_the_sidebar_line_and_mentions_migrate():
    web = _section("## 3m.")
    sidebar = next(line for line in web.splitlines() if line.startswith("- **Sidebar**"))
    assert '`HỆ THỐNG` gồm "Cài đặt" (`#/settings`)' in sidebar
    read_only = next(line for line in web.splitlines() if line.startswith("- **Dòng chỉ đọc**"))
    assert "`tradingagents settings migrate`" in read_only
    assert "`.env`" in read_only


@pytest.mark.unit
def test_ac39_env_example_starts_with_the_store_note():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    note = text.split("\n\n", 1)[0]
    assert all(line.startswith("#") for line in note.splitlines())
    assert not re.search(r"^#?\s*[A-Z][A-Z0-9_]*=", note, re.M)
    flat = " ".join(line.lstrip("# ") for line in note.splitlines())
    assert _missing(flat, [
        "encrypted store", "tradingagents settings set NAME", "tradingagents settings migrate",
        "settings page", ".env takes precedence",
    ]) == []


@pytest.mark.unit
def test_ac40_changelog_lists_the_additions_above_0_7_1():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    sections = re.split(r"^(?=## )", text, flags=re.M)
    old = next(i for i, s in enumerate(sections) if s.startswith("## [0.7.1]"))
    new = sections[old - 1]
    # "Unreleased" is renamed to a version number when it is released.
    assert re.match(r"## \[(Unreleased|\d+\.\d+\.\d+)\]", new)
    added = re.search(r"^### Added$.*?(?=^### |\Z)", new, re.M | re.S)
    assert added
    assert _missing(added[0], [
        "tradingagents settings list", "set NAME", "unset NAME", "tradingagents settings migrate",
        "prompt for a missing API key", "encrypted store",
    ]) == []
    assert hashlib.sha256(sections[old].encode()).hexdigest() == "95900b885d2acad3ba8bc171347d385ca0376b310a82438d503869fddc9edd1f"
