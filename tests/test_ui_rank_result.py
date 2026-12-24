"""How a ``rank`` run of the web UI ends: its report, its errors, its history and its log.

``rank.run`` is always replaced: no model, no network."""
from __future__ import annotations

import logging
import os
import sys
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from tests.test_ui_progress import RANK_MESSAGES  # noqa: E402
from tests.test_ui_rank_command import _client, _wait  # noqa: E402
from tradingagents.daily import write_parts_dir  # noqa: E402
from tradingagents.ui.progress import StepProgress  # noqa: E402
from tradingagents.ui.runner import CommandRunner  # noqa: E402

pytestmark = pytest.mark.unit

OWN = "VN30_2026-11-12_09-00-00"
UNREADABLE = "Không đọc được quyết định của CIO, không lưu kế hoạch mới; kế hoạch cũ vẫn đang được dùng."


@pytest.fixture
def reports(tmp_path):
    folder = tmp_path / "final_reports"
    folder.mkdir()
    return folder


@pytest.fixture
def config(tmp_path, reports):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db"),
            "final_reports_dir": str(reports)}


def _report(folder, name: str, text: str = "Top 10"):
    path = folder / name
    write_parts_dir(path, f"# {name}", [("I. Decision", "decision", [("CIO", "cio.md", text)])])
    return path


def _ranking(monkeypatch, run):
    monkeypatch.setattr("tradingagents.rank.run", run)


def _returns(monkeypatch, decision=True, report_path=None, messages=RANK_MESSAGES):
    def run(basket, progress, **kwargs):
        for message in messages:
            progress(message)
        return SimpleNamespace(decision=object() if decision else None, report_path=report_path)

    _ranking(monkeypatch, run)


def _run(config, runner=None):
    runner = runner or CommandRunner()
    runner.start("rank", config, "VN30")
    return runner, _wait(runner)


def _states(state):
    return {step["id"]: step["state"] for step in state["progress"]["steps"]}


def _texts(runner):
    return [line["text"] for line in runner.log()["lines"]]


def test_the_report_is_the_folder_this_ranking_wrote_not_the_newest(tmp_path, config, reports, monkeypatch):
    own = _report(reports, OWN)

    def run(basket, progress, **kwargs):
        newer = _report(reports, "VN30_2026-11-12_09-30-00", "someone else's")
        later = datetime.now().timestamp() + 60
        os.utime(newer, (later, later))
        return SimpleNamespace(decision=object(), report_path=own)

    _ranking(monkeypatch, run)
    runner, state = _run(config)

    assert (state["status"], state["report"]) == ("done", OWN)
    response = _client(tmp_path, config, runner).get(f"/api/reports/{state['report']}")
    assert response.status_code == 200
    assert "Top 10" in response.json()["content"]


def test_a_ranking_without_a_report_folder_names_no_other_report(config, reports, monkeypatch):
    def run(basket, progress, **kwargs):
        _report(reports, "VN30_2026-11-12_09-30-00")
        return SimpleNamespace(decision=object(), report_path=None)

    _ranking(monkeypatch, run)
    _, state = _run(config)
    assert (state["status"], state["report"], state["error"]) == ("done", None, None)


@pytest.mark.parametrize("written", [True, False])
def test_an_unreadable_decision_is_an_error(config, reports, monkeypatch, written):
    _returns(monkeypatch, decision=False, report_path=_report(reports, OWN) if written else None)
    runner, state = _run(config)

    assert (state["status"], state["report"]) == ("error", None)
    assert state["error"] == UNREADABLE + (f" Báo cáo tranh luận: {OWN}" if written else "")
    assert _states(state) == dict.fromkeys(_states(state), "done") | {"cio": "error"}
    notes = [line["text"] for line in runner.log()["lines"] if line["note"]]
    assert "Quyết định của CIO lỗi, lệnh đã dừng" in notes
    assert "Viết báo cáo: xong" in notes
    assert "Viết báo cáo lỗi, lệnh đã dừng" not in notes


def test_finishing_with_a_failed_step_marks_only_that_step():
    notes = []
    progress = StepProgress("rank", datetime.now, notes.append)
    for message in RANK_MESSAGES:
        progress.say(message)
    progress.finish("cio")
    steps = {step["id"]: step for step in progress.view()["steps"]}
    assert {i: s["state"] for i, s in steps.items()} == dict.fromkeys(steps, "done") | {"cio": "error"}
    assert steps["cio"]["ended"]
    assert notes[-1] == "Quyết định của CIO lỗi, lệnh đã dừng"
    progress.fail()
    assert notes[-1] == "Quyết định của CIO lỗi, lệnh đã dừng" and notes.count(notes[-1]) == 1
    assert {s["id"]: s["state"] for s in progress.view()["steps"]}["report"] == "done"


def test_a_ranking_that_raises_fails_its_step_and_leaves_the_runner_free(config, monkeypatch):
    def run(basket, progress, **kwargs):
        for message in RANK_MESSAGES[:3]:
            progress(message)
        raise RuntimeError("model is down")

    _ranking(monkeypatch, run)
    runner, state = _run(config)

    assert (state["status"], state["error"], state["report"]) == ("error", "model is down", None)
    assert list(_states(state).values()) == ["done", "done", "error"] + ["not_run"] * 6

    _returns(monkeypatch)
    assert _run(config, runner)[1]["status"] == "done"


def test_card_messages_from_several_threads_keep_the_cards_step(config, monkeypatch):
    symbols = [f"S{i:02d}" for i in range(40)]
    sent, gate = threading.Event(), threading.Event()

    def run(basket, progress, **kwargs):
        for message in RANK_MESSAGES[:4]:
            progress(message)
        barrier = threading.Barrier(8)

        def cards(start):
            barrier.wait(5)
            for symbol in symbols[start::8]:
                progress(f"Card {symbol}")

        threads = [threading.Thread(target=cards, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        sent.set()
        gate.wait(10)
        return SimpleNamespace(decision=object(), report_path=None)

    _ranking(monkeypatch, run)
    runner = CommandRunner()
    runner.start("rank", config, "VN30")
    try:
        assert sent.wait(10)
        state = runner.status()
        assert list(_states(state).values()) == ["done"] * 4 + ["running"] + ["waiting"] * 4
        texts = _texts(runner)
        assert texts.count("Viết thẻ từng mã đang chạy") == 1
        assert {f"Card {symbol}" for symbol in symbols} <= set(texts)
    finally:
        gate.set()
        _wait(runner)


@pytest.mark.parametrize("decision", [True, False])
def test_each_ranking_is_one_entry_of_the_history(config, reports, monkeypatch, decision):
    _returns(monkeypatch, decision=decision, report_path=_report(reports, OWN))
    runner, state = _run(config)

    assert len(runner.history) == 1
    run = runner.history[0]
    assert (run["command"], run["ticker"]) == ("rank", None)
    assert run["began"] == state["began"] and run["ended"] == state["ended"] and run["ended"]
    for key in ("status", "error", "report"):
        assert run[key] == state[key]
    assert run["status"] == ("done" if decision else "error")


@pytest.mark.parametrize("secret", ["105C123456", "0001A123456", "0123456789"])
def test_identifiers_are_hidden_in_the_log_and_the_error(config, monkeypatch, secret):
    def run(basket, progress, **kwargs):
        progress(f"message {secret}")
        print(f"printed {secret}")
        logging.getLogger("tradingagents.rank").warning("logged %s", secret)
        raise RuntimeError(f"refused {secret}")

    _ranking(monkeypatch, run)
    runner, state = _run(config)

    text = "\n".join(_texts(runner))
    for line in ("message ***", "printed ***", "tradingagents.rank: logged ***"):
        assert line in text
    assert secret not in text
    assert state["error"] == "refused ***" == runner.history[0]["error"]


def test_a_secret_key_is_masked_in_the_log_and_the_error(config, monkeypatch):
    secret = "sk-test-abcdefghijklmnop"
    monkeypatch.setenv("OPENAI_API_KEY", secret)

    def run(basket, progress, **kwargs):
        progress(f"message {secret}")
        print(f"printed {secret}")
        print(f"to stderr {secret}", file=sys.stderr)
        logging.getLogger("tradingagents.rank").warning("logged %s", secret)
        raise RuntimeError(f"refused {secret}")

    _ranking(monkeypatch, run)
    runner, state = _run(config)

    text = "\n".join(_texts(runner))
    for line in ("message ••••mnop", "printed ••••mnop", "to stderr ••••mnop", "logged ••••mnop"):
        assert line in text
    assert secret not in text
    assert state["error"] == "refused ••••mnop" == runner.history[0]["error"]


@pytest.mark.parametrize("decision", [True, False])
def test_the_tasks_list_is_the_same_with_a_ranking_in_the_history(tmp_path, config, monkeypatch, decision):
    _returns(monkeypatch, decision=decision)
    runner = CommandRunner()
    client = _client(tmp_path, config, runner)
    before = [task["id"] for task in client.get("/api/tasks").json()["tasks"]]
    _run(config, runner)

    response = client.get("/api/tasks")
    assert response.status_code == 200
    assert [task["id"] for task in response.json()["tasks"]] == before
    assert len(before) == 8


def test_the_debate_report_of_an_unreadable_decision_is_not_in_the_activity(tmp_path, config, reports, monkeypatch):
    name = f"VN30_{datetime.now():%Y-%m-%d_%H-%M-%S}"

    def run(basket, progress, **kwargs):
        return SimpleNamespace(decision=None, report_path=_report(reports, name))

    _ranking(monkeypatch, run)
    runner, _ = _run(config)
    client = _client(tmp_path, config, runner)

    activity = client.get("/api/tasks").json()["activity"]
    assert [a["kind"] for a in activity] == ["run_error", "run_start"]
    assert name in activity[0]["error"]
    assert name in [r["name"] for r in client.get("/api/reports").json()]
