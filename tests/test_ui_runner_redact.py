"""The UI runner never lets a secret env value into its log or status (t329)."""
from __future__ import annotations

import logging
import sys
import time

_KEY = "sk-test-ABCDEFGH12345678"
_TOK = "tcbs-token-ZYXWVUTS8765"


def _wait(runner, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runner.status()["status"] in ("done", "error"):
            return
        time.sleep(0.05)
    raise TimeoutError("runner still running")


def _texts(runner):
    return [line["text"] for line in runner.log()["lines"]]


def _run(monkeypatch, tmp_path, body, portfolio=None):
    from types import SimpleNamespace

    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setenv("OPENAI_API_KEY", _KEY)
    monkeypatch.setenv("TCBS_TOKEN", _TOK)

    def morning(config, basket, book=None, **kw):
        body()
        return SimpleNamespace(basket=basket, day="2026-11-12")

    monkeypatch.setattr("tradingagents.daily.morning", morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner(portfolio=portfolio)
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    return runner


def _text(runner):
    return "\n".join(_texts(runner))


def test_stdout_secret_masked(tmp_path, monkeypatch):
    r = _run(monkeypatch, tmp_path, lambda: print(f"url?key={_KEY} ok"))
    assert _KEY not in _text(r)
    assert "url?key=" in _text(r)


def test_stderr_and_split_writes_masked(tmp_path, monkeypatch):
    def body():
        print(f"err {_KEY}", file=sys.stderr)
        sys.stdout.write(_KEY[:10])
        sys.stdout.write(_KEY[10:] + " end\n")

    r = _run(monkeypatch, tmp_path, body)
    assert _KEY not in _text(r)
    assert _text(r).count("end") == 1


def test_trailing_line_masked(tmp_path, monkeypatch):
    r = _run(monkeypatch, tmp_path, lambda: sys.stdout.write(f"tail {_KEY}"))
    assert _KEY not in _text(r)
    assert "tail" in _text(r)


def test_logging_record_masked(tmp_path, monkeypatch):
    r = _run(monkeypatch, tmp_path, lambda: logging.getLogger("x").info("GET %s", _KEY))
    assert _KEY not in _text(r)
    assert "x: GET" in _text(r)


def test_exception_error_and_traceback_masked(tmp_path, monkeypatch):
    def body():
        raise RuntimeError(f"boom {_KEY}")

    r = _run(monkeypatch, tmp_path, body)
    s = r.status()
    assert s["status"] == "error"
    assert _KEY not in s["error"] and "boom" in s["error"]
    assert _KEY not in _text(r)


def test_tcbs_portfolio_error_masked(tmp_path, monkeypatch):
    def bad():
        raise RuntimeError(f"auth {_TOK}")

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", bad)
    r = _run(monkeypatch, tmp_path, lambda: None, portfolio="tcbs")
    # morning is faked and never calls _load_book; call it directly
    r._load_book()
    assert _TOK not in _text(r)
    assert "Không đọc được tài khoản TCBS" in _text(r)


def test_lines_without_secret_unchanged(tmp_path, monkeypatch):
    r = _run(monkeypatch, tmp_path, lambda: print("hello \x1b[31mred\x1b[0m  "))
    lines = _texts(r)
    assert "hello red" in lines
    assert "▶ Bắt đầu morning…" in lines


def _m(v):
    from tradingagents.settings_store import mask
    return mask(v)


def test_ac14_mask_in_stdout_line(tmp_path, monkeypatch):
    r = _run(monkeypatch, tmp_path, lambda: print(f"url?key={_KEY} ok"))
    lines = _texts(r)
    assert not any(_KEY in ln for ln in lines)
    assert f"url?key={_m(_KEY)} ok" in lines


def test_ac15_mask_in_stderr_and_split(tmp_path, monkeypatch):
    def body():
        print(f"err {_KEY}", file=sys.stderr)
        sys.stdout.write("a " + _KEY[:5])
        sys.stdout.write(_KEY[5:12])
        sys.stdout.write(_KEY[12:] + " z\n")

    lines = _texts(_run(monkeypatch, tmp_path, body))
    assert f"err {_m(_KEY)}" in lines
    assert f"a {_m(_KEY)} z" in lines
    assert not any(_KEY in ln for ln in lines)


def test_ac16_mask_in_trailing_line(tmp_path, monkeypatch):
    lines = _texts(_run(monkeypatch, tmp_path, lambda: sys.stdout.write(f"tail {_KEY}")))
    assert f"tail {_m(_KEY)}" in lines


def test_ac17_mask_in_logging_record(tmp_path, monkeypatch):
    lines = _texts(_run(monkeypatch, tmp_path,
                        lambda: logging.getLogger("vendor").warning("GET https://x/?k=%s", _KEY)))
    assert f"vendor: GET https://x/?k={_m(_KEY)}" in lines


def test_ac18_error_has_mask_and_no_traceback_leak(tmp_path, monkeypatch):
    def body():
        raise RuntimeError(f"boom {_KEY}")

    r = _run(monkeypatch, tmp_path, body)
    s = r.status()
    assert s["status"] == "error"
    assert _KEY not in s["error"] and _m(_KEY) in s["error"]
    assert not any(_KEY in ln for ln in _texts(r))
    assert any("Traceback" in ln for ln in _texts(r))


def test_ac19_tcbs_mask(tmp_path, monkeypatch):
    def bad():
        raise RuntimeError(f"auth {_TOK}")

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", bad)
    r = _run(monkeypatch, tmp_path, lambda: None, portfolio="tcbs")
    r._load_book()
    lines = [ln for ln in _texts(r) if "Không đọc được tài khoản TCBS" in ln]
    assert lines and _m(_TOK) in lines[-1]
    assert not any(_TOK in ln for ln in _texts(r))


ACCOUNTS = ("0001L00001", "105C123456", "123456789012")


def test_account_numbers_are_masked_in_the_log_and_the_errors(tmp_path, monkeypatch):
    message = "TCBS 806003 for " + " ".join(ACCOUNTS)

    def bad():
        raise RuntimeError(message)

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", bad)

    def body():
        print(message)
        r._load_book()
        bad()

    from tradingagents.ui.runner import CommandRunner

    r = CommandRunner(portfolio="tcbs")
    monkeypatch.setattr("tradingagents.daily.morning", lambda *a, **kw: body())
    r.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(r)
    assert r.status()["error"] == "TCBS 806003 for *** *** ***" == r.history[0]["error"]
    assert "chạy tiếp không có tài khoản: TCBS 806003 for ***" in _text(r)
    assert not any(a in _text(r) for a in ACCOUNTS)


def test_the_words_a_collection_stopped_on_carry_no_account_number():
    from types import SimpleNamespace

    from tradingagents.ui.progress import CollectProgress

    p = CollectProgress(None, lambda text: None)
    p.finish(SimpleNamespace(stopped="HPG: refused for 105C123456"))
    assert p.view()["stopped"] == "HPG: refused for ***"


def test_an_agents_text_keeps_its_long_numbers():
    from datetime import datetime

    from tradingagents.ui.progress import AgentProgress

    p = AgentProgress(datetime.now, lambda text: None)
    p.feed({"market_report": "market cap 12345678901"}, {})
    assert p.view()["agents"][0]["turns"] == ["market cap 12345678901"]
