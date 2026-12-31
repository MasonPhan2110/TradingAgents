"""Acceptance criteria of the ranking's money flow (t420 s2), run through ``rank.run`` on a scratch store."""

from types import SimpleNamespace

import pytest

from tests.money_flow_fakes import make_market_db
from tests.test_rank import ROWS, ranked  # noqa: F401 — the fixture
from tradingagents import collect, daily, money_flow, rank

AS_OF = "2026-10-29"
DAYS = ("2026-10-27", "2026-10-28", "2026-10-29")
BASKET = [r["symbol"] for r in ROWS]
HELD = "TCB"
HEADING = "Latest session 2026-10-29"
pytestmark = pytest.mark.unit


def _book():
    return SimpleNamespace(positions=[SimpleNamespace(ticker=f"{HELD}.VN", quantity=100, average_price=21000)],
                           cash=500_000_000, currency="VND")


def _run(ranked, **kwargs):  # noqa: F811
    return rank.run("VN30", as_of=AS_OF, top=3, size=4, config=ranked.config, book=_book(), context=False, **kwargs)


def _card_prompts(ranked):  # noqa: F811
    prompts = ranked.quick.prompts
    return {s: next(p for p in prompts if f"first-look card for {s}.VN" in p) for s in [*BASKET, HELD]}


def _cio_prompt(ranked):  # noqa: F811
    return next(p for p in reversed(ranked.deep.prompts) if p.startswith("You are the Chief Investment Officer"))


def _strategist_prompt(ranked):  # noqa: F811
    return next(p for p in ranked.deep.prompts if p.startswith("You are the Market Strategist"))


def _report(result):
    return "\n".join(p.read_text() for p in sorted(result.report_path.rglob("*.md")) if p.name != "complete_report.md")


def _lines(ranked, symbol):  # noqa: F811
    return money_flow.read(ranked.config, [symbol], AS_OF).lines(symbol)


def test_every_card_holds_its_flow_lines_and_the_note(ranked):  # noqa: F811
    make_market_db(ranked.config, symbols=[*BASKET, HELD], days=DAYS)
    _run(ranked)
    for symbol, prompt in _card_prompts(ranked).items():
        assert _lines(ranked, symbol).startswith(HEADING)
        assert _lines(ranked, symbol) in prompt, symbol
        assert money_flow.NOTE in prompt
        assert money_flow.MISSING_ONE not in prompt


def test_the_committee_and_cio_read_each_listing_s_flow_next_to_its_figures(ranked):  # noqa: F811
    make_market_db(ranked.config, symbols=[*BASKET, HELD], days=DAYS)
    result = _run(ranked)
    brief = _cio_prompt(ranked)
    assert brief.count(money_flow.NOTE) == 1
    assert money_flow.MISSING_ALL not in brief and money_flow.MISSING_ONE not in brief
    # one block per shortlisted listing and one for the holding outside, each with its own flow
    assert brief.count(f"- Money flow: {HEADING}") == len(result.shortlist) + 1
    assert HELD not in result.shortlist
    assert brief.index("**Holdings outside the shortlist**") < brief.rindex(f"- Money flow: {HEADING}")
    committee = [p for p in ranked.quick.prompts + ranked.deep.prompts
                 if p.startswith(("You are the Growth", "You are the Value", "You are the Portfolio", "You are the judge"))]
    assert len(committee) == 4 and all(f"- Money flow: {HEADING}" in p for p in committee)


def test_the_strategist_and_the_report_hold_the_basket_summary(ranked):  # noqa: F811
    make_market_db(ranked.config, symbols=[*BASKET, HELD], days=DAYS)
    result = _run(ranked)
    summary = money_flow.read(ranked.config, [*BASKET, HELD], AS_OF).summary(BASKET)
    assert f"{len(BASKET)}/{len(BASKET)} listings" in summary          # the holding outside is not counted
    prompt = _strategist_prompt(ranked)
    assert summary in prompt and money_flow.NOTE in prompt
    report = _report(result)
    assert summary in report
    assert report.index("**Index trend and breadth**") < report.index(summary)


def test_one_listing_without_flow_says_so_in_its_card_and_block_only(ranked):  # noqa: F811
    make_market_db(ranked.config, symbols=[s for s in BASKET if s != "HPG"] + [HELD], days=DAYS)
    result = _run(ranked)
    prompts = _card_prompts(ranked)
    assert prompts["HPG"].count(money_flow.MISSING_ONE) == 1 and HEADING not in prompts["HPG"]
    assert HEADING in prompts["HDB"] and money_flow.MISSING_ONE not in prompts["HDB"]
    assert _cio_prompt(ranked).count(money_flow.MISSING_ONE) == 1
    assert money_flow.MISSING_ALL not in _report(result)
    assert result.decision is not None


def test_a_card_prompt_without_flow_is_today_s_plus_one_line():
    row = {"symbol": "FPT", "combined": 0.7, "short": 0.8, "long": 0.6}
    prompt = rank.card_prompt(row, "", "", "", AS_OF)
    added = [line for line in prompt.splitlines() if "money flow" in line.lower()]
    assert added == [money_flow.MISSING_ONE]


def test_a_brief_for_a_basket_without_flow_is_today_s_plus_one_line():
    card = rank.Card(symbol="FPT", verdict="watch", conviction=3, thesis="t", strengths=[], risks=[])
    row = {"symbol": "FPT", "combined": 0.7}
    today = "\n\n".join(["context", "book", "history", "**Shortlist cards**", rank._listing_block("FPT", row, card)])
    for flow in ({"FPT": ""}, {}):          # nothing stored, and a read that failed
        brief = rank.committee_brief(["FPT"], {"FPT": row}, {"FPT": card}, {}, "context", "book", "history",
                                     flow=flow)
        parts = brief.split("\n\n")
        assert parts.count(money_flow.MISSING_ALL) == 1, flow
        parts.remove(money_flow.MISSING_ALL)
        assert "\n\n".join(parts) == today, flow


def test_the_regime_without_flow_is_today_s_plus_one_line():
    lines = [line for line in rank.regime_with_flow("base", "").splitlines() if line]
    assert lines == ["base", money_flow.MISSING_ALL]


@pytest.mark.parametrize("stance", [True, False])
def test_a_basket_without_flow_is_said_once_and_the_ranking_completes(ranked, stance):  # noqa: F811
    result = _run(ranked, stance=stance)
    assert result.decision is not None and result.json_path.is_file()
    assert _cio_prompt(ranked).count(money_flow.MISSING_ALL) == 1
    assert money_flow.MISSING_ONE not in _cio_prompt(ranked)
    assert result.regime.count(money_flow.MISSING_ALL) == (1 if stance else 0)
    assert result.failures.count(money_flow.MISSING_ALL) == (0 if stance else 1)
    # a short section is inlined in _index.md, a long one has its own file: every markdown file is read once
    said = sum(p.read_text().count(money_flow.MISSING_ALL) for p in result.report_path.rglob("*.md"))
    assert said == 1


def test_flow_changes_no_score_share_order_or_guard_decision(tmp_path, ranked, monkeypatch):  # noqa: F811
    written = []
    write_report = rank.write_report
    monkeypatch.setattr(rank, "write_report", lambda result, rows, *rest:
                        written.append([dict(r) for r in rows]) or write_report(result, rows, *rest))

    def outcome(name, flow):
        ranked.config = {**ranked.config, "results_dir": str(tmp_path / name), "final_reports_dir": ""}
        if flow:
            make_market_db(ranked.config, symbols=[*BASKET, HELD], days=DAYS)
        result = _run(ranked)
        assert bool(result.flow.get("HPG")) is flow          # the run with data really read it
        shares = rank.allocate(result.decision.picks, result.stance)
        watch = rank.watch(ranked.config, "VN30", AS_OF, index_bars=rank._index_bars, breadth=[])
        plan = rank.rebalance(watch, _book(), price=lambda symbol: 20_000.0)
        decisions = daily.decisions_record(daily.guard_real(ranked.config, "VN30", plan, AS_OF))
        return written[-1], result.shortlist, shares, plan.orders, decisions

    assert outcome("with", True) == outcome("without", False)


def _damaged(config):
    path = collect.db_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a database" * 100)


def _raising_read(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(money_flow, "read", boom)


def _raising_lines(monkeypatch):
    def boom(self, symbol):
        raise ValueError("unexpected value")

    monkeypatch.setattr(money_flow.Flow, "lines", boom)


@pytest.mark.parametrize("failure", ["damaged", "read", "lines"])
def test_a_failure_reading_flow_ends_as_the_missing_data_case(ranked, monkeypatch, failure):  # noqa: F811
    if failure == "damaged":
        _damaged(ranked.config)
    else:
        {"read": _raising_read, "lines": _raising_lines}[failure](monkeypatch)
    result = _run(ranked)
    assert result.decision is not None
    assert all(p.count(money_flow.MISSING_ONE) == 1 for p in _card_prompts(ranked).values())
    assert _cio_prompt(ranked).count(money_flow.MISSING_ALL) == 1
    assert result.regime.count(money_flow.MISSING_ALL) == 1


@pytest.mark.parametrize("held", [False, True])
def test_a_basket_with_flow_is_never_said_to_have_none_in_the_brief(ranked, held):  # noqa: F811
    # VIC is in the basket, dropped by its card, so never shortlisted; it is the only listing with data.
    make_market_db(ranked.config, symbols=["VIC"], days=DAYS)
    book = _book()
    if held:
        book.positions[0].ticker = "VIC.VN"
    result = rank.run("VN30", as_of=AS_OF, top=3, size=4, config=ranked.config, book=book, context=False)
    assert "VIC" not in result.shortlist
    assert f"1/{len(BASKET)} listings" in result.regime          # the basket does have data
    brief = _cio_prompt(ranked)
    assert (f"- Money flow: {HEADING}" in brief) is held
    assert money_flow.MISSING_ALL not in brief
