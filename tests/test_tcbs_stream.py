"""The TCBS websocket client, on fake connections."""

import base64
import importlib.util
import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tradingagents.dataflows.vendors import tcbs, tcbs_stream

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "office" / "t414"
FAKE_TOKEN = "fake.tcbs.token-for-tests"


def test_stream_addresses():
    assert tcbs_stream.BOARD_URL == "wss://openapi.tcbs.com.vn/ws/thesis/v1/stream/normal"
    assert tcbs_stream.HISTORY_URL == "wss://openapi.tcbs.com.vn/ws/ouranos/v1/stream"


# --- the live check's written results (AC-34) -------------------------------------


def _numbered(text: str) -> dict[int, str]:
    """The items of a numbered list, each with its continuation lines."""
    items = re.findall(r"^(\d)\. (.*(?:\n[ \t]+\S.*)*)", text, flags=re.M)
    return {int(number): " ".join(body.split()) for number, body in items}


def _report_section() -> str:
    text = (DOCS / "report.md").read_text(encoding="utf-8")
    return text.split("## Live check", 1)[1].split("\n## ", 1)[0]


def test_report_answers_each_live_question_or_says_why_not():
    section = _report_section()
    assert re.search(r"\d{4}-\d{2}-\d{2}, \d{2}:\d{2} Hanoi", section)
    assert "symbol" in section.lower()
    assert "live-check.md" in section
    answers = _numbered(section)
    assert sorted(answers) == [1, 2, 3, 4, 5, 6]
    for number, answer in answers.items():
        if "not verified" in answer:
            assert re.search(r"not verified\W+.*(token|session)", answer), number


def test_module_docstring_carries_the_reports_conclusions():
    report = _numbered(_report_section())
    docstring = _numbered(tcbs_stream.__doc__)
    assert sorted(docstring) == [1, 2, 3, 4, 5, 6]
    for number in report:
        assert ("not verified" in docstring[number]) == ("not verified" in report[number]), number


# --- the live check is read-only and leaks nothing (AC-35) ------------------------


def test_task_files_hold_no_token_custody_code_or_account_number():
    secret = re.compile(
        r"eyJ[\w-]{10,}\.[\w-]{10,}"  # a JWT
        r"|ZXlK[A-Za-z0-9+/]{20,}"  # a JWT in base64
        r"|\b105[A-Z]\d{6}\b"  # a custody code
        r"|\b0001\d{6}\b"  # an account number
    )
    files = [p for p in DOCS.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    files += [Path(__file__), Path(tcbs_stream.__file__)]
    for path in files:
        assert not secret.search(path.read_text(encoding="utf-8")), path.name


class _FakeSocket:
    """Accepts the sign-in, after echoing the token back in a frame."""

    def __init__(self, url):
        self.url, self.sent, self.incoming = url, [], []

    def send(self, message):
        self.sent.append(message)
        if message.startswith("d|a|||"):
            self.incoming += [f"d|33|{FAKE_TOKEN} {message[6:]}", 'd|0|{"success": true}']

    def recv(self, timeout=None):
        if self.incoming:
            return self.incoming.pop(0)
        threading.Event().wait(0.001)
        raise TimeoutError

    def close(self):
        pass


@pytest.mark.parametrize("scenario", ["both", "replay", "many"])
def test_probe_only_reads_market_data_and_writes_no_token(scenario, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("t414_probe", DOCS / "probe.py")
    probe = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    spec.loader.exec_module(probe)

    sockets = []

    def connect(url, **kwargs):
        sockets.append(_FakeSocket(url))
        return sockets[-1]

    def no_sign_in(*args):
        raise AssertionError("the live check signed in")

    monkeypatch.setenv("TCBS_TOKEN", FAKE_TOKEN)
    monkeypatch.setattr(tcbs, "sign_in", no_sign_in)
    monkeypatch.setattr(tcbs, "fetch_quote", lambda code: ({"matchPrice": 1}, None))
    monkeypatch.setattr(tcbs, "list_symbols", lambda basket: [{"symbol": "FPT"}, {"symbol": "VCB"}])
    monkeypatch.setattr(probe, "connect", connect)
    monkeypatch.setattr(probe, "time", SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic))

    getattr(probe, scenario)()

    assert sockets
    assert {s.url for s in sockets} <= {tcbs_stream.BOARD_URL, tcbs_stream.HISTORY_URL}
    read_only = ("d|a|||", "d|s|", "d|u|", "d|st|", "d|ut|", "d|r|tk|", "d|p|||", "d|po")
    for socket in sockets:
        assert all(message.startswith(read_only) for message in socket.sent), socket.sent
    written = repr(probe.LINES)
    assert "<redacted>" in written
    assert FAKE_TOKEN not in written
    assert base64.b64encode(FAKE_TOKEN.encode()).decode() not in written
