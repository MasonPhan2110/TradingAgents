"""What the CLI and the Telegram bot say about the day's other data, and ``collect --status``."""

import sqlite3

import pytest
from typer.testing import CliRunner

import cli.main
from tradingagents import collect, telegram_bot

NEW_STATUSES = {
    "flow_15m": {"ok": ["HDB"], "already": ["FPT"], "partial": ["VCB"], "mismatch": ["HPG"],
                 "undated": ["TCB", "MBB"]},
    "day_summary": {"ok": ["HDB", "FPT"], "empty": ["VCB"]},
    "put_through": {"ok": ["HOSE", "HNX"], "empty": ["UPCOM"]},
    "flow_ratio_1d": {"ok": ["HDB"]},
}


def _result(**kw):
    return collect.Result(symbols=6, bars_added=10, tick_rows=20, statuses={"ok": ["HDB"]}, requests=150,
                          days={"2026-11-04"}, **kw)


@pytest.fixture
def config(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(cli.main.console, "width", 250)
    return config


def _cli(monkeypatch, result):
    monkeypatch.setattr(collect, "run", lambda *a, **kw: result)
    out = CliRunner().invoke(cli.main.app, ["collect", "--symbols", "HDB"])
    assert out.exit_code == 0, out.output
    return out.output


def _bot(config, monkeypatch, result):
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", lambda basket: [{"symbol": "HDB"}])
    monkeypatch.setattr(collect, "run", lambda *a, **kw: result)
    commands = telegram_bot.Commands(config)
    monkeypatch.setattr(commands, "book", lambda: None)
    return commands.collect([])[0]


@pytest.mark.unit
def test_the_command_says_what_the_new_data_got(config, monkeypatch):
    out = _cli(monkeypatch, _result(new_statuses=NEW_STATUSES, new_requests=124))
    assert "1 mã" in out and "Từng lệnh khớp, đã lưu: 1 mã" in out
    assert ("Cung cầu 15 phút: đã lưu 3 mã (thiếu vài nhóm: VCB); chưa lưu 3 mã "
            "(lệch ngày hoặc khối lượng: HPG; không xác định được ngày: TCB, MBB)") in out
    assert "Khối ngoại và room: đã lưu 2 mã; chưa lưu 1 mã (không có dữ liệu: VCB)" in out
    assert "Thỏa thuận: đã lưu 2 sàn; chưa lưu 1 sàn (không có dữ liệu: UPCOM)" in out
    assert "Tỷ lệ một tháng: đã lưu 1 mã; chưa lưu 0 mã" in out
    assert "Dữ liệu mới: thêm 124 request." in out


@pytest.mark.unit
def test_the_command_says_nothing_of_new_data_when_there_is_none(config, monkeypatch):
    out = _cli(monkeypatch, _result())
    assert "Dữ liệu mới" not in out and "Cung cầu 15 phút:" not in out


@pytest.mark.unit
def test_the_bot_adds_one_line_with_the_same_counts(config, monkeypatch):
    before = _bot(config, monkeypatch, _result())
    after = _bot(config, monkeypatch, _result(new_statuses=NEW_STATUSES, new_requests=124))
    assert after.split("\n")[:-1] == before.split("\n")
    assert after.split("\n")[-1] == (
        "Dữ liệu mới: "
        "Cung cầu 15 phút: đã lưu 3 mã (thiếu vài nhóm: 1), chưa lưu 3 mã (lệch ngày hoặc khối lượng: 1, không xác định được ngày: 2); "
        "Khối ngoại và room: đã lưu 2 mã, chưa lưu 1 mã (không có dữ liệu: 1); "
        "Thỏa thuận: đã lưu 2 sàn, chưa lưu 1 sàn (không có dữ liệu: 1); "
        "Tỷ lệ một tháng: đã lưu 1 mã, chưa lưu 0 mã; "
        "thêm 124 request.")


@pytest.mark.unit
def test_the_bot_keeps_the_stop_message_last(config, monkeypatch):
    text = _bot(config, monkeypatch, _result(new_requests=1, stopped="HDB: 429"))
    assert text.split("\n")[1:] == ["Dữ liệu mới: thêm 1 request.", "Đã dừng: HDB: 429. Chạy lại để làm tiếp."]


def _status(monkeypatch):
    def refuse(*a, **kw):
        raise AssertionError("--status sends no request")

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs._get", refuse)
    monkeypatch.setattr(collect, "run", refuse)
    out = CliRunner().invoke(cli.main.app, ["collect", "--status"])
    assert out.exit_code == 0, out.output
    return out.output


@pytest.mark.unit
def test_status_without_new_data_says_so(config, monkeypatch):
    out = _status(monkeypatch)
    assert "Dữ liệu đã thu thập" in out
    assert "Chưa có dữ liệu cung cầu, khối ngoại hay thỏa thuận." in out


@pytest.mark.unit
def test_status_reads_a_database_made_before_the_new_tables(config, monkeypatch):
    conn = sqlite3.connect(collect.db_path(config))
    conn.executescript(collect.SCHEMA.split("CREATE TABLE IF NOT EXISTS flow_15m")[0])
    with conn:
        conn.execute("INSERT INTO bars_1m VALUES ('HDB', '2026-11-04 09:15', '2026-11-04', 1, 1, 1, 1, 100)")
    conn.close()
    out = _status(monkeypatch)
    assert "2026-11-04" in out
    assert "Chưa có dữ liệu cung cầu, khối ngoại hay thỏa thuận." in out


@pytest.mark.unit
def test_status_tables_the_new_data_per_day(config, monkeypatch):
    conn = collect.connect(config)
    with conn:
        for symbol in ("HDB", "FPT", "VCB", "TCB"):
            conn.execute("INSERT INTO flow_15m (symbol, day, investor_group, time) VALUES (?, '2026-11-04', 'all', '09:15')",
                         (symbol,))
        for symbol in ("HDB", "FPT", "VCB"):
            conn.execute("INSERT INTO day_summary (symbol, day) VALUES (?, '2026-11-04')", (symbol,))
        for floor in ("HOSE", "HNX"):
            conn.execute("INSERT INTO collect_runs VALUES (?, '2026-11-04', 'put_through', 'ok', 0, 1, '', 'then')", (floor,))
        for seq in range(7):
            conn.execute("INSERT INTO put_through (floor, day, seq, symbol) VALUES ('HOSE', '2026-11-04', ?, 'HDB')", (seq,))
        conn.execute("INSERT INTO flow_ratio_1d (symbol, day, investor_group) VALUES ('HDB', '2026-10-05', 'all')")
    conn.close()
    lines = _status(monkeypatch).splitlines()

    def cells(day):
        return [c.strip() for line in lines if day in line for c in line.split("│")[1:-1]]

    assert cells("2026-11-04") == ["2026-11-04", "4", "3", "2", "7", "0"]
    assert cells("2026-10-05") == ["2026-10-05", "0", "0", "0", "0", "1"]
    text = "\n".join(lines)
    for head in ("Mã có cung cầu", "Mã có khối ngoại và room", "Số sàn", "Số thỏa thuận", "Mã có tỷ lệ từ tháng"):
        assert head in text
