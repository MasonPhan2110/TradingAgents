"""The results screen's prices, wording and background run, on made-up records and closes."""

import json
import sqlite3
import threading
from datetime import datetime

import pandas as pd
import pytest

from tradingagents import collect, daily, rank
from tradingagents.ui import results

pytestmark = pytest.mark.unit

AS_OF = "2026-10-05"                                                    # a Monday
DAYS = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-10-06", periods=40)]
CODES = ("HDB", "HPG", "VIC")
DONE = datetime(2026, 11, 30, 16, 0, tzinfo=rank.HANOI)                 # DAYS[39], after the close


def _at(day, clock="16:00"):
    return datetime.fromisoformat(f"{day}T{clock}:00+07:00")


def _fetch(closes=None, fail=()):
    """Daily bars in thousand VND, AS_OF and DAYS; 20.0 unless ``closes`` gives the listing's."""
    def fetch(code, start, end):
        if code in fail:
            raise ConnectionError(f"{code} refused")
        values = (closes or {}).get(code) or [20.0] * 41
        frame = pd.DataFrame({"Date": pd.to_datetime([AS_OF, *DAYS][:len(values)]), "Close": values})
        return frame[frame["Date"] <= end]
    return fetch


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path / "logs"), "market_db_path": str(tmp_path / "market.db"),
            "memory_log_path": str(tmp_path / "memory" / "log.md")}


def _ranking(config, as_of=AS_OF, time="100000", picks=(("HDB", 60), ("HPG", 40)), **more):
    folder = rank.rankings_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"VN30_{as_of}_{time}.json"
    path.write_text(json.dumps({"as_of": as_of, "basket": list(CODES), "picks": [
        {"rank": i, "symbol": s, "weight_pct": w, "buy_on": 0, "stop": "10.000"} for i, (s, w) in enumerate(picks, 1)],
        **more}), encoding="utf-8")
    return path


STANCE = {"stance": "defensive", "exposure_pct": 50, "reduce_if": "x", "rationale": "r", "tranches": [
    {"pct": 20, "trigger": "t", "rule": {"index": "VNINDEX", "direction": "above", "level": 1800}}]}


def _journal(config, day, part="evening", written=None, breadth=None, **positions):
    daily.update_top(config, "VN30", day, part, lambda _old: {
        "written_at": written or f"{day}T15:30:00+07:00", "breadth": breadth or {"listings": 30, "above_ma50": .4, "foreign_net": None},
        "holdings_review": {"positions": [{"symbol": s, **p} for s, p in positions.items()]}})


def _memory(config, *entries):
    from pathlib import Path

    path = Path(config["memory_log_path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"[{d} | {t} | {r} | pending]\n\nDECISION:\nx\n\n<!-- ENTRY_END -->\n\n"
                            for d, t, r in entries), encoding="utf-8")


def _load(config, symbols=("HDB",), now=DONE, **kw):
    return results.load_prices(config, list(symbols), "2026-09-25", now, kw.pop("fetch", _fetch(**kw)), pace=0)


def _compute(config, now=DONE, index_bars=lambda code, day: None, **kw):
    return results.compute(config, "VN30", now, _fetch(**kw), index_bars, pace=0)


def _answers(out):
    return {q["id"]: q for q in out["questions"]}


# --- prices ---------------------------------------------------------------------------------------

@pytest.mark.parametrize(("clock", "last"), [("14:59", DAYS[38]), ("15:00", DAYS[39])])
def test_today_s_bar_is_a_close_only_from_15_00(config, clock, last):
    prices, missing = _load(config, now=_at(DAYS[39], clock))
    assert missing == []
    assert f"{prices.bars['HDB']['Date'].iloc[-1]:%Y-%m-%d}" == last == f"{prices.etf.index[-1]:%Y-%m-%d}"
    assert prices.bars["HDB"]["Close"].iloc[0] == 20_000 and prices.etf.iloc[0] == 20_000      # VND


def test_a_listing_that_cannot_be_read_is_named(config):
    prices, missing = _load(config, CODES, fail=["HPG"], closes={"VIC": [float("nan")] * 5})
    assert missing == ["HPG", "VIC"] and set(prices.bars) == {"HDB"}


def test_bars_without_a_close_are_dropped(config):
    prices, _ = _load(config, closes={"HDB": [20.0, float("nan"), 21.0], "E1VFVN30": [10.0, float("nan"), 11.0]})
    assert prices.bars["HDB"]["Close"].tolist() == [20_000, 21_000] and prices.etf.tolist() == [10_000, 11_000]


def test_without_the_etf_or_any_listing_nothing_is_measured(config):
    with pytest.raises(results.Unavailable, match="Không tải được giá ETF VN30."):
        _load(config, fail=["E1VFVN30"])
    with pytest.raises(results.Unavailable, match="Không tải được giá mã nào."):
        _load(config, CODES, fail=CODES)


def test_the_calls_are_spaced(config, monkeypatch):
    waits = []
    monkeypatch.setattr(results.time, "sleep", waits.append)
    results.load_prices(config, ["HDB", "HPG", "HDB"], "2026-09-25", DONE, _fetch())
    assert waits == [results.PACE_SECONDS] * 2                           # the ETF and two listings


def test_the_raw_close_is_the_tape_s_last_match_else_the_last_minute_bar(config):
    assert _load(config)[0].raw == {}                                    # no market.db, and none is made
    assert not collect.db_path(config).exists()
    conn = collect.connect(config)
    conn.executemany("INSERT INTO bars_1m (symbol, ts, day, close) VALUES (?, ?, ?, ?)", [
        ("HDB", f"{d} {t}", d, c) for d, t, c in ((DAYS[0], "09:15", 1.0), (DAYS[0], "14:45", 18_000.0),
                                                  (DAYS[1], "14:45", 21_000.0), (DAYS[1], "09:15", 2.0))])
    conn.executemany("INSERT INTO ticks (symbol, day, seq, price) VALUES (?, ?, ?, ?)", [
        ("HDB", DAYS[0], 10, 20_000.0), ("HDB", DAYS[0], 9, 19_000.0), ("HPG", DAYS[1], 1, 5.0)])
    conn.commit()
    conn.close()
    assert _load(config)[0].raw == {"HDB": {DAYS[0]: 20_000, DAYS[1]: 21_000}}   # DAYS[0]'s bars were restated


def test_the_raw_closes_are_read_by_key(config):
    conn = collect.connect(config)
    for query, args in ((results.TAPE_CLOSE, ("HDB", DAYS[0])), (results.BAR_CLOSE, ("HDB", DAYS[0], DAYS[0]))):
        plan = " ".join(row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + query, args))
        assert "SEARCH" in plan and "SCAN" not in plan and "TEMP B-TREE" not in plan
    conn.close()


# --- the five questions ------------------------------------------------------------------------------

def test_with_no_records_every_question_is_empty(config):
    out = _compute(config)
    assert [(q["id"], q["level"], q["value"], q["count"]) for q in out["questions"]] == [
        (i, "none", "—", n) for i, n in (("picks", "0 bản"), ("tranches", "0 bản"), ("stops", "0 lượt"),
                                         ("advice", "0 lượt"), ("ratings", "0 lượt"))]
    assert out["title"] == "Chưa có kết quả nào để biết AI đúng hay sai"
    assert out["sub"] == "Chưa có bản xếp hạng nào."
    assert (out["skipped"], out["missing"], out["upcoming"], out["closes_to"]) == ([], [], [], DAYS[39])
    assert not (results.path(config, "VN30")).exists()                   # compute writes nothing


def _full(config):
    _ranking(config, stance=STANCE, lesson="Giữ kỷ luật.")
    _journal(config, DAYS[0], HDB={"action": "sell", "stop": 21_000}, HPG={"action": "hold"})
    _journal(config, DAYS[1], HDB={"action": "sell"}, HPG={"action": "add"})
    _memory(config, (AS_OF, "HDB.VN", "Buy"), (AS_OF, "HPG.VN", "Sell"), (AS_OF, "NVDA", "Buy"))
    # HDB loses 10% on the 4th session and stays there; HPG gains 10%; the ETF does not move
    return {"HDB": [20.0] * 4 + [18.0] * 37, "HPG": [20.0] * 4 + [22.0] * 37}


def test_the_five_questions(config):
    out = _compute(config, closes=_full(config))
    json.dumps(out, allow_nan=False)
    assert (out["schema_version"], out["computed_at"]) == (1, "2026-11-30T16:00:00+07:00")
    # 60% of HDB at -10%, 40% of HPG at +10%
    assert out["picks"]["h20"] == {"mean": pytest.approx(-.02), "good": 0, "measured": 1, "windows": 1, "level": "few"}
    assert out["picks"]["rows"][0]["lesson"] == "Giữ kỷ luật."
    # half of it was in cash: 1% lost instead of 2%
    t = out["tranches"]
    assert (t["mean"], t["saved"], t["given_up"]) == (pytest.approx(.01), {"mean": pytest.approx(.01), "count": 1},
                                                      {"mean": None, "count": 0})
    assert t["rows"][0]["unchecked"] == ["1"]                            # no bars of the index: said, not a failure
    # the stop of 21,000 set on DAYS[0]'s evening is broken on DAYS[1], at 20,000
    s = out["stops"]
    assert [(b["day"], b["symbol"]) for b in s["rows"]] == [(DAYS[1], "HDB")]
    assert (s["mean"], s["good"], s["measured"], s["lower5"], s["measured5"]) == (pytest.approx(-.1), 1, 1, 1, 1)
    groups = {g["key"]: g for g in out["advice"]["groups"]}
    assert {k: (g["side"], g["count"], g["beat"], g["right"]) for k, g in groups.items()} == {
        "add": (1, 1, 1, 1), "hold": (0, 1, 1, None), "trim": (-1, 0, 0, None), "sell": (-1, 1, 0, 1)}
    assert {g["order"] for g in groups.values()} == {None}
    assert (out["advice"]["good"], out["advice"]["measured"], out["advice"]["mean"]) == (2, 2, pytest.approx(.1))
    ratings = {g["key"]: g for g in out["ratings"]["groups"]}
    assert (out["ratings"]["good"], out["ratings"]["measured"], out["ratings"]["mean"]) == (0, 2, pytest.approx(-.1))
    assert [ratings[k]["order"] for k in ("Buy", "Hold", "Sell")] == ["Phải cao nhất", "Chưa có lượt", "Ngược, cao hơn Buy"]
    assert {k: (q["answer"], q["value"], q["count"]) for k, q in _answers(out).items()} == {
        "picks": ("Kém 2,0 điểm % sau 20 phiên, 0/1 bản hơn.", "−2,0 điểm %", "1 bản, 1 đợt tách biệt"),
        "tranches": ("Đỡ lỗ khi các mã giảm giá.", "+1,0 điểm %", "1 bản, 1 đợt tách biệt"),
        "stops": ("Phần lớn các lần, giá còn giảm tiếp sau khi thủng.", "1/1 cắt đúng", "1 lần, sau 20 phiên"),
        "advice": ("Lời khuyên bán đúng 1/1 lượt, mua thêm đúng 1/1 lượt.", "2/2 đúng", "2 lượt mua, bán trong 3 lượt"),
        "ratings": ("Thứ tự bị ngược: mã Sell lại hơn mã Buy.", "0/2 đúng", "2 lượt mua, bán trong 2 lượt")}
    assert out["title"] == "Chưa đủ bằng chứng để biết AI có đáng tin không"
    assert out["sub"] == ("Cả 5 câu đã có số nhưng còn ít lượt đo. Chưa có lý do để tin kế hoạch hơn, hay kém hơn, "
                          "trước đây.")


def test_a_met_tranche_is_read_from_the_index_s_closes(config):
    closes = _full(config)
    asked = []

    def index_bars(code, day):
        asked.append((code, day))
        return pd.DataFrame({"Date": pd.to_datetime([AS_OF, *DAYS]), "Close": [1700.0] * 41})

    out = _compute(config, closes=closes, index_bars=index_bars)
    assert asked == [("VNINDEX", DAYS[39])] and out["tranches"]["rows"][0]["unchecked"] == []


def test_a_waiting_ranking_is_not_counted_and_says_when(config):
    _ranking(config, as_of="2026-12-14")
    days = pd.bdate_range("2026-12-14", "2026-12-21")

    def fetch(code, start, end):
        return pd.DataFrame({"Date": days, "Close": [20.0] * len(days)})

    out = results.compute(config, "VN30", _at("2026-12-22", "08:06"), fetch, lambda c, d: None, pace=0)
    q = _answers(out)
    assert q["picks"]["answer"] == "Bản 14/12 đang chờ, mới qua 4 phiên." and q["picks"]["level"] == "none"
    assert q["tranches"]["answer"] == "Chưa bản nào có kế hoạch theo đợt."
    assert q["stops"]["answer"] == "Chưa có lần nào thủng mức cắt lỗ."
    assert out["sub"] == ("Mới có một bản xếp hạng, ngày 14/12. Kết quả đầu tiên dự kiến có sau khi đóng cửa "
                          "ngày 22/12.")
    assert out["upcoming"] == [{"date": "2026-12-22", "label": "Bản 14/12, sau 5 phiên"},
                               {"date": "2027-01-13", "label": "Bản 14/12, sau 20 phiên"}]


def test_a_ranking_of_today_starts_with_tomorrow_s_close(config):
    _ranking(config, as_of=DAYS[39])
    assert _compute(config)["upcoming"][0] == {"date": "2026-12-08", "label": "Bản 30/11, sau 5 phiên"}


def test_a_ranking_with_a_pick_that_has_no_price_is_not_awaited(config):
    _ranking(config, as_of=DAYS[36])
    out = _compute(config, fail=["HPG"])
    assert out["missing"] == ["HPG"] and out["upcoming"] == []
    assert _answers(out)["picks"]["answer"] == "Chưa đo được bản nào."


def test_a_ranking_without_picks_is_not_awaited(config):
    _ranking(config, as_of=DAYS[36], picks=())
    out = _compute(config)
    assert out["upcoming"] == [] and "dự kiến" not in out["sub"]
    assert _answers(out)["picks"]["answer"] == "Chưa đo được bản nào."


def test_bad_records_are_named_and_the_rest_still_counts(config):
    closes = _full(config)
    folder, journal = rank.rankings_dir(config), rank.journal_dir(config, "VN30")
    good = json.loads((folder / f"VN30_{AS_OF}_100000.json").read_text(encoding="utf-8"))
    bad = {"broken": "{", "list": "[]", "none": json.dumps({**good, "picks": None}),
           "weight": json.dumps({**good, "picks": [{**good["picks"][0], "weight_pct": "a lot"}]}),
           "stance": json.dumps({**good, "stance": {"exposure_pct": 300}}),
           "day": json.dumps({**good, "as_of": "5/10"})}
    for name, text in bad.items():
        (folder / f"VN30_{name}.json").write_text(text, encoding="utf-8")
    review = {"holdings_review": {"positions": [{"symbol": "HDB", "action": "sell", "stop": 1.0}]}}
    days = {"2026-10-20": "{", "2026-10-21": "[]", "notes": "{}",
            "2026-10-22": json.dumps({"evening": {**review, "written_at": "chiều"}}),
            "2026-10-23": json.dumps({"morning": {"holdings_review": {"positions": [{"action": "sell"}]}}}),
            "2026-10-26": json.dumps({"morning": {"holdings_review": {"positions": [{"symbol": "HDB", "stop": "20"}]}}}),
            "2026-10-27": json.dumps({"evening": {"breadth": {"above_ma50": "cao"}}})}   # a word for a number
    for name, text in days.items():
        (journal / f"{name}.json").write_text(text, encoding="utf-8")
    _memory(config, (AS_OF, "HDB.VN", "Buy"), (AS_OF, "HPG.VN", "Sell"), ("5/10", "HDB.VN", "Buy"), ("?", "NVDA", "Buy"))

    out = _compute(config, closes=closes)
    assert sorted(out["skipped"]) == sorted([*(f"VN30_{n}.json" for n in bad), *(f"{n}.json" for n in days), "log.md"])
    out.pop("skipped")
    for name in bad:
        (folder / f"VN30_{name}.json").unlink()
    for name in days:
        (journal / f"{name}.json").unlink()
    _full(config)
    clean = _compute(config, closes=closes)
    clean.pop("skipped")
    assert out == clean


def test_a_day_with_empty_parts_is_not_a_bad_record(config):
    for body in ({"scans": {"runs": 1}}, {"morning": {}, "evening": {"holdings_review": None, "breadth": None}}):
        daily.write_top(config, "VN30", DAYS[0], "scans", {})
        (rank.journal_dir(config, "VN30") / f"{DAYS[0]}.json").write_text(json.dumps(body), encoding="utf-8")
        assert _compute(config)["skipped"] == []


def test_computing_leaves_every_record_as_it_was(config, tmp_path):
    closes = _full(config)

    def tree():
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in tmp_path.rglob("*")}

    before = tree()
    _compute(config, closes=closes)
    assert tree() == before


# --- the wording ---------------------------------------------------------------------------------------

def _sum(mean, good=1, measured=2, level="few", windows=2):
    return {"mean": mean, "good": good, "measured": measured, "windows": windows, "level": level}


@pytest.mark.parametrize(("m20", "m5", "answer"), [
    (.002, -.003, "Hơn 0,2 điểm % sau 20 phiên, nhưng kém 0,3 điểm % sau 5 phiên."),
    (.002, .01, "Hơn 0,2 điểm % sau 20 phiên, 1/2 bản hơn."),
    (-.013, .004, "Kém 1,3 điểm % sau 20 phiên, nhưng hơn 0,4 điểm % sau 5 phiên."),
    (-.013, -.004, "Kém 1,3 điểm % sau 20 phiên, 1/2 bản hơn."),
    (.0001, .01, "Ngang ETF VN30 sau 20 phiên, 1/2 bản hơn."),
    (.01, -.0001, "Hơn 1,0 điểm % sau 20 phiên, 1/2 bản hơn."),
])
def test_what_the_picks_answer_says(m20, m5, answer):
    assert results._picks_answer({"h5": _sum(m5), "h20": _sum(m20), "rows": []}, set()) == answer


def test_the_picks_answer_while_only_5_sessions_are_known():
    none = _sum(None, 0, 0, "none", 0)
    assert results._picks_answer({"h5": _sum(-.006), "h20": none, "rows": [{}]}, set()) == (
        "Kém 0,6 điểm % sau 5 phiên, chưa bản nào đủ 20 phiên.")


@pytest.mark.parametrize(("saved", "given_up", "answer"), [
    (.018, -.008, "Đỡ lỗ khi các mã giảm giá, bớt lãi khi các mã tăng giá."),
    (None, -.008, "Bớt lãi khi các mã tăng giá."),
    (-.01, .01, "Lỗ thêm khi các mã giảm giá, lãi thêm khi các mã tăng giá."),
    (.0, -.01, "Không khác khi các mã giảm giá, bớt lãi khi các mã tăng giá."),
    (None, None, "Hơn 1,0 điểm % so với mua hết ngay từ đầu."),
])
def test_what_the_tranches_answer_says(saved, given_up, answer):
    said = {**_sum(.01), "saved": {"mean": saved}, "given_up": {"mean": given_up}, "rows": []}
    assert results._tranches_answer(said, set()) == answer


@pytest.mark.parametrize(("mean", "answer"), [
    (.0004, "Không khác mua hết ngay từ đầu."), (-.004, "Kém 0,4 điểm % so với mua hết ngay từ đầu.")])
def test_the_tranches_answer_when_the_picks_ended_where_they_began(mean, answer):
    said = {**_sum(mean), "saved": {"mean": None}, "given_up": {"mean": None}, "rows": []}
    assert results._tranches_answer(said, set()) == answer


@pytest.mark.parametrize(("good", "measured", "answer"), [
    (3, 4, "Phần lớn các lần, giá còn giảm tiếp sau khi thủng."), (2, 4, "Một nửa cắt đúng, một nửa bán hụt."),
    (1, 4, "Phần lớn các lần, giá hồi lại sau khi thủng."), (0, 0, "Sau 20 phiên, giá bằng lúc thủng.")])
def test_what_the_stops_answer_says(good, measured, answer):
    assert results._stops_answer({**_sum(-.01, good, measured), "rows": [{}]}) == answer


@pytest.mark.parametrize(("means", "answer", "orders"), [
    ({"Buy": .5, "Overweight": -.6, "Hold": .3, "Underweight": -.9}, "Thứ tự chưa đúng: Overweight đang kém hơn Hold.",
     ["Phải cao nhất", "Đúng thứ tự", "Ngược, cao hơn Overweight", "Đúng thứ tự", "Chưa có lượt"]),
    ({"Buy": -.3, "Hold": .2, "Sell": .3}, "Thứ tự bị ngược: mã Sell lại hơn mã Buy.",
     ["Phải cao nhất", "Chưa có lượt", "Ngược, cao hơn Buy", "Chưa có lượt", "Ngược, cao hơn Hold"]),
    ({"Buy": .3, "Hold": .2, "Sell": -.3}, "Đúng thứ tự: kết luận càng tốt thì mã càng hơn VN30.",
     ["Phải cao nhất", "Chưa có lượt", "Đúng thứ tự", "Chưa có lượt", "Đúng thứ tự"]),
    ({"Buy": -.01, "Overweight": -.02}, "Đúng thứ tự, nhưng mới đúng 0/2 lượt.",
     ["Phải cao nhất", "Đúng thứ tự", "Chưa có lượt", "Chưa có lượt", "Chưa có lượt"]),
    ({"Buy": .02, "Sell": .01}, "Đúng thứ tự, nhưng mới đúng 1/2 lượt.",
     ["Phải cao nhất", "Chưa có lượt", "Chưa có lượt", "Chưa có lượt", "Đúng thứ tự"]),
    ({"Buy": .02, "Overweight": .01}, "Đúng thứ tự, và đúng 2/2 lượt.",
     ["Phải cao nhất", "Đúng thứ tự", "Chưa có lượt", "Chưa có lượt", "Chưa có lượt"]),
    ({"Buy": .0101, "Overweight": .0104, "Sell": -.01}, "Chưa rõ thứ tự: Overweight ngang Buy.",      # both show 1,0
     ["Phải cao nhất", "Ngang Buy", "Chưa có lượt", "Chưa có lượt", "Đúng thứ tự"]),
    ({"Hold": .2}, "Mới có lượt Hold, chưa so được thứ tự.",
     ["Chưa có lượt", "Chưa có lượt", "Phải cao nhất", "Chưa có lượt", "Chưa có lượt"]),
    ({}, "Chưa có lượt nào tới hạn.", ["Chưa có lượt"] * 5),
])
def test_the_order_of_the_ratings(means, answer, orders):
    lots = {k: [{"diff": means[k], "start": DAYS[0], "end": DAYS[5]}] if k in means else [] for k in results.RATING_SIDES}
    found = results._graded(lots, results.RATING_SIDES, ordered=True)
    assert results._ratings_answer(found) == answer
    assert [g["order"] for g in found["groups"]] == orders


def test_advice_to_hold_alone_is_not_graded():
    lots = {k: [] for k in results.ADVICE_SIDES} | {"hold": [{"diff": .1, "start": DAYS[0], "end": DAYS[5]}]}
    found = results._graded(lots, results.ADVICE_SIDES)
    assert (found["measured"], found["level"]) == (0, "none")
    assert results._advice_answer(found) == "Mới có lượt Giữ, không chấm đúng hay sai."


@pytest.mark.parametrize(("levels", "title", "sub"), [
    (["few", "few", "useful", "few", "useless"], "Cắt lỗ của AI đáng tin, kết luận từng mã thì không",
     "2 trong 5 câu đã đủ bằng chứng. Ba câu còn lại vẫn cần thêm lượt đo."),
    (["useful", "none", "useful", "useful", "few"],
     "Mã được chọn, cắt lỗ và lời khuyên cho mã đang giữ của AI đáng tin",
     "3 trong 5 câu đã đủ bằng chứng. Hai câu còn lại vẫn cần thêm lượt đo."),
    (["useless"] * 5, "Mã được chọn, mua theo đợt, cắt lỗ, lời khuyên cho mã đang giữ và kết luận từng mã của AI "
     "không đáng tin", "Cả 5 câu đã đủ bằng chứng."),
    (["few", "none", "few", "none", "none"], "Chưa đủ bằng chứng để biết AI có đáng tin không",
     "2 trong 5 câu đã có số nhưng còn ít lượt đo. Chưa có lý do để tin kế hoạch hơn, hay kém hơn, trước đây."),
])
def test_the_headline_follows_the_evidence(levels, title, sub):
    assert results._headline(dict(zip(results.NAMES, levels, strict=True)), [{}], None, True) == (title, sub)


YEAR = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2025-10-06", periods=270)]


def _uneven(apart, together):
    """Nine cases of 20 sessions apart from each other, then fifteen on consecutive days: ten windows."""
    return [(YEAR[i + 1], YEAR[i + 21], v) for i, v in [*((25 * k, apart) for k in range(9)),
                                                      *((225 + k, together) for k in range(15))]]


def _breaks(apart, together):
    return [{"day": start, "end20": end, "r5": None, "r20": v} for start, end, v in _uneven(apart, together)]


def _calls(apart, together, key):
    return {k: [{"start": s, "end": e, "diff": v} for s, e, v in _uneven(apart, together)] if k == key else []
            for k in results.RATING_SIDES}


@pytest.mark.parametrize("sign", [1, -1])
def test_many_rankings_of_one_window_do_not_let_the_title_contradict_the_figure(config, sign):
    apart, together = 1 + sign * .011, 1 - sign * .012
    closes, price = [], 20.0
    for i in range(len(YEAR)):
        price *= apart if i < 225 and i % 25 == 10 else together if i == 243 else 1
        closes.append(price)
    for i in [*range(0, 225, 25), *range(225, 240)]:
        _ranking(config, as_of=YEAR[i], picks=[("HDB", 100)])

    def fetch(code, start, end):
        return pd.DataFrame({"Date": pd.to_datetime(YEAR), "Close": closes if code == "HDB" else [20.0] * len(YEAR)})

    out = results.compute(config, "VN30", _at("2026-12-01"), fetch, lambda c, d: None, pace=0)
    h20 = out["picks"]["h20"]
    assert (h20["measured"], h20["windows"], h20["level"]) == (24, 10, "few")
    assert h20["mean"] * sign < 0                                        # the windows alone say the opposite
    assert out["title"] == "Chưa đủ bằng chứng để biết AI có đáng tin không"
    assert "chưa đủ rõ để kết luận" in out["sub"]


def test_a_level_must_agree_with_the_figure_shown():
    levels = {(a, b): results._summary(_uneven(a, b))["level"]
              for a, b in ((.011, .011), (-.011, -.011), (.011, -.012), (-.011, .012), (.03, -.001))}
    assert levels == {(.011, .011): "useful", (-.011, -.011): "useless", (.011, -.012): "few", (-.011, .012): "few",
                      (.03, -.001): "useful"}                            # few hits, but the average is what is shown
    assert results._summary(_uneven(.0004, .0004))["level"] == "few"     # shows as 0,0


def test_the_stops_level_agrees_with_the_average_and_the_hits():
    # r20 below 0 is a stop that was right
    assert [results._stops(_breaks(a, b))["level"] for a, b in
            ((-.011, -.011), (.011, .011), (-.011, .012), (.011, -.012), (-.03, .001), (.03, -.001))] == [
        "useful", "useless", "few", "few", "few", "few"]


def test_the_ratings_level_agrees_with_the_average_and_the_hits():
    def level(a, b, key):
        return results._graded(_calls(a, b, key), results.RATING_SIDES)["level"]

    assert [level(a, b, "Buy") for a, b in ((.011, .011), (.011, -.012), (-.011, .012), (.03, -.001), (-.03, .001))] == [
        "useful", "few", "few", "few", "few"]
    assert [level(a, b, "Sell") for a, b in ((-.011, -.011), (.011, .011), (-.011, .012))] == ["useful", "useless", "few"]


def test_ratings_in_reverse_order_are_not_called_useful(config):
    # 30 Buy right by 1.1% each in windows of their own, and one Sell that then beat the ETF by 2%
    buy, price = [], 20.0
    for i in range(len(YEAR)):
        price *= 1.011 if i < 180 and i % 6 == 3 else 1
        buy.append(price)
    closes = {"HDB": buy, "HPG": [20.0] * 3 + [20.4] * (len(YEAR) - 3)}

    def fetch(code, start, end):
        return pd.DataFrame({"Date": pd.to_datetime(YEAR), "Close": closes.get(code, [20.0] * len(YEAR))})

    def measured(*more):
        _memory(config, *((YEAR[6 * k], "HDB.VN", "Buy") for k in range(30)), *more)
        out = results.compute(config, "VN30", _at("2026-12-01"), fetch, lambda c, d: None, pace=0)
        return _answers(out)["ratings"], out["title"]

    line, title = measured()
    assert (line["level"], title) == ("useful", "Kết luận từng mã của AI đáng tin")
    line, title = measured((YEAR[0], "HPG.VN", "Sell"))
    assert (line["level"], line["value"], line["answer"]) == (
        "few", "30/31 đúng", "Thứ tự bị ngược: mã Sell lại hơn mã Buy.")
    assert title == "Chưa đủ bằng chứng để biết AI có đáng tin không"


@pytest.mark.parametrize(("others", "level"), [
    ({"Sell": .011}, "few"), ({"Overweight": -.001, "Hold": .005}, "useful"), ({"Hold": .02}, "few")])
def test_only_the_best_group_against_the_worst_takes_the_ratings_level_down(others, level):
    lots = _calls(.011, .011, "Buy")
    for key, diff in others.items():
        lots[key] = [{"start": YEAR[1], "end": YEAR[21], "diff": diff}]
    assert results._graded(lots, results.RATING_SIDES, ordered=True)["level"] == level


@pytest.mark.parametrize(("moves", "value", "count", "answer"), [
    ([-.01] * 5 + [0], "5/5 cắt đúng", "6 lần, 1 lần không đổi", "Phần lớn các lần, giá còn giảm tiếp sau khi thủng."),
    ([0, 0], "—", "2 lần, 2 lần không đổi", "Sau 20 phiên, giá bằng lúc thủng.")])
def test_breaks_that_ended_unchanged_are_said_apart(moves, value, count, answer):
    rows = [{"day": YEAR[i], "end20": YEAR[i + 20], "r5": None, "r20": r} for i, r in enumerate(moves)]
    none = {**_sum(None, 0, 0, "none", 0), "rows": [], "groups": []}
    out = results._questions({"h5": none, "h20": none, "rows": []}, none, results._stops(rows), none, none, set())
    assert [(q["value"], q["count"], q["answer"]) for q in out if q["id"] == "stops"] == [(value, count, answer)]


def test_the_first_result_may_come_from_advice_or_a_rating(config):
    _ranking(config, as_of=DAYS[39])
    _journal(config, DAYS[36], HPG={"action": "hold"})                    # sooner, but never graded
    _journal(config, DAYS[37], HDB={"action": "sell"})
    _memory(config, (DAYS[36], "VIC.VN", "Hold"))
    out = _compute(config)
    assert out["sub"].endswith("sau khi đóng cửa ngày 04/12.")           # one session done since DAYS[38], four to go
    assert [u["label"] for u in out["upcoming"]] == ["Bản 30/11, sau 5 phiên", "Bản 30/11, sau 20 phiên"]
    _memory(config, (DAYS[36], "HPG.VN", "Buy"))
    assert _compute(config)["sub"].endswith("ngày 03/12.")
    assert _compute(config, fail=["HPG"])["sub"].endswith("ngày 04/12.")  # never measured without prices


def test_only_the_next_six_results_are_listed_rankings_first():
    rows = [{"as_of": d, "start": DAYS[0], "rows": [{"symbol": "HDB"}], "h5": {"done": 5}, "h20": {"done": n}}
            for d, n in ((DAYS[0], 10), (DAYS[1], 9), (DAYS[2], 8), (DAYS[3], 7))]
    breaks = [{"symbol": "HDB", "day": DAYS[4], "done": n} for n in (10, 9, 8, 19)]
    out = results._upcoming(rows, breaks, DAYS[20], set())
    assert ["thủng" in u["label"] for u in out] == [True, False, True, False, True, False]
    assert [u["date"] for u in out] == sorted(u["date"] for u in out)


# --- the job ---------------------------------------------------------------------------------------------

class Gate:
    """A compute held until ``go``; it returns, or raises, what it is given."""

    def __init__(self, outcome=None):
        self.go, self.calls, self.outcome = threading.Event(), 0, outcome or {"schema_version": 1, "title": "mới"}

    def __call__(self, config, basket, now):
        self.calls += 1
        assert self.go.wait(5)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def _job(config, compute, busy=lambda: False):
    return results.Results(config, "VN30", lambda: DONE, busy, compute)


def _finish(job, gate):
    gate.go.set()
    job._thread.join(5)
    return job.view()


def test_a_second_start_is_refused_and_runs_nothing(config):
    gate = Gate()
    job = _job(config, gate)
    assert job.view() == {"running": False, "started_at": None, "blocked": None, "error": None, "result": None}
    assert job.start() == {"running": True, "started_at": "2026-11-30T16:00:00+07:00", "blocked": None, "error": None,
                           "result": None}
    with pytest.raises(RuntimeError, match="Đang tính"):
        job.start()
    view = _finish(job, gate)
    assert gate.calls == 1 and view["running"] is False and view["result"]["title"] == "mới"
    assert json.loads(results.path(config, "VN30").read_text(encoding="utf-8")) == gate.outcome
    job.start()                                                          # and it can be run again
    job._thread.join(5)


def test_nothing_is_computed_while_a_command_runs(config):
    job = _job(config, Gate(), busy=lambda: True)
    assert job.view()["blocked"].startswith("Đang có lệnh khác chạy.")
    with pytest.raises(RuntimeError, match="Đang có lệnh khác chạy."):
        job.start()
    assert job.view()["running"] is False


@pytest.mark.parametrize(("raised", "message"), [
    (results.Unavailable("Không tải được giá ETF VN30."), "Không tải được giá ETF VN30."),
    (ValueError("secret detail"), "Không tính được kết quả. Chi tiết nằm trong log của máy chủ."),
    (SystemExit("rate limit"), "Không tính được kết quả. Chi tiết nằm trong log của máy chủ.")])
def test_a_failure_keeps_the_last_result(config, raised, message, caplog):
    first = Gate()
    first.go.set()
    job = _job(config, first)
    job.start()
    job._thread.join(5)
    saved = results.path(config, "VN30").read_bytes()
    job.compute = gate = Gate(raised)
    job.start()
    view = _finish(job, gate)
    assert view["running"] is False and view["error"] == {"at": "2026-11-30T16:00:00+07:00", "message": message}
    assert view["result"]["title"] == "mới" and results.path(config, "VN30").read_bytes() == saved
    assert str(raised) in caplog.text
    job.compute = first
    assert job.start()["error"] is None                                  # a new run clears it
    job._thread.join(5)


def test_a_result_json_cannot_hold_is_not_saved(config):
    gate = Gate({"schema_version": 1, "mean": float("nan")})
    job = _job(config, gate)
    job.start()
    view = _finish(job, gate)
    assert view["error"] and view["result"] is None and not results.path(config, "VN30").exists()


def test_a_server_stopped_midway_does_not_come_back_running(config):
    gate = Gate()
    job = _job(config, gate)
    job.start()
    assert _job(config, gate).view()["running"] is False
    _finish(job, gate)


def test_a_thread_that_cannot_start_does_not_leave_the_job_locked(config, monkeypatch):
    gate = Gate()
    gate.go.set()
    job = _job(config, gate)
    with monkeypatch.context() as m:
        def refuse(_self):
            raise RuntimeError("can't start new thread")

        m.setattr(threading.Thread, "start", refuse)
        view = job.start()
    assert view["running"] is False and view["error"]["message"] == results.FAILED
    assert job.start()["error"] is None
    job._thread.join(5)
    assert job.view()["result"]["title"] == "mới"


@pytest.mark.parametrize("text", ["{", "[]", "null", '{"schema_version": 0}', '{"title": "x"}'])
def test_a_saved_result_that_cannot_be_read_is_as_good_as_none(config, text):
    path = results.path(config, "VN30")
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    assert _job(config, Gate()).view()["result"] is None


def test_the_database_is_opened_read_only(config, monkeypatch):
    collect.connect(config).close()
    opened, connect = [], sqlite3.connect
    monkeypatch.setattr(results.sqlite3, "connect", lambda *a, **k: opened.append((a, k)) or connect(*a, **k))
    _load(config)
    assert [a[0].endswith("?mode=ro") and k == {"uri": True} for a, k in opened] == [True]
