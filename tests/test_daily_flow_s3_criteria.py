"""Acceptance checks of the money flow in the holdings review: morning, evening and scan --review,
over a scratch market.db, with fake models."""

import sqlite3
from datetime import datetime

import pytest

from tests.money_flow_fakes import make_market_db
from tests.test_daily import _closes, _metrics, _plan, _world
from tests.test_rank import FakeLLM, _book
from tests.test_scan import _q, _watch
from tradingagents import daily, money_flow, rank, scan

DURING = datetime(2026, 11, 4, 9, 50, tzinfo=rank.HANOI)
AFTER = datetime(2026, 11, 4, 16, 0, tzinfo=rank.HANOI)


def _config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


def _llm():
    def respond(prompt, schema):
        if schema is daily.HoldingsReview:
            return daily.HoldingsReview(summary="s", positions=[])
        return schema(alerts=[]) if schema is daily.NewsAlerts else ""

    return FakeLLM(respond)


def _review_prompt(llm):
    [prompt] = [p for p in llm.prompts if p.startswith("You manage a Vietnamese investor's holdings")]
    return prompt


def _bars(code, day):
    return _closes([1700], start="2026-11-04")


def _run_morning(config, book):
    llm = _llm()
    daily.morning(config, "VN30", book, today="2026-11-04", news=False, llm=llm, index_bars=_bars,
                  price={"HDB": 21_800, "TCB": 21_400}.get, world_closes=_world, metrics=_metrics)
    return _review_prompt(llm)


def _run_evening(config, book):
    llm = _llm()
    daily.evening(config, "VN30", book, today="2026-11-04", llm=llm, index_bars=_bars,
                  price={"HDB": 21_800, "TCB": 21_400}.get, rows=[{"symbol": "HDB", "above_ma50": 0.1}],
                  metrics=_metrics)
    return _review_prompt(llm)


def _run_scan(config, book, monkeypatch, now):
    _w, bars = _watch(config, monkeypatch, now=now)
    llm = _llm()
    scan.run(config, "VN30", book, review=True, llm=llm, table=lambda: {"TCB": _q(21_400), "HDB": _q(21_800)},
             index_bars=lambda c, t: bars, metrics=_metrics, fetch_news=lambda *a: "")
    return _review_prompt(llm)


def _block(prompt, symbol):
    return prompt.split(f"**{symbol}**:")[1].split("\n**")[0].split("\nRules:")[0]


@pytest.mark.unit
@pytest.mark.parametrize(("path", "now", "latest"), [
    ("morning", DURING, "2026-11-03"), ("morning", AFTER, "2026-11-03"),
    ("evening", DURING, "2026-11-03"), ("evening", AFTER, "2026-11-04"),
    ("scan", DURING, "2026-11-03"),
])
def test_each_holding_s_block_has_its_flow_up_to_the_run_s_day(tmp_path, monkeypatch, path, now, latest):
    config = _config(tmp_path)
    _plan(config, as_of="2026-11-03")
    make_market_db(config, symbols=("TCB", "HDB"))
    monkeypatch.setattr(rank, "hanoi_now", lambda: now)
    book = _book(1_000_000, TCB=100, HDB=10)
    if path == "scan":
        prompt = _run_scan(config, book, monkeypatch, now)
    else:
        prompt = {"morning": _run_morning, "evening": _run_evening}[path](config, book)
    for symbol in ("TCB", "HDB"):
        assert f"- Money flow:\nLatest session {latest}:" in _block(prompt, symbol)
    assert "2026-11-05" not in prompt
    assert f"- {money_flow.NOTE}\n" in prompt.split("\nRules:\n")[1]
    assert money_flow.MISSING_ONE not in prompt and money_flow.MISSING_ALL not in prompt


@pytest.mark.unit
def test_scan_review_after_the_close_includes_the_day(tmp_path, monkeypatch):
    config = _config(tmp_path)
    make_market_db(config, symbols=("TCB",))
    prompt = _run_scan(config, _book(1_000_000, TCB=100), monkeypatch, AFTER)
    assert "Latest session 2026-11-04:" in _block(prompt, "TCB") and "2026-11-05" not in prompt


@pytest.mark.unit
def test_only_the_holding_without_data_says_so(tmp_path, monkeypatch):
    config = _config(tmp_path)
    _plan(config, as_of="2026-11-03")
    make_market_db(config, symbols=("TCB",))
    monkeypatch.setattr(rank, "hanoi_now", lambda: DURING)
    prompt = _run_morning(config, _book(1_000_000, TCB=100, HDB=10))
    assert money_flow.MISSING_ONE in _block(prompt, "HDB")
    assert money_flow.MISSING_ONE not in _block(prompt, "TCB")
    assert prompt.count(money_flow.MISSING_ONE) == 1 and money_flow.MISSING_ALL not in prompt


@pytest.mark.unit
@pytest.mark.parametrize("path", ["morning", "evening", "scan"])
def test_with_no_flow_data_the_prompt_gains_exactly_one_line(tmp_path, monkeypatch, path):
    config = _config(tmp_path)
    _plan(config, as_of="2026-11-03")
    monkeypatch.setattr(rank, "hanoi_now", lambda: DURING)
    book = _book(1_000_000, TCB=100, HDB=10)
    if path == "scan":
        prompt = _run_scan(config, book, monkeypatch, DURING)
    else:
        prompt = {"morning": _run_morning, "evening": _run_evening}[path](config, book)
    # Today's prompt goes straight from the position-size rule to the earlier-analysis rule.
    assert f"account's whole risk.\n- {money_flow.MISSING_ALL}\n- An earlier analysis" in prompt
    assert "Money flow:" not in prompt and money_flow.MISSING_ONE not in prompt


@pytest.mark.unit
@pytest.mark.parametrize("damage", ["locked", "damaged", "table_absent", "unexpected_value"])
@pytest.mark.parametrize("path", ["morning", "evening", "scan"])
def test_a_failing_store_never_stops_the_review(tmp_path, monkeypatch, path, damage):
    config = _config(tmp_path)
    _plan(config, as_of="2026-11-03")
    db = make_market_db(config, symbols=("TCB",))
    lock = None
    if damage == "damaged":
        db.write_bytes(b"not a database")
    else:
        conn = sqlite3.connect(db)
        if damage == "table_absent":
            for table in ("flow_15m", "flow_ratio_1d", "day_summary"):
                conn.execute(f"DROP TABLE {table}")
        elif damage == "unexpected_value":
            conn.execute("UPDATE flow_15m SET buy_volume = 'x'")
        conn.commit()
        conn.close()
        if damage == "locked":
            lock = sqlite3.connect(db)
            lock.execute("PRAGMA locking_mode=EXCLUSIVE")
            lock.execute("BEGIN EXCLUSIVE")
    monkeypatch.setattr(rank, "hanoi_now", lambda: DURING)
    book = _book(1_000_000, TCB=100)
    try:
        if path == "scan":
            prompt = _run_scan(config, book, monkeypatch, DURING)
        else:
            prompt = {"morning": _run_morning, "evening": _run_evening}[path](config, book)
    finally:
        if lock is not None:
            lock.close()
    assert "**TCB**:" in prompt and money_flow.MISSING_ALL in prompt
