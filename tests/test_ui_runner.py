"""Tests for the command runner (morning / evening / collect buttons)."""
from __future__ import annotations

import re
import threading
import time

import pytest


def _wait(runner, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runner.status()["status"] in ("done", "error"):
            return
        time.sleep(0.05)
    raise TimeoutError("runner still running")


def _fake_morning(config, basket, book=None, **kw):
    from types import SimpleNamespace
    return SimpleNamespace(basket=basket, day="2026-11-12")


def _fake_evening(config, basket, book=None, **kw):
    from types import SimpleNamespace
    return SimpleNamespace(basket=basket, day="2026-11-12")


def test_run_morning(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    called = {}

    def morning(config, basket, book=None, **kw):
        called.update(config=config, basket=basket)
        return _fake_morning(config, basket, book, **kw)

    monkeypatch.setattr("tradingagents.daily.morning", morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner()
    config = {"results_dir": str(tmp_path)}
    result = runner.start("morning", config, "VN30")
    assert result["status"] == "started"
    _wait(runner)
    s = runner.status()
    assert s["status"] == "done" and s["command"] == "morning"
    assert called["basket"] == "VN30"


def test_run_evening(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    called = {}

    def evening(config, basket, book=None, **kw):
        called.update(basket=basket)
        return _fake_evening(config, basket, book, **kw)

    monkeypatch.setattr("tradingagents.daily.evening", evening)
    monkeypatch.setattr("tradingagents.daily.evening_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner()
    runner.start("evening", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    assert runner.status()["status"] == "done"
    assert called["basket"] == "VN30"


def test_run_collect(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", lambda basket: [{"symbol": "HDB"}])
    monkeypatch.setattr("tradingagents.rank.held_codes", lambda book: [])
    monkeypatch.setattr("tradingagents.collect.run", lambda config, symbols, **kw: None)
    runner = CommandRunner()
    runner.start("collect", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    assert runner.status()["status"] == "done"


def test_run_invalid_command(tmp_path):
    from tradingagents.ui.runner import CommandRunner

    runner = CommandRunner()
    with pytest.raises(ValueError, match="unknown"):
        runner.start("rank", {"results_dir": str(tmp_path)}, "VN30")


def test_run_conflict(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    gate = threading.Event()

    def blocking_morning(config, basket, book=None, **kw):
        gate.wait(5)
        return _fake_morning(config, basket, book)

    monkeypatch.setattr("tradingagents.daily.morning", blocking_morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    time.sleep(0.1)
    with pytest.raises(RuntimeError, match="already running"):
        runner.start("evening", {"results_dir": str(tmp_path)}, "VN30")
    gate.set()
    _wait(runner)


def test_run_command_error(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    def boom(config, basket, book=None, **kw):
        raise RuntimeError("boom")

    monkeypatch.setattr("tradingagents.daily.morning", boom)
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    s = runner.status()
    assert s["status"] == "error" and "boom" in s["error"]


def test_status_names_the_ticker(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setattr("cli.run.run_analysis", lambda **kw: None)
    monkeypatch.setattr("tradingagents.daily.morning", _fake_morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner()
    config = {"results_dir": str(tmp_path)}
    runner.start("research", config, "VN30", ticker="HPG")
    _wait(runner)
    assert runner.status()["ticker"] == "HPG"
    runner.start("morning", config, "VN30")
    _wait(runner)
    assert runner.status()["ticker"] is None


# -- Task 1 (Project F): log capture and portfolio --


def test_morning_captures_log(monkeypatch):
    """morning() output appears in runner.log()."""
    from tradingagents.ui.runner import CommandRunner

    def fake_morning(config, basket, book, **kw):
        print("loading world markets")
        print("done")
        return _fake_morning(config, basket, book)

    monkeypatch.setattr("tradingagents.daily.morning", fake_morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: "fake-book")
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {}, "VN30")
    _wait(r)
    log = r.log()
    assert log["total"] >= 2
    assert any("loading world markets" in line["text"] for line in log["lines"])


def test_log_when_idle():
    from tradingagents.ui.runner import CommandRunner

    r = CommandRunner()
    assert r.log() == {"lines": [], "total": 0}


def test_command_error_in_log(monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    def exploding(*a, **kw):
        print("starting")
        raise RuntimeError("boom")

    monkeypatch.setattr("tradingagents.daily.morning", exploding)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: "fake-book")
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {}, "VN30")
    _wait(r)
    assert r.status()["status"] == "error"
    assert r.log()["total"] >= 1


def test_log_since():
    from tradingagents.ui.runner import CommandRunner

    r = CommandRunner()
    for text in ("a", "b", "c"):
        r._append(text)
    result = r.log(since=1)
    assert [line["text"] for line in result["lines"]] == ["b", "c"] and result["total"] == 3


def test_log_buffer_capped():
    from tradingagents.ui.runner import CommandRunner

    r = CommandRunner()
    for i in range(600):
        r._append(f"line {i}")
    assert len(r._log_lines) == 500
    assert r._log_lines[0]["text"] == "line 100" and r.log()["total"] == 600


# -- Task 4 (Project F): report field in status --


def test_runner_reports_new_file(monkeypatch, tmp_path):
    from tradingagents.ui.runner import CommandRunner

    d = tmp_path / "final_reports"
    d.mkdir()

    def fake_morning(config, basket, book, **kw):
        (d / "DAILY-VN30-morning_2026-11-12_09-00-00.md").write_text("# test")
        return _fake_morning(config, basket, book)

    monkeypatch.setattr("tradingagents.daily.morning", fake_morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: None)
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {"final_reports_dir": str(d)}, "VN30")
    _wait(r)
    assert r.status()["report"] == "DAILY-VN30-morning_2026-11-12_09-00-00.md"


def test_runner_no_report_when_none_created(monkeypatch, tmp_path):
    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket, book=None, **kw: _fake_morning(config, basket, book))
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    r = CommandRunner()
    r.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(r)
    assert r.status()["report"] is None


def test_evening_goes_on_without_the_account_when_tcbs_times_out(tmp_path, monkeypatch):
    from tradingagents.dataflows.errors import VendorUnavailableError
    from tradingagents.ui.runner import CommandRunner

    got = {}

    def evening(config, basket, book=None, **kw):
        got["book"] = book
        return _fake_evening(config, basket, book, **kw)

    def down():
        raise VendorUnavailableError("TCBS request failed: ReadTimeout")

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", down)
    monkeypatch.setattr("tradingagents.daily.evening", evening)
    monkeypatch.setattr("tradingagents.daily.evening_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner(portfolio="tcbs")
    runner.start("evening", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    assert runner.status()["status"] == "done" and got["book"] is None
    assert any("ReadTimeout" in line["text"] for line in runner.log()["lines"])


# -- progress, history and the failures a command can end in --

CONFIG = {"max_debate_rounds": 1, "max_risk_discuss_rounds": 1}


def _collect(monkeypatch, tmp_path, run, symbols=("VNM",)):
    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", lambda basket: [{"symbol": s} for s in symbols])
    monkeypatch.setattr("tradingagents.rank.held_codes", lambda book: [])
    monkeypatch.setattr("tradingagents.collect.run", run)
    runner = CommandRunner()
    runner.start("collect", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    return runner


def _research(monkeypatch, tmp_path, run_analysis, saves=True):
    """``saves``: a run that ends well leaves its report, as the graph does."""
    from tradingagents.ui.runner import CommandRunner

    folder = tmp_path / "final_reports"
    folder.mkdir()

    def run(**kw):
        run_analysis(**kw)
        if saves:
            (folder / f"{kw['flags']['ticker']}_2026-11-12_10-00-00.md").write_text("# report")

    monkeypatch.setattr("cli.run.run_analysis", run)
    runner = CommandRunner()
    runner.start("research", {"results_dir": str(tmp_path), "final_reports_dir": str(folder)}, "VN30", ticker="HPG.VN")
    _wait(runner)
    return runner


def test_typer_exit_is_an_error_with_the_log(tmp_path, monkeypatch):
    import typer

    def run_analysis(**kw):
        print("No terminal to answer the setup questions. Set:")
        print("  OPENAI_API_KEY")
        raise typer.Exit(code=1)

    s = _research(monkeypatch, tmp_path, run_analysis).status()
    assert s["status"] == "error"
    assert "No terminal" in s["error"] and "OPENAI_API_KEY" in s["error"] and "Bắt đầu" not in s["error"]
    assert s["progress"]["started"] is False and s["progress"]["failed"] is None


def test_system_exit_does_not_leave_it_running(tmp_path, monkeypatch):
    def run_analysis(**kw):
        print("the key is missing")
        raise SystemExit(2)

    s = _research(monkeypatch, tmp_path, run_analysis).status()
    assert s["status"] == "error" and s["error"] == "the key is missing" and s["ended"]


def test_system_exit_keeps_its_message(tmp_path, monkeypatch):
    def run_analysis(**kw):
        print("noise")
        raise SystemExit("no such ticker")

    assert _research(monkeypatch, tmp_path, run_analysis).status()["error"] == "no such ticker"


def test_an_unfinished_last_line_is_the_error(tmp_path, monkeypatch):
    import sys

    def run_analysis(**kw):
        sys.stdout.write("cut off mid-line")
        raise SystemExit(1)

    runner = _research(monkeypatch, tmp_path, run_analysis)
    assert runner.status()["error"] == "cut off mid-line"
    assert [line["text"] for line in runner.log()["lines"]].count("cut off mid-line") == 1


@pytest.mark.parametrize("command", ["research", "collect"])
def test_a_broken_progress_is_logged_and_the_command_goes_on(tmp_path, monkeypatch, command):
    from tradingagents.ui import progress

    def broken(*a, **kw):
        raise KeyError("bad state")

    after = []
    if command == "research":
        monkeypatch.setattr(progress.AgentProgress, "feed", broken)

        def run_analysis(on_state, **kw):
            on_state({}, CONFIG)
            after.append(True)

        runner = _research(monkeypatch, tmp_path, run_analysis)
    else:
        monkeypatch.setattr(progress.CollectProgress, "say", broken)

        def run(config, symbols, progress=None, **kw):
            progress("VNM (1/1)")
            after.append(True)

        runner = _collect(monkeypatch, tmp_path, run)
    assert after and runner.status()["status"] == "done"
    assert any("bad state" in line["text"] for line in runner.log()["lines"])


def test_collect_stopped_is_an_error(tmp_path, monkeypatch):
    from types import SimpleNamespace

    def run(config, symbols, progress=None, **kw):
        progress("VNM (1/1)")
        return SimpleNamespace(stopped="VNM: 806003")

    runner = _collect(monkeypatch, tmp_path, run)
    s = runner.status()
    assert s["status"] == "error" and s["error"] == "TCBS từ chối ở VNM. Chạy lại để tải tiếp."
    assert s["progress"]["stopped"] == "VNM: 806003" and s["progress"]["done"] == 0
    assert any("806003" in line["text"] for line in runner.log()["lines"])


def test_collect_without_symbols_is_an_error(tmp_path, monkeypatch):
    runner = _collect(monkeypatch, tmp_path, lambda *a, **kw: None, symbols=())
    assert runner.status()["error"] == "Không đọc được danh sách mã của rổ."


def test_collect_says_why_the_basket_could_not_be_read(tmp_path, monkeypatch):
    from tradingagents.dataflows.errors import VendorUnavailableError
    from tradingagents.ui.runner import CommandRunner

    def down(basket):
        raise VendorUnavailableError("TCBS request failed: ReadTimeout")

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", down)
    runner = CommandRunner()
    runner.start("collect", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    assert runner.status()["error"] == "Không đọc được danh sách mã của rổ: TCBS request failed: ReadTimeout"


def test_log_since_after_the_buffer_wrapped(tmp_path, monkeypatch):
    def run(config, symbols, **kw):
        for i in range(600):
            print(f"line {i}")

    runner = _collect(monkeypatch, tmp_path, run)
    total = runner.log()["total"]
    assert total > 600 and len(runner.log()["lines"]) == 500
    tail = runner.log(total - 2)["lines"]
    assert len(tail) == 2 and tail[-1]["text"] == "line 599" and tail[-1]["note"] is False
    assert re.fullmatch(r"\d\d:\d\d", tail[-1]["at"])
    assert runner.log(total)["lines"] == []


def test_agent_text_is_redacted(tmp_path, monkeypatch):
    from tradingagents.settings_store import SETTINGS

    name = next(n for n, s in SETTINGS.items() if s.secret)
    secret = "sk-test-0123456789abcdef"
    monkeypatch.setenv(name, secret)

    def run_analysis(on_state, **kw):
        on_state({"market_report": f"key {secret}"}, CONFIG)

    runner = _research(monkeypatch, tmp_path, run_analysis)
    assert secret not in str(runner.status(texts=True))
    assert "turns" not in runner.status()["progress"]["agents"][0]
    assert any(line["note"] and line["text"] == "Bắt đầu phân tích HPG" for line in runner.log()["lines"])


def test_run_ids_grow(tmp_path, monkeypatch):
    def run_analysis(on_state, **kw):
        on_state({"final_trade_decision": "Rating: Buy"}, CONFIG)

    runner = _research(monkeypatch, tmp_path, run_analysis)
    first = runner.status()
    runner.start("research", {"final_reports_dir": str(tmp_path / "final_reports")}, "VN30", ticker="FPT.VN")
    _wait(runner)
    second = runner.status()
    assert second["id"] > first["id"] and second["elapsed_s"] >= 0 and second["began"] <= second["ended"]
    assert [(h["id"], h["ticker"], h["status"], h["rating"]) for h in runner.history] == [
        (first["id"], "HPG.VN", "done", "Buy"), (second["id"], "FPT.VN", "done", "Buy")]
    assert set(runner.history[0]) == {"id", "command", "ticker", "began", "ended", "status", "error", "report", "rating"}


NOT_SAVED = "Đã có kết luận nhưng không lưu được báo cáo"


def test_an_analysis_without_a_saved_report_is_an_error(tmp_path, monkeypatch):
    import os

    def run_analysis(on_state, **kw):
        folder = tmp_path / "final_reports"
        (folder / "FPT.VN_2026-11-12_10-00-00.md").write_text("another listing's")
        (folder / "HPG.VN_2026-11-01_10-00-00.md").write_text("an earlier run's")
        os.utime(folder / "HPG.VN_2026-11-01_10-00-00.md", (1, 1))
        on_state({"final_trade_decision": "Rating: Buy"}, CONFIG)

    s = _research(monkeypatch, tmp_path, run_analysis, saves=False).status()
    assert (s["status"], s["error"], s["report"]) == ("error", NOT_SAVED, None)
    assert s["progress"]["rating"] == "Buy" and s["progress"]["failed"] is None


def test_an_analysis_whose_decision_cannot_be_read_is_done_with_its_own_report(tmp_path, monkeypatch):
    def run_analysis(on_state, **kw):
        on_state({"final_trade_decision": "no rating here"}, CONFIG)

    runner = _research(monkeypatch, tmp_path, run_analysis)
    s = runner.status()
    assert (s["status"], s["report"]) == ("done", "HPG.VN_2026-11-12_10-00-00.md")
    assert runner.history[0]["rating"] is None


def test_a_report_folder_under_the_home_is_found(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "final").mkdir()
    (tmp_path / "final" / "HPG.VN_2026-11-12_10-00-00.md").write_text("# report")
    assert CommandRunner()._find_report({"final_reports_dir": "~/final"}, 0) == "HPG.VN_2026-11-12_10-00-00.md"


def test_a_report_saved_as_the_run_starts_is_found(tmp_path):
    import os

    from tradingagents.ui.runner import CommandRunner

    report = tmp_path / "VN30_2026-11-12.md"
    report.write_text("# report")
    config = {"final_reports_dir": str(tmp_path)}
    os.utime(report, (999.995, 999.995))        # Linux stamps files from a clock some ms behind time.time()
    assert CommandRunner()._find_report(config, 1000.0) == report.name
    os.utime(report, (999, 999))
    assert CommandRunner()._find_report(config, 1000.0) is None


def test_a_routine_without_the_account_says_so_in_the_compact_log(monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    def down():
        raise RuntimeError("806003")

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", down)
    runner = CommandRunner(portfolio="tcbs")
    assert runner._load_book() is None
    line = runner.log()["lines"][-1]
    assert line["note"] is True and line["text"].startswith("⚠ Không đọc được tài khoản TCBS")


def test_a_collection_names_the_listings_it_could_not_store(tmp_path, monkeypatch):
    from tradingagents.collect import Result

    def run(config, symbols, progress=None, **kw):
        progress("VNM (4/4)")
        return Result(symbols=4, statuses={"ok": ["FPT"], "already": ["VCB"], "mismatch": ["HPG"], "no_bars": ["VNM"]})

    runner = _collect(monkeypatch, tmp_path, run)
    s = runner.status()
    assert s["status"] == "done" and s["progress"]["missing"] == ["HPG", "VNM"]
    last = runner.log()["lines"][-1]
    assert (last["text"], last["note"]) == ("Chưa lưu được đủ: HPG, VNM. Chạy lại trong hôm nay.", True)


def test_an_earlier_runs_heartbeat_stops_when_a_newer_run_starts(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    def beating():
        return [t for t in threading.enumerate() if "_heartbeat" in t.name and t not in before]

    before = threading.enumerate()
    gate = threading.Event()
    monkeypatch.setattr(CommandRunner._heartbeat, "__defaults__", (0.3,))
    runner = _collect(monkeypatch, tmp_path, lambda *a, **kw: None)
    monkeypatch.setattr("tradingagents.collect.run", lambda *a, **kw: gate.wait(10) and None)
    runner.start("collect", {"results_dir": str(tmp_path)}, "VN30")
    try:
        assert len(beating()) == 2
        deadline = time.monotonic() + 3
        while len(beating()) > 1 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert len(beating()) == 1 and runner.status()["status"] == "running"
    finally:
        gate.set()
        _wait(runner)
