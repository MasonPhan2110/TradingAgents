"""Cross-routine missing-flow checks for t420 (AC-46)."""

import sqlite3

import pytest

from tests.money_flow_fakes import make_market_db
from tests.test_daily import _evening, _plan
from tests.test_evening_flow_criteria import DAY, LATER, _collected, _config, _db, _latest
from tests.test_rank import ROWS, _book, ranked  # noqa: F401 — the fixture
from tests.test_rank_flow_criteria import AS_OF, DAYS, HELD, _cio_prompt, _run
from tradingagents import daily, money_flow, rank


@pytest.mark.unit
def test_rank_prompt_keeps_running_with_missing_flow():
    row = {"symbol": "FPT", "combined": 0.5}
    prompt = rank.card_prompt(row, "", "", "", "2026-11-04", "", "")
    assert money_flow.MISSING_ONE in prompt


@pytest.mark.unit
def test_evening_renderer_keeps_running_without_flow_source():
    assert "Chạy `tradingagents collect`" in daily.flow_markdown({"day": "2026-11-04"})


@pytest.mark.unit
@pytest.mark.parametrize("damage", ["locked", "table_absent", "unexpected_value"])
def test_a_ranking_over_a_failing_store_completes_as_without_flow(ranked, damage):  # noqa: F811
    db = make_market_db(ranked.config, symbols=[*(r["symbol"] for r in ROWS), HELD], days=DAYS)
    conn = sqlite3.connect(db)
    if damage == "table_absent":
        for table in ("flow_15m", "flow_ratio_1d", "day_summary"):
            conn.execute(f"DROP TABLE {table}")
    elif damage == "unexpected_value":
        for column in ("buy_volume", "sell_volume"):
            conn.execute(f"UPDATE flow_15m SET {column} = x'00ff'")
        conn.execute("UPDATE flow_ratio_1d SET buy_ratio = x'00ff'")
        conn.execute("UPDATE day_summary SET close = 'x', foreign_buy = x'00ff', foreign_sell = 'x', "
                     "foreign_room = 'x'")
    conn.commit()
    if damage == "locked":
        conn.execute("PRAGMA locking_mode=EXCLUSIVE")
        conn.execute("BEGIN EXCLUSIVE")
    try:
        result = _run(ranked)
    finally:
        conn.close()

    assert result.as_of == AS_OF and result.decision is not None
    assert _cio_prompt(ranked).count(money_flow.MISSING_ALL) == 1


@pytest.mark.unit
@pytest.mark.parametrize("value", ["x'00ff'", "'x'", "9e999"])
def test_an_evening_over_unexpected_stored_values_finishes_and_renders(tmp_path, monkeypatch, value):
    monkeypatch.setattr(rank, "hanoi_now", lambda: LATER)
    config = _config(tmp_path)
    _plan(config)
    conn = _db(config)
    _collected(conn, "HDB", 2_000_000, 1_000_000)
    _latest(conn, "TCB")
    conn.execute(f"UPDATE day_summary SET close = {value}, foreign_buy = {value}, foreign_sell = {value}")
    conn.execute(f"UPDATE stream_latest SET price = {value}, buy_total = {value}, foreign_buy = {value}")
    conn.commit()
    conn.close()

    result = _evening(config, DAY, book=_book(10_000_000, TCB=433), prices={"HDB": 21_800, "TCB": 21_400})

    assert daily.evening_parts(result)[0][2][1][2]
    assert daily.read_day(config, "VN30", DAY)["evening"]["orders"]
