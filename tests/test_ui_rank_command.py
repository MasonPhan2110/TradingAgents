"""The ``rank`` command of the web UI's runner. ``rank.run`` is always replaced: no model, no network."""
from __future__ import annotations

import inspect
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from tests.test_ui_views import AFTER  # noqa: E402
from tradingagents import rank  # noqa: E402
from tradingagents.ui import app as ui_app  # noqa: E402
from tradingagents.ui.runner import CommandRunner  # noqa: E402

pytestmark = pytest.mark.unit

WARNING = "chạy tiếp không có tài khoản"


class FakeRank:
    """Records each call; with ``hold`` the ranking does not end before ``gate`` is set."""

    def __init__(self, hold: bool = False) -> None:
        self.calls: list[tuple[tuple, dict]] = []
        self.gate = threading.Event()
        if not hold:
            self.gate.set()

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        self.gate.wait(10)
        return SimpleNamespace(decision=object(), report_path=None)


@pytest.fixture(autouse=True)
def _no_real_command(monkeypatch):
    """Should a ranking fail to start, the command tried after it must not run for real."""
    for name in ("tradingagents.daily.morning", "tradingagents.daily.evening", "cli.run.run_analysis",
                 "tradingagents.collect.run", "tradingagents.dataflows.vendors.tcbs.list_symbols"):
        monkeypatch.setattr(name, lambda *a, **kw: None)


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}


@pytest.fixture
def fake(monkeypatch):
    fake = FakeRank()
    monkeypatch.setattr("tradingagents.rank.run", fake)
    return fake


@pytest.fixture
def held(monkeypatch):
    fake = FakeRank(hold=True)
    monkeypatch.setattr("tradingagents.rank.run", fake)
    yield fake
    fake.gate.set()


def _client(tmp_path, config, runner):
    app = ui_app.create_app(config, "VN100", loop=None, dist=tmp_path / "no-build", runner=runner)
    return TestClient(app, base_url="http://127.0.0.1")


def _wait(runner, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runner.status()["status"] in ("done", "error"):
            return runner.status()
        time.sleep(0.02)
    raise TimeoutError("runner still running")


def _down():
    raise RuntimeError("TCBS request failed: ReadTimeout")


def test_the_route_starts_a_ranking_without_waiting_for_it(tmp_path, config, held):
    runner = CommandRunner()
    client = _client(tmp_path, config, runner)
    response = client.post("/api/run/rank")
    assert response.status_code == 200
    assert response.json() == {"status": "started", "command": "rank"}
    state = client.get("/api/run").json()
    assert (state["command"], state["status"]) == ("rank", "running")
    held.gate.set()
    assert _wait(runner)["status"] == "done"


def test_the_ranking_gets_the_servers_basket_and_config_and_the_clis_defaults(tmp_path, config, monkeypatch):
    signature = inspect.signature(rank.run)     # the real one, before it is replaced
    fake = FakeRank()
    monkeypatch.setattr("tradingagents.rank.run", fake)
    runner = CommandRunner()
    _client(tmp_path, config, runner).post("/api/run/rank")
    _wait(runner)

    assert len(fake.calls) == 1
    args, kwargs = fake.calls[0]
    assert set(signature.bind(*args, **kwargs).arguments) == {"basket", "book", "config", "progress"}
    bound = signature.bind(*args, **kwargs)
    bound.apply_defaults()
    options = bound.arguments
    assert options["basket"] == "VN100" and options["config"] is config and callable(options["progress"])
    assert (options["top"], options["size"], options["deep"]) == (10, 15, 0)
    assert (options["context"], options["stance"]) == (True, True)
    assert options["max_sector_pct"] == 35 and options["as_of"] is None


@pytest.mark.parametrize("second", ["rank", "morning", "evening", "research", "collect"])
def test_nothing_else_starts_while_a_ranking_runs(config, held, second):
    runner = CommandRunner()
    runner.start("rank", config, "VN30")
    with pytest.raises(RuntimeError, match="already running"):
        runner.start(second, config, "VN30")
    held.gate.set()
    _wait(runner)
    assert len(held.calls) == 1


@pytest.mark.parametrize("second", ["rank", "morning", "evening", "research"])
def test_the_route_answers_busy_while_a_ranking_runs(tmp_path, config, held, second):
    runner = CommandRunner()
    client = _client(tmp_path, config, runner)
    client.post("/api/run/rank")
    body = {"ticker": "HPG"} if second == "research" else None
    response = client.post(f"/api/run/{second}", json=body)
    assert (response.status_code, response.json()["detail"]) == (409, ui_app.BUSY)
    held.gate.set()
    _wait(runner)


def test_a_ranking_is_refused_while_another_command_runs(tmp_path, config, fake, monkeypatch):
    gate = threading.Event()

    def morning(*args, **kwargs):
        gate.wait(10)
        raise RuntimeError("stopped")

    monkeypatch.setattr("tradingagents.daily.morning", morning)
    runner = CommandRunner()
    client = _client(tmp_path, config, runner)
    client.post("/api/run/morning")
    try:
        response = client.post("/api/run/rank")
        assert (response.status_code, response.json()["detail"]) == (409, ui_app.BUSY)
        assert fake.calls == []
    finally:
        gate.set()
        _wait(runner)


def test_the_route_refuses_a_collection_the_time_gate_allows_while_a_ranking_runs(tmp_path, config, held):
    runner = CommandRunner()
    app = ui_app.create_app(config, "VN100", loop=None, now=lambda: AFTER, dist=tmp_path / "no-build",
                            runner=runner)
    client = TestClient(app, base_url="http://127.0.0.1")
    client.post("/api/run/rank")
    response = client.post("/api/run/collect")
    assert (response.status_code, response.json()["detail"]) == (409, ui_app.BUSY)
    held.gate.set()
    _wait(runner)


@pytest.mark.parametrize(("first", "blocks"), [
    ("evening", "tradingagents.daily.evening"),
    ("research", "cli.run.run_analysis"),
    ("collect", "tradingagents.dataflows.vendors.tcbs.list_symbols"),
])
def test_a_ranking_is_refused_while_any_command_runs(tmp_path, config, fake, monkeypatch, first, blocks):
    gate = threading.Event()

    def stuck(*args, **kwargs):
        gate.wait(10)
        raise RuntimeError("stopped")

    monkeypatch.setattr(blocks, stuck)
    runner = CommandRunner()
    client = _client(tmp_path, config, runner)
    runner.start(first, config, "VN30", ticker="HPG.VN" if first == "research" else None)
    try:
        response = client.post("/api/run/rank")
        assert (response.status_code, response.json()["detail"]) == (409, ui_app.BUSY)
        assert fake.calls == []
    finally:
        gate.set()
        _wait(runner)


@pytest.mark.parametrize("headers", [{"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"}])
def test_another_site_cannot_start_a_ranking(tmp_path, config, fake, headers):
    runner = CommandRunner()
    response = _client(tmp_path, config, runner).post("/api/run/rank", headers=headers)
    assert response.status_code == 403
    assert runner.status()["status"] == "idle" and fake.calls == []


def test_a_ranking_needs_a_runner(tmp_path, config, fake):
    assert _client(tmp_path, config, None).post("/api/run/rank").status_code == 503
    assert fake.calls == []


def test_the_account_is_the_book_of_the_ranking(config, fake, monkeypatch):
    book = object()
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: book)
    runner = CommandRunner(portfolio="tcbs")
    runner.start("rank", config, "VN30")
    assert _wait(runner)["status"] == "done"
    assert fake.calls[0][1]["book"] is book


def test_an_unreadable_account_stops_the_ranking_before_it_starts(config, fake, monkeypatch):
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", _down)
    runner = CommandRunner(portfolio="tcbs")
    runner.start("rank", config, "VN30")
    state = _wait(runner)

    assert fake.calls == []
    assert state["status"] == "error" and state["report"] is None
    assert state["error"] == ("Không đọc được tài khoản TCBS, chưa xếp hạng lại: "
                              "TCBS request failed: ReadTimeout")
    assert not any(WARNING in line["text"] for line in runner.log()["lines"])
    states = [step["state"] for step in state["progress"]["steps"]]
    assert states == ["error"] + ["not_run"] * 8


def test_without_a_portfolio_the_account_is_not_read(config, fake, monkeypatch):
    read = []
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: read.append(True))
    runner = CommandRunner()
    runner.start("rank", config, "VN30")
    assert _wait(runner)["status"] == "done"
    assert read == [] and fake.calls[0][1]["book"] is None


@pytest.mark.parametrize("command", ["morning", "evening", "research"])
def test_the_other_commands_still_go_on_without_the_account(tmp_path, config, monkeypatch, command):
    books = []
    reports = tmp_path / "final_reports"
    reports.mkdir()

    def routine(config, basket, book=None, **kwargs):
        books.append(book)
        return SimpleNamespace(day="2026-11-12")

    def analysis(portfolio=None, **kwargs):
        books.append(portfolio)
        (reports / "HPG.VN_2026-11-12_10-00-00.md").write_text("# report")

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", _down)
    monkeypatch.setattr(f"tradingagents.daily.{command}" if command != "research" else "cli.run.run_analysis",
                        routine if command != "research" else analysis)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.evening_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner(portfolio="tcbs")
    runner.start(command, {**config, "final_reports_dir": str(reports)}, "VN30", ticker="HPG.VN")
    assert _wait(runner)["status"] == "done"
    assert books == [None]
    assert any(WARNING in line["text"] for line in runner.log()["lines"])
