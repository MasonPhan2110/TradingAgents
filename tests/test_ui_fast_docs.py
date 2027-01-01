"""The public documentation describes both UI update beats and their fallback."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_guide_explains_fast_beat_fallback_times_and_alert_retention():
    guide = _text("HUONG_DAN.md")

    for phrase in (
        "nhịp nhanh",
        "5 giây",
        "nhịp chậm",
        "2 phút",
        "dự phòng",
        "60 giây",
        "giờ đọc",
        "10 giây",
        "ở lại",
        "tối đa 2 phút",
        "lực bán 30 phút",
        "khối ngoại",
        "bên mua cạn",
        "không đọc được giá",
        "Thanh báo",
    ):
        assert phrase in guide


def test_guide_explains_the_alert_bar_and_every_time_label():
    guide = _text("HUONG_DAN.md")

    for phrase in (
        "HPG vừa xuống dưới cắt lỗ lúc 10:42",
        'ghi "**Mới**" trong một phút',
        "Nhiều cảnh báo gộp vào một thanh",
        "Ở màn Báo cáo, Kết quả, Tác vụ và Cài đặt, thanh chỉ thêm cảnh báo mới khi bạn quay lại",
        "Giá đang khớp, quét lúc …",
        "2 mã và 1 chỉ số cập nhật mỗi 2 phút",
        "giá lúc 10:41",
        "Tài khoản và lệnh khớp là số lúc …, giá vẫn cập nhật",
    ):
        assert phrase in guide


def test_claude_describes_the_two_ui_beats_and_market_db_reader():
    claude = _text("CLAUDE.md")
    assert "fast beat" in claude
    assert "slow" in claude
    assert "market.db" in claude
    assert "scanloop" in claude


def test_docs_do_not_claim_all_ui_prices_update_only_every_two_minutes():
    texts = [_text(name) for name in ("HUONG_DAN.md", "CLAUDE.md")]
    forbidden = (
        "giao diện tự chạy `scan` mỗi 2 phút",
        "giá và cảnh báo cập nhật mỗi 2 phút",
        "tất cả giá ... mỗi 2 phút",
        "all prices update every 2 minutes",
    )
    assert [phrase for text in texts for phrase in forbidden if phrase in text] == []


def test_guide_does_not_say_the_screens_update_only_after_a_scan():
    # AC-55: the fast beat updates Hôm nay and the account screen between scans.
    assert "tự cập nhật sau mỗi lần quét" not in _text("HUONG_DAN.md")


def test_changelog_mentions_the_two_ui_beats():
    changelog = _text("CHANGELOG.md")
    assert "fast price and index beat" in changelog
    assert "2-minute scan" in changelog
