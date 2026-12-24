"""Progress of the three kinds of commands the web UI runs: agents, report steps, collected listings."""
import re
from datetime import datetime
from types import SimpleNamespace

import pytest

from tests.test_daily import _book, _closes, _evening, _metrics, _plan, _world
from tests.test_rank import FakeLLM
from tradingagents import daily, screen
from tradingagents.ui.progress import AGENTS, AgentProgress, CollectProgress, StepProgress

CONFIG = {"max_debate_rounds": 1, "max_risk_discuss_rounds": 1}


def _now():
    return datetime(2026, 12, 23, 10, 31)


def _progress():
    notes = []
    return AgentProgress(_now, notes.append), notes


def _by_id(progress, **kw):
    return {a["id"]: a for a in progress.view(**kw)["agents"]}


def _states(progress):
    return [a["state"] for a in progress.view()["agents"]]


REPORTS = {"market_report": "m", "sentiment_report": "s", "news_report": "n", "fundamentals_report": "f"}


def _debate(count, bull="", bear=""):
    return {**REPORTS, "investment_debate_state": {"count": count, "bull_history": bull, "bear_history": bear}}


def _risk(count, agg="", con="", neu="", **more):
    return {**REPORTS, "investment_plan": "p", "trader_investment_plan": "t",
            "risk_debate_state": {"count": count, "aggressive_history": agg, "conservative_history": con,
                                  "neutral_history": neu}, **more}


@pytest.mark.unit
def test_analysts_run_together_and_finish_in_any_order():
    p, notes = _progress()
    assert p.view()["started"] is False and p.view()["room"] is None
    p.feed({"news_report": "n"}, CONFIG)
    assert _states(p)[:5] == ["running", "running", "done", "running", "waiting"]
    view = p.view()
    assert view["kind"] == "agents" and view["started"] and view["room"] == 0
    assert view["rounds"] == {"debate": 1, "risk": 1} and view["rating"] is None
    assert notes == ["Phòng Phân tích bắt đầu", "Tin tức xong"]
    news = _by_id(p)["news"]
    assert news["turns"] == ["n"] and news["ended"] == "2026-12-23T10:31:00" and (news["turn"], news["of"]) == (1, 1)


@pytest.mark.unit
def test_two_debate_rounds():
    p, notes = _progress()
    config = {**CONFIG, "max_debate_rounds": 2}
    p.feed(_debate(0), config)
    assert _by_id(p)["bull"]["state"] == "running"
    p.feed(_debate(1, "\nBull Analyst: a"), config)
    bull, bear = _by_id(p)["bull"], _by_id(p)["bear"]
    assert (bull["state"], bull["turn"], bull["of"], bear["state"]) == ("between", 1, 2, "running")
    p.feed(_debate(2, "\nBull Analyst: a", "\nBear Analyst: c"), config)
    p.feed(_debate(3, "\nBull Analyst: a\nBull Analyst: b", "\nBear Analyst: c"), config)
    p.feed(_debate(4, "\nBull Analyst: a\nBull Analyst: b", "\nBear Analyst: c\nBear Analyst: d"), config)
    agents = _by_id(p)
    assert agents["bull"]["turns"] == ["Bull Analyst: a", "Bull Analyst: b"]
    assert agents["bull"]["state"] == agents["bear"]["state"] == "done"
    assert agents["manager"]["state"] == "running" and p.view()["room"] == 1
    assert "Phe mua xong lượt 1/2" in notes and "Phe bán xong lượt 2/2" in notes
    assert notes.count("Phòng Tranh luận bắt đầu") == 1


@pytest.mark.unit
def test_risk_order():
    p, notes = _progress()
    p.feed(_risk(0), CONFIG)
    assert _by_id(p)["manager"]["state"] == _by_id(p)["trader"]["state"] == "done"
    for count, expected in enumerate((["running", "waiting", "waiting"], ["done", "running", "waiting"],
                                      ["done", "done", "running"])):
        p.feed(_risk(count, *["x", "y", "z"][:count]), CONFIG)
        assert _states(p)[8:11] == expected
    p.feed(_risk(3, "x", "y", "z"), CONFIG)
    assert _by_id(p)["portfolio"]["state"] == "running" and p.view()["room"] == 4
    p.feed(_risk(3, "x", "y", "z", final_trade_decision="Rating: Buy", final_rating="Buy"), CONFIG)
    assert _states(p) == ["done"] * 12 and p.view()["rating"] == "Buy" and p.view()["room"] == 4
    assert _by_id(p)["portfolio"]["turns"] == ["Rating: Buy"] and notes[-1] == "Quản lý xong"
    assert "Mạo hiểm xong" in notes and len(AGENTS) == 12


@pytest.mark.unit
def test_an_analyst_failure_names_the_room_only():
    p, notes = _progress()
    p.feed({"news_report": "n"}, CONFIG)
    p.fail()
    assert p.view()["failed"] == {"room": 0, "agent": None}
    assert _states(p) == ["stopped", "stopped", "done", "stopped"] + ["not_run"] * 8
    assert notes[-4:] == ["Thị trường đã dừng", "Tâm lý đã dừng", "Cơ bản đã dừng",
                          "Phòng Phân tích lỗi, lệnh đã dừng"]


@pytest.mark.unit
def test_a_debate_failure_names_the_agent():
    p, notes = _progress()
    p.feed(_debate(1, "a"), CONFIG)
    p.fail()
    assert p.view()["failed"] == {"room": 1, "agent": "bear"}
    assert _states(p)[4:8] == ["done", "error", "not_run", "not_run"]
    assert notes[-1] == "Phe bán lỗi, lệnh đã dừng"


@pytest.mark.unit
def test_a_failure_before_the_graph_names_nothing():
    p, notes = _progress()
    p.fail()
    view = p.view()
    assert view["failed"] is None and not view["started"] and _states(p) == ["not_run"] * 12 and notes == []


@pytest.mark.unit
def test_a_failure_after_the_decision_keeps_twelve_done():
    p, _ = _progress()
    p.feed(_risk(3, "x", "y", "z", final_trade_decision="Rating: Sell"), CONFIG)
    p.fail()
    assert p.view()["failed"] is None and _states(p) == ["done"] * 12


@pytest.mark.unit
def test_an_unreadable_decision_has_no_rating():
    p, _ = _progress()
    p.feed(_risk(3, "x", "y", "z", final_trade_decision="no idea"), CONFIG)
    assert p.view()["rating"] is None


@pytest.mark.unit
def test_a_resumed_run_starts_from_its_saved_state():
    p, _ = _progress()
    p.feed(_debate(1, "\nBull Analyst: a"), CONFIG)
    assert _states(p)[:7] == ["done"] * 5 + ["running", "waiting"]


@pytest.mark.unit
def test_view_without_texts():
    p, _ = _progress()
    p.feed(REPORTS, CONFIG)
    assert all("turns" not in a for a in p.view(texts=False)["agents"])


def _steps(progress):
    return {s["id"]: s["state"] for s in progress.view()["steps"]}


@pytest.mark.unit
def test_every_morning_step_is_reached(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    notes = []
    progress = StepProgress("morning", _now, notes.append)

    def respond(prompt, schema):
        if schema is daily.HoldingsReview:
            return daily.HoldingsReview(summary="s", positions=[])
        return daily.NewsAlerts(alerts=[])

    index = {"VNINDEX": _closes([1700]), "VN30": _closes([1800])}
    daily.morning(config, "VN30", _book(10_000_000, TCB=433), today="2026-11-03", llm=FakeLLM(respond),
                  index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400}.get,
                  fetch_news=lambda *a: "### x (source: CafeF, 2026-11-02 18:00)", world_closes=_world,
                  metrics=_metrics, commentary=lambda start, end: "", progress=progress.say)
    progress.say("viết báo cáo…")
    progress.finish()
    assert _steps(progress) == dict.fromkeys(["plan", "world", "news", "news_ai", "holdings", "report"], "done")
    assert [s["ai"] for s in progress.view()["steps"]] == [False, False, False, True, True, False]
    assert notes[0] == "Bắt đầu báo cáo sáng" and "Phân tích tin: xong" in notes


@pytest.mark.unit
def test_every_evening_step_is_reached(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    progress = StepProgress("evening", _now, lambda _m: None)

    def run_screen(basket, **kw):
        kw["progress"]("HDB")
        return [{"symbol": "HDB", "above_ma50": 0.02, "above_ma200": 0.05, "ret_20d": 0.01, "rsi": 55,
                 "foreign_net_ratio": 0.03}]

    monkeypatch.setattr(screen, "run_screen", run_screen)
    monkeypatch.setattr(daily.paper, "active", lambda *a: True)
    monkeypatch.setattr(daily.paper, "fill", lambda *a, **kw: None)
    _evening(config, "2026-11-02", rows=None, book=_book(10_000_000, TCB=433), holdings=True, metrics=_metrics,
             llm=FakeLLM(lambda p, s: daily.HoldingsReview(summary="s", positions=[])),
             prices={"HDB": 21_800, "TCB": 21_400}, progress=progress.say)
    progress.say("viết báo cáo…")
    progress.finish()
    assert _steps(progress) == dict.fromkeys(["screen", "breadth", "indices", "holdings", "paper", "report"], "done")


@pytest.mark.unit
def test_a_skipped_step():
    notes = []
    p = StepProgress("evening", _now, notes.append)
    assert _steps(p)["screen"] == "running"
    p.say("tính breadth và triggers…")
    p.say("something else")
    p.say("đọc chỉ số và kế hoạch…")
    p.say("filling the paper account")
    assert _steps(p)["holdings"] == "skipped" and "Đánh giá danh mục: bỏ qua" in notes
    p.fail()
    assert _steps(p) == {"screen": "done", "breadth": "done", "indices": "done", "holdings": "skipped",
                         "paper": "error", "report": "not_run"}


RANK_STEPS = [
    ("settle", "Đọc tài khoản và tổng kết xếp hạng cũ", True),
    ("screen", "Lọc cổ phiếu trong rổ", False),
    ("context", "Phân tích vĩ mô và ngành", True),
    ("stance", "Quan điểm thị trường", True),
    ("cards", "Viết thẻ từng mã", True),
    ("recall", "Đọc lại phân tích cũ", False),
    ("debate", "Hội đồng tranh luận", True),
    ("cio", "Quyết định của CIO", True),
    ("report", "Viết báo cáo", False),
]
RANK_MESSAGES = ["Settling earlier rankings", "Screening VN30", "Macro and sector analysts", "Market strategist",
                 "Card HPG", "Recalling earlier analyses", "Committee debate", "CIO decision", "Writing the report"]


@pytest.mark.unit
def test_the_steps_of_a_ranking():
    notes = []
    p = StepProgress("rank", _now, notes.append)
    assert p.view()["kind"] == "steps"
    assert [(s["id"], s["ai"]) for s in p.view()["steps"]] == [(i, ai) for i, _, ai in RANK_STEPS]
    assert list(_steps(p).values()) == ["running"] + ["waiting"] * 8
    assert notes == ["Bắt đầu xếp hạng lại", f"{RANK_STEPS[0][1]} đang chạy"]
    for msg in RANK_MESSAGES:
        p.say(msg)
    p.finish()
    assert _steps(p) == dict.fromkeys([i for i, _, _ in RANK_STEPS], "done")
    assert [n for n in notes if n.endswith("đang chạy")] == [f"{label} đang chạy" for _, label, _ in RANK_STEPS]


@pytest.mark.unit
def test_card_messages_keep_one_step_and_late_or_unknown_ones_change_nothing():
    notes = []
    p = StepProgress("rank", _now, notes.append)
    for msg in RANK_MESSAGES[:4]:
        p.say(msg)
    for msg in ("Card VPB", "Card HDB", "Card TCB (held)", "Card VPB"):
        p.say(msg)
    assert list(_steps(p).values()) == ["done"] * 4 + ["running"] + ["waiting"] * 4
    assert notes.count("Viết thẻ từng mã đang chạy") == 1
    before = _steps(p)
    p.say("Deep research HPG")
    assert _steps(p) == before
    p.say("Recalling earlier analyses")
    before, count = _steps(p), len(notes)
    p.say("Card MWG")
    p.say("Deep research HPG")
    assert _steps(p) == before and len(notes) == count


@pytest.mark.unit
def test_a_held_card_starts_the_cards_step():
    p = StepProgress("rank", _now, lambda _note: None)
    for msg in RANK_MESSAGES[:4]:
        p.say(msg)
    p.say("Card TCB (held)")
    assert _steps(p)["stance"] == "done" and _steps(p)["cards"] == "running"


@pytest.mark.unit
@pytest.mark.parametrize("command,title,steps", [
    ("morning", "báo cáo sáng", [
        ("plan", "Đọc kế hoạch", False), ("world", "Đọc thị trường thế giới", False),
        ("news", "Đọc tin qua đêm", False), ("news_ai", "Phân tích tin", True),
        ("holdings", "Đánh giá danh mục", True), ("report", "Viết báo cáo", False)]),
    ("evening", "báo cáo chiều", [
        ("screen", "Lọc cổ phiếu trong rổ", False), ("breadth", "Tính độ rộng và điều kiện kích hoạt", False),
        ("indices", "Đọc chỉ số và kế hoạch", False), ("holdings", "Đánh giá danh mục", True),
        ("paper", "Khớp tài khoản giả lập", False), ("report", "Viết báo cáo", False)]),
])
def test_the_morning_and_evening_steps_are_unchanged(command, title, steps):
    notes = []
    p = StepProgress(command, _now, notes.append)
    assert [(s["id"], s["ai"]) for s in p.view()["steps"]] == [(i, ai) for i, _, ai in steps]
    p.say("Writing the report")                   # a ranking's message moves neither
    assert list(_steps(p).values()) == ["running"] + ["waiting"] * 5
    p.finish()
    assert notes == [f"Bắt đầu {title}", f"{steps[0][1]} đang chạy", f"{steps[0][1]}: xong",
                     *(f"{label}: bỏ qua" for _, label, _ in steps[1:])]


@pytest.mark.unit
def test_collect_counts():
    notes = []
    p = CollectProgress(_now, notes.append)
    p.say("HDB (2/30)")
    p.say("HPG (3/30)")
    assert p.view() == {"kind": "collect", "symbol": "HPG", "index": 3, "done": 2, "total": 30, "stopped": None,
                        "missing": []}
    assert notes == ["Bắt đầu thu thập dữ liệu, 30 mã", "HDB xong"]
    p.finish(SimpleNamespace(stopped="HPG: refused"))
    assert p.view()["done"] == 2 and p.view()["stopped"] == "HPG: refused"
    p.finish(SimpleNamespace(stopped=None))
    assert p.view()["done"] == 30 and re.fullmatch(r"HPG xong", notes[-1])
