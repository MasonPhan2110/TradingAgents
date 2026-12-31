"""The connection's lock, ``tradingagents stream`` and the thread ``tradingagents ui`` runs beside ScanLoop."""

import logging
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

pytest.importorskip("fastapi")

import tradingagents.ui.app as ui_app  # noqa: E402
from cli import main as cli  # noqa: E402
from tradingagents import default_config, market_stream, settings_store  # noqa: E402
from tradingagents.dataflows.vendors import tcbs  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl"


@pytest.fixture(autouse=True)
def _lock_of_its_own(monkeypatch, tmp_path):
    monkeypatch.setattr(tcbs, "AUTH_FILE", tmp_path / "sign-in" / "tcbs.json")


def _lock_file() -> Path:
    return tcbs.AUTH_FILE.with_name("tcbs-stream.lock")


def _free() -> bool:
    with market_stream.connection_lock() as held:
        return held


def _until(condition, seconds=5.0):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


class FakeStream:
    """Stands for ``MarketStream``: what it was built with, and whether it ran and was closed."""

    made: list = []

    def __init__(self, config, basket="VN30", read_book=None, say=None, wait=None, **_kw):
        self.config, self.basket, self.read_book, self.say, self.wait = config, basket, read_book, say, wait
        self.stopped, self.running = threading.Event(), threading.Event()
        self.closed = self.lock_held = self.fail = None
        type(self).made.append(self)

    def run(self):
        self.lock_held = not _free()
        self.running.set()
        self.stopped.wait(10)

    def stop(self):
        self.stopped.set()

    def close(self):
        self.closed = True


@pytest.fixture
def fake_stream(monkeypatch):
    FakeStream.made = []
    monkeypatch.setattr(market_stream, "MarketStream", FakeStream)
    return FakeStream


# -- the lock -----------------------------------------------------------------


def test_the_lock_sits_beside_the_sign_in_and_holds_nothing():
    with market_stream.connection_lock() as held:
        assert held
        assert _lock_file().is_file() and _lock_file().read_bytes() == b""
        with market_stream.connection_lock() as again:
            assert not again
    assert _free()


HOLDER = """
import sys, time
from pathlib import Path
from tradingagents import market_stream
from tradingagents.dataflows.vendors import tcbs
tcbs.AUTH_FILE = Path(sys.argv[1])
with market_stream.connection_lock() as held:
    print("held" if held else "busy", flush=True)
    time.sleep(60)
"""


def test_the_lock_of_a_killed_process_is_free_at_once():
    child = subprocess.Popen([sys.executable, "-c", HOLDER, str(tcbs.AUTH_FILE)], cwd=ROOT,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "held"
        assert not _free()
        child.send_signal(getattr(signal, "SIGKILL", signal.SIGTERM))
        child.wait(10)
        assert _free()
        assert _lock_file().exists()  # nothing had to be deleted by hand
    finally:
        child.kill()
        child.wait(10)
        child.stdout.close()


# -- the command ----------------------------------------------------------------


def _stream(*args):
    return CliRunner().invoke(cli.app, ["stream", *args])


def test_it_follows_the_vn30_alone_by_default_whatever_the_setting_says(fake_stream, monkeypatch):
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: {"market_stream": False})
    monkeypatch.setattr(FakeStream, "run", lambda self: setattr(self, "lock_held", not _free()))
    result = _stream()
    assert result.exit_code == 0, result.output
    (loop,) = fake_stream.made
    assert (loop.basket, loop.read_book) == ("VN30", None)
    assert loop.lock_held and loop.closed and _free()


def test_it_takes_a_basket_and_an_account(fake_stream, monkeypatch, tmp_path):
    monkeypatch.setattr(FakeStream, "run", lambda self: None)
    assert _stream("hnx-30", "--portfolio", "tcbs").exit_code == 0
    assert fake_stream.made[-1].basket == "HNX30" and fake_stream.made[-1].read_book == tcbs.portfolio
    book = tmp_path / "book.json"
    book.write_text('{"positions": [{"ticker": "HPG", "quantity": 100}]}')
    assert _stream("--portfolio", str(book)).exit_code == 0
    assert [p.ticker for p in fake_stream.made[-1].read_book().positions] == ["HPG"]


def test_an_unknown_basket_exits_1_before_anything_else(fake_stream):
    result = _stream("VN31")
    assert result.exit_code == 1
    assert "Không có rổ VN31" in result.output and "VN30" in result.output
    assert fake_stream.made == [] and not _lock_file().exists()


def test_a_second_stream_says_another_process_holds_the_connection(fake_stream):
    with market_stream.connection_lock():
        result = _stream()
    assert result.exit_code == 1
    assert "Một tiến trình khác đang giữ kết nối TCBS" in " ".join(result.output.split())
    assert fake_stream.made == []


def test_what_the_loop_says_is_printed_as_it_is(fake_stream, monkeypatch):
    monkeypatch.setattr(FakeStream, "run", lambda self: self.say("Theo dõi [bold]FPT"))
    assert "Theo dõi [bold]FPT" in _stream().output


INTERRUPTED = """
import sys, time
from datetime import datetime
from pathlib import Path
from tradingagents import market_stream, rank
from tradingagents.dataflows.vendors import tcbs, tcbs_stream
import cli.main

tcbs.AUTH_FILE = Path(sys.argv[1])
mode = sys.argv[2]
# A Saturday, or a Tuesday in the session.
now = datetime.fromisoformat("2026-12-26T10:00" if mode == "asleep" else "2026-12-29T10:00").replace(tzinfo=rank.HANOI)
rank.hanoi_now = lambda: now
tcbs.token = lambda: None if mode == "sign-in" else "test-token"
tcbs.list_symbols = lambda basket: [{"symbol": "FPT"}]


class Reconnecting:
    signed_in, last_frame_at, sent_token = False, None, None

    def __init__(self, sleep, **_kw):
        self.sleep = sleep

    def records(self):
        print("WAITING", flush=True)
        self.sleep(60)
        return iter(())

    def __getattr__(self, name):
        return lambda *a, **k: None


tcbs_stream.BoardStream = tcbs_stream.HistoryStream = Reconnecting
cli.main.app(["stream"])
"""


@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT cannot be sent to a child on Windows")
@pytest.mark.parametrize(("mode", "marker"), [
    ("asleep", "Ngoài phiên"), ("reconnecting", "WAITING"), ("sign-in", "Chưa đăng nhập TCBS"),
])
def test_ctrl_c_ends_it_with_code_0_and_no_traceback(tmp_path, mode, marker):
    errors = tmp_path / "stderr.txt"
    with open(errors, "w") as stderr:
        child = subprocess.Popen([sys.executable, "-u", "-c", INTERRUPTED, str(tcbs.AUTH_FILE), mode], cwd=ROOT,
                                 stdout=subprocess.PIPE, stderr=stderr, text=True)
    watchdog = threading.Timer(30, child.kill)
    watchdog.start()
    try:
        seen = ""
        while marker not in seen:
            line = child.stdout.readline()
            assert line, seen + errors.read_text()
            seen += line
        assert not _free()  # kept while asleep or waiting
        noise = len(errors.read_text())  # what importing the libraries may have written
        child.send_signal(signal.SIGINT)
        rest, _ = child.communicate(timeout=5)
        assert child.returncode == 0, seen + rest + errors.read_text()
        assert "Traceback" not in seen + rest + errors.read_text()[noise:]
        assert _free()
    finally:
        watchdog.cancel()
        child.kill()
        child.wait(10)


def test_ctrl_c_stops_the_loop_at_its_next_wait_and_a_second_one_is_ignored(fake_stream, monkeypatch):
    before = signal.getsignal(signal.SIGINT)

    def run(self):
        signal.raise_signal(signal.SIGINT)
        assert not self.stopped.is_set()  # nothing is thrown into a pass
        started = time.monotonic()
        self.wait(30)
        assert self.stopped.is_set() and time.monotonic() - started < 1

    def close(self):
        signal.raise_signal(signal.SIGINT)
        self.closed = True

    monkeypatch.setattr(FakeStream, "run", run)
    monkeypatch.setattr(FakeStream, "close", close)
    result = _stream()
    assert result.exit_code == 0, result.output
    assert fake_stream.made[0].closed and _free()
    assert signal.getsignal(signal.SIGINT) is before


# -- the background thread ----------------------------------------------------


def test_the_background_thread_holds_the_lock_and_closes_the_loop_on_stop(fake_stream):
    said = []
    book = object()
    background = market_stream.start_background({"a": 1}, "VN30", book, said.append)
    _until(lambda: fake_stream.made)
    loop = fake_stream.made[0]
    assert loop.running.wait(5)
    assert (loop.config, loop.basket, loop.read_book) == ({"a": 1}, "VN30", book)
    assert background.thread.daemon and loop.lock_held
    background.stop()
    assert not background.thread.is_alive() and loop.closed and _free()


def test_it_waits_for_the_lock_says_so_once_and_takes_it_when_freed(fake_stream, monkeypatch):
    monkeypatch.setattr(market_stream, "_LOCK_RETRY", 0.01)
    tries = []
    real = market_stream.connection_lock

    def counted():
        tries.append(1)
        return real()

    said = []
    with real():
        monkeypatch.setattr(market_stream, "connection_lock", counted)
        background = market_stream.start_background({}, "VN30", None, said.append)
        _until(lambda: len(tries) >= 3)
        assert fake_stream.made == []
    _until(lambda: fake_stream.made)
    assert fake_stream.made[0].running.wait(5)
    background.stop()
    assert len(said) == 1 and "Một tiến trình khác đang giữ kết nối TCBS" in said[0]


def test_stopping_ends_the_wait_for_the_lock_at_once(fake_stream):
    assert market_stream._LOCK_RETRY == 30
    said = []
    with market_stream.connection_lock():
        background = market_stream.start_background({}, "VN30", None, said.append)
        _until(lambda: said)
        started = time.monotonic()
        background.stop()
        assert time.monotonic() - started < 4 and not background.thread.is_alive()
    assert fake_stream.made == []


def test_stop_returns_within_its_limit_when_the_loop_does_not_end(fake_stream, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(FakeStream, "run", lambda self: release.wait(10))
    monkeypatch.setattr(market_stream, "_STOP_WAIT", 0.05)
    background = market_stream.start_background({}, "VN30", None, lambda _: None)
    _until(lambda: fake_stream.made)
    started = time.monotonic()
    background.stop()
    assert time.monotonic() - started < 1
    release.set()
    background.thread.join(5)


def test_a_loop_that_cannot_start_is_told_in_one_masked_line(monkeypatch, caplog):
    def broken(*_a, **_kw):
        raise OSError(f"disk full for 105C123456 with {TOKEN}")

    monkeypatch.setattr(market_stream, "MarketStream", broken)
    said = []
    with caplog.at_level(logging.ERROR):
        background = market_stream.start_background({}, "VN30", None, said.append)
        background.thread.join(5)
    assert len(said) == 1 and "disk full" in said[0] and "\n" not in said[0]
    assert "105C123456" not in said[0] + caplog.text and TOKEN not in said[0] + caplog.text
    assert _free()


# -- the ui command -----------------------------------------------------------


@pytest.fixture
def ui_run(monkeypatch, tmp_path):
    """``cli.ui`` with the server, ScanLoop and the background stream faked."""
    import uvicorn

    from tradingagents.ui import scanloop

    (tmp_path / "index.html").write_text("<html></html>")
    seen = SimpleNamespace(events=[], started=[], config={"results_dir": str(tmp_path), "market_stream": True},
                           fail={})

    def note(event):
        seen.events.append(event)
        if event in seen.fail:
            raise seen.fail[event]

    class FakeLoop:
        def __init__(self, *_a):
            pass

        def start(self):
            note("scan start")

        def stop(self):
            note("scan stop")

    def start_background(config, basket, read_book, say):
        seen.started.append((config, basket, read_book, say))
        note("stream start")
        return SimpleNamespace(stop=lambda: note("stream stop"))

    monkeypatch.setattr(ui_app, "DIST", tmp_path)
    monkeypatch.setattr(socket.socket, "connect_ex", lambda *_a: 1)
    monkeypatch.setattr(uvicorn, "run", lambda *_a, **_kw: note("serve"))
    monkeypatch.setattr(scanloop, "ScanLoop", FakeLoop)
    monkeypatch.setattr(market_stream, "start_background", start_background)
    monkeypatch.setattr(webbrowser, "open", lambda *_a: None)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: seen.config)
    return seen


def _ui():
    return CliRunner().invoke(cli.app, ["ui", "--port", "8799"])


def test_ui_runs_the_stream_beside_the_scan_loop_and_stops_it(ui_run):
    assert _ui().exit_code == 0
    assert ui_run.events == ["scan start", "stream start", "serve", "stream stop", "scan stop"]
    ((config, basket, read_book, _say),) = ui_run.started
    assert (config, basket, read_book) == (ui_run.config, "VN30", tcbs.portfolio)


def test_ui_stops_the_stream_when_the_server_fails(ui_run):
    ui_run.fail["serve"] = RuntimeError("boom")
    assert isinstance(_ui().exception, RuntimeError)
    assert ui_run.events[-2:] == ["stream stop", "scan stop"]


@pytest.mark.parametrize("setting", [{"market_stream": False}, {}])
def test_ui_starts_no_stream_when_off_or_unset(ui_run, setting, tmp_path):
    del ui_run.config["market_stream"]
    ui_run.config.update(setting)
    assert _ui().exit_code == 0
    assert ui_run.events == ["scan start", "serve", "scan stop"]
    assert ui_run.started == [] and not _lock_file().exists()


@pytest.mark.parametrize("failing", ["stream start", "stream stop"])
def test_a_stream_failure_leaves_the_server_and_the_scan_loop_working(ui_run, failing):
    ui_run.fail[failing] = OSError(f"broken for 105C123456 with {TOKEN}")
    result = _ui()
    assert result.exit_code == 0, result.output
    assert "serve" in ui_run.events and ui_run.events[-1] == "scan stop"
    assert "broken" in result.output
    assert "105C123456" not in result.output and TOKEN not in result.output


def test_a_stream_that_cannot_be_imported_leaves_the_server_working(ui_run, monkeypatch):
    import tradingagents

    monkeypatch.delattr(tradingagents, "market_stream")
    monkeypatch.setitem(sys.modules, "tradingagents.market_stream", None)
    result = _ui()
    assert result.exit_code == 0, result.output
    assert ui_run.events == ["scan start", "serve", "scan stop"]
    assert "market_stream" in result.output


# -- the setting ----------------------------------------------------------------


def test_the_setting_is_on_by_default_and_read_as_a_boolean(monkeypatch):
    monkeypatch.delenv("TRADINGAGENTS_MARKET_STREAM", raising=False)
    assert default_config.build_default_config()["market_stream"] is True
    monkeypatch.setenv("TRADINGAGENTS_MARKET_STREAM", "false")
    assert default_config.build_default_config()["market_stream"] is False
    monkeypatch.setenv("TRADINGAGENTS_MARKET_STREAM", "flase")
    with pytest.raises(ValueError, match="TRADINGAGENTS_MARKET_STREAM"):
        default_config.build_default_config()


def test_the_setting_is_listed_and_checked():
    setting = settings_store.SETTINGS["TRADINGAGENTS_MARKET_STREAM"]
    assert setting.group == settings_store.G_DATA and not setting.secret
    setting.validator("false")
    with pytest.raises(ValueError, match="TRADINGAGENTS_MARKET_STREAM"):
        setting.validator("flase")
    assert "#TRADINGAGENTS_MARKET_STREAM=" in (ROOT / ".env.example").read_text(encoding="utf-8")
