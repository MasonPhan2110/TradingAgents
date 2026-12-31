"""The TCBS websocket client, on fake connections.

Where each sample frame comes from, TCBS's documentation being sections 5.2 and
5.10 as read on 2026-12-29:

* id 38: the shape of the real snapshot the live probe received on 2026-12-29
  (docs/office/t417/requirements.md, "Seen live"). TCB's first level and day
  totals are that frame's; its second and third levels and all of VCB, which the
  record of the frame leaves out, are made up.
* ids 3, 4, 5, 17, 22: the documentation's example frame, copied.
* ids 1, 2, 6, 8, 16 and C001, C002S60, C002S900: the documentation's example
  frame, rebuilt from its field names and values (the lines are too long to copy).
"""

import base64
import importlib.util
import inspect
import json
import logging
import re
import socket
import subprocess
import sys
import threading
import time
import tomllib
import traceback
from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime, timedelta, timezone
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import pytest
from websockets.client import ClientProtocol
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosedError, InvalidStatus, InvalidURI
from websockets.frames import Frame, Opcode
from websockets.http11 import Response
from websockets.protocol import OPEN, Protocol, Side
from websockets.sync import client as sync_client
from websockets.uri import parse_uri

from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.dataflows.vendors import tcbs, tcbs_stream

ts = tcbs_stream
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
    for fake in sockets:
        assert all(message.startswith(read_only) for message in fake.sent), fake.sent
    written = repr(probe.LINES)
    assert "<redacted>" in written
    assert FAKE_TOKEN not in written
    assert base64.b64encode(FAKE_TOKEN.encode()).decode() not in written


# --- decoding frames (AC-22 to AC-25, AC-27) --------------------------------------


NOW = datetime(2026, 12, 29, 10, 0, tzinfo=timezone(timedelta(hours=7)))

BID = (
    's|1|{"symbol":"TCB","bidPrice01":"24550","bidPrice02":"24500","bidPrice03":"24450",'
    '"bidQtty01":"137200","bidQtty02":"354000","bidQtty03":"292900"}'
)
ASK = (
    's|2|{"symbol":"TCB","offerPrice01":"24600","offerPrice02":"24650","offerPrice03":"24700",'
    '"offerQtty01":"294000","offerQtty02":"163400","offerQtty03":"743600"}'
)
FOREIGN = 's|3|{"symbol":"HPG","buyForeignQtty":"112400","sellForeignQtty":"17380","room":"1773708397"}'
BAND = 's|4|{"symbol":"VPD","ceilPrice":25000,"floorPrice":24100,"refPrice":24300}'
SESSION = 's|5|{"symbol":"VPD","high":25000,"low":24100,"avg":24300.0,"open":24600}'
MATCH = (
    's|6|{"symbol":"TCB","matchPrice":"24550","matchQtty":"5000","change":200.0,'
    '"changePercent":0.8213552361396304,"totalVolume":"9745500","totalValue":"240774655000"}'
)
INDEX = (
    's|8|{"indexNumber":5,"index":91.43,"change":1.75,"changePercent":1.96,"volume":5.5936E7,'
    '"value":7.287094199E11,"increase":246,"decrease":58,"notChange":63,"session":"5",'
    '"ceilIncrease":19,"floorDecrease":8}'
)
PT_AD = (
    's|16|{"symbol":"VIC124003","price":1.00528E8,"vol":1000.0,"time":"20250808-04:10:33.917",'
    '"status":1,"color":5,"orderId":"92025080800181048","side":"B"}'
)
PT_MATCH = 's|17|{"symbol":"VND","price":23500.0,"vol":200000.0,"val":4.7E9,"time":"10:56:50","color":4,"accumulatedValue":4.7E9}'
HISTORY_MATCH = 's|22|{"symbol":"TCB","time":"14:29:30","matchPrice":"24550","matchQtty":"5000","change":200.0}'
SNAPSHOT = (
    's|38|{"data": [{"symbol": "TCB", "ceilPrice": "18800", "floorPrice": "16400", "refPrice": "17600", '
    '"bidPrice01": "17800", "bidPrice02": "17750", "bidPrice03": "17700", '
    '"bidQtty01": "221600", "bidQtty02": "180500", "bidQtty03": "302100", '
    '"offerPrice01": "17850", "offerPrice02": "17900", "offerPrice03": "17950", '
    '"offerQtty01": "257300", "offerQtty02": "410200", "offerQtty03": "198700", '
    '"matchPrice": "17800", "matchQtty": "200", "change": 200.0, "changePercent": 1.136, '
    '"avg": 17600.0, "high": "17850", "low": "17200", "totalValue": "327544735000", '
    '"totalVolume": "18615600", "buyForeignQtty": "8745100", "sellForeignQtty": "3621275", '
    '"room": "174112875", "open": "17200"}, '
    '{"symbol": "VCB", "ceilPrice": "64200", "floorPrice": "55800", "refPrice": "60000"}], '
    '"tradingDate": "29/12/2026"}'
)
C001 = (
    'C001|TCB|{"symbol":"TCB","closePrice":38600.0,"closeVol":1000.0,"change":1100.0,'
    '"reference":37500.0,"totalTrading":2.42776E7,"totalTradingValue":9.3340061E11,'
    '"timeSec":"1755144180","action":"SD","unitTimeFrame":"60","tradingValue":3.86E7,'
    '"buyUpAcc":1.51419E7,"sellDownAcc":8481600.0,"bidPrice":38600.0,"bidVol":34100.0,'
    '"askPrice":38650.0,"askVol":89600.0,"prevChange":1100.0}'
)
_DEMAND = (
    '{"symbol":"TCB","timeSec":"1755144120","totalBUVol":200.0,"totalBUVolAcc":1.51419E7,'
    '"totalSDVol":49700.0,"totalSDVolAcc":8480600.0,"bsAccRatio":0.6409948,"unitTimeFrame":"%s"}'
)
C002S60 = "C002S60|TCB|" + _DEMAND % "60"
C002S900 = "C002S900|TCB|" + _DEMAND % "900"


def board(frame):
    (record,) = ts.decode_board(frame, NOW)
    return record


def history(frame):
    (record,) = ts.decode_history(frame, NOW)
    return record


def check(record, kind, stream, channel, symbol, **fields):
    assert type(record) is kind
    assert (record.stream, record.channel, record.symbol) == (stream, channel, symbol)
    assert record.received_at == NOW
    assert {name: getattr(record, name) for name in fields} == fields


def test_bid_levels():
    check(board(BID), ts.BidLevels, "board", "1", "TCB",
          prices=(24550, 24500, 24450), volumes=(137200, 354000, 292900))


def test_ask_levels():
    check(board(ASK), ts.AskLevels, "board", "2", "TCB",
          prices=(24600, 24650, 24700), volumes=(294000, 163400, 743600))


def test_foreign_flow():
    check(board(FOREIGN), ts.ForeignFlow, "board", "3", "HPG",
          buy_volume=112400, sell_volume=17380, room=1773708397)


def test_price_band():
    check(board(BAND), ts.PriceBand, "board", "4", "VPD",
          ceiling=25000, floor=24100, reference=24300)


def test_session_prices():
    check(board(SESSION), ts.SessionPrices, "board", "5", "VPD",
          high=25000, low=24100, average=24300, open=24600)


def test_match():
    check(board(MATCH), ts.Match, "board", "6", "TCB",
          price=24550, volume=5000, change=200, change_percent=0.8213552361396304,
          total_volume=9745500, total_value=240774655000)


def test_history_match():
    check(board(HISTORY_MATCH), ts.HistoryMatch, "board", "22", "TCB",
          time="14:29:30", price=24550, volume=5000, change=200)


def test_history_match_without_a_symbol_has_none():
    assert board('s|22|{"time":"09:15:00","matchPrice":"24550"}').symbol is None


def test_index_quote():
    check(board(INDEX), ts.IndexQuote, "board", "8", None,
          index_number=5, index=91.43, change=1.75, change_percent=1.96, volume=55936000,
          value=728709419900, advances=246, declines=58, unchanged=63, session="5",
          ceiling_count=19, floor_count=8)


def test_put_through_advertisement():
    check(board(PT_AD), ts.PutThroughAd, "board", "16", "VIC124003",
          price=100528000, volume=1000, time="20250808-04:10:33.917", status=1, color=5,
          order_id="92025080800181048", side="B")


def test_put_through_match():
    check(board(PT_MATCH), ts.PutThroughMatch, "board", "17", "VND",
          price=23500, volume=200000, value=4700000000, time="10:56:50", color=4,
          accumulated_value=4700000000)


def test_snapshot_list_gives_one_record_per_element():
    first, second = ts.decode_board('s|38|[{"symbol":"TCB","made":"up"},{"symbol":"VCB"}]', NOW)
    check(first, ts.Snapshot, "board", "38", "TCB", raw={"symbol": "TCB", "made": "up"})
    check(second, ts.Snapshot, "board", "38", "VCB")


def test_snapshot_object_keeps_the_json():
    check(board('s|38|{"made":"up"}'), ts.Snapshot, "board", "38", None, raw={"made": "up"})


def test_price_tick():
    check(history(C001), ts.PriceTick, "history", "C001", "TCB",
          price=38600, volume=1000, change=1100, reference=37500, total_volume=24277600,
          total_value=933400610000, time_sec=1755144180, action="SD", unit_time_frame=60,
          value=38600000, buy_up_acc=15141900, sell_down_acc=8481600, bid_price=38600,
          bid_volume=34100, ask_price=38650, ask_volume=89600, prev_change=1100)


@pytest.mark.parametrize(
    "frame, channel, frame_seconds, clear",
    [(C002S60, "C002S60", 60, True), (C002S900, "C002S900", 900, False)],
)
def test_supply_and_demand(frame, channel, frame_seconds, clear):
    check(history(frame), ts.SupplyDemand, "history", channel, "TCB",
          time_sec=1755144120, buy_volume=200, buy_volume_acc=15141900, sell_volume=49700,
          sell_volume_acc=8480600, ratio=0.6409948, unit_time_frame=frame_seconds,
          meaning_clear=clear)


def test_history_symbol_comes_from_the_frame():
    assert history('C001|VCB|{"symbol":"TCB"}').symbol == "VCB"


def test_raw_is_the_json_as_sent_and_records_are_frozen():
    record = board('s|4|{"symbol":"VPD","ceilPrice":"25000","new":[1]}')
    assert record.raw == {"symbol": "VPD", "ceilPrice": "25000", "new": [1]}
    with pytest.raises(FrozenInstanceError):
        record.ceiling = 1


@pytest.mark.parametrize("value", [25.5, "25.5"])
def test_numbers_may_be_sent_as_text(value):
    assert board("s|4|" + json.dumps({"refPrice": value})).reference == 25.5


@pytest.mark.parametrize(
    "value",
    ["null", '""', '"abc"', '"NaN"', '"Infinity"', '"-inf"', "NaN", "Infinity", "1e999",
     "1" + "0" * 400, "true", "[1]", "{}"],
)
def test_unusable_numbers_are_none_and_the_rest_is_kept(value):
    record = board(f's|4|{{"symbol":"VPD","refPrice":{value},"ceilPrice":25000}}')
    assert (record.reference, record.floor, record.ceiling) == (None, None, 25000)


def test_an_unknown_action_is_kept():
    assert history('C001|TCB|{"action":"XX"}').action == "XX"


def test_a_pipe_inside_the_json_and_utf8_bytes():
    frame = 's|38|{"symbol":"TCB","note":"a|b Đ"}'
    assert board(frame).raw["note"] == "a|b Đ"
    assert board(frame.encode()).raw["note"] == "a|b Đ"
    assert history(b'C001|TCB|{"action":"a|b"}').action == "a|b"


@pytest.mark.parametrize(
    "decode, frame",
    [(ts.decode_board, f) for f in (
        "", "hello", "s|1", "x|1|{}", "s|1|", "s|1|{bad", 's|1|{"symbol":"TC', "s|1|[]",
        "s|1|5", 's|38|"a"', "s|38|[1]", b"\xff\xfe", "s|1|" + "[" * 100_000,
    )]
    + [(ts.decode_history, f) for f in (
        "", "hello", "C001|TCB", "C001||{}", "C001|TCB|", "C001|TCB|{bad", "C001|TCB|[{}]",
        "C001|TCB|null", b"\xff",
    )],
)
def test_malformed_frames(decode, frame):
    with pytest.raises(ts.MalformedFrame):
        decode(frame, NOW)


@pytest.mark.parametrize(
    "decode, frame",
    [(ts.decode_board, "s|99|{}"), (ts.decode_board, "s|C001|{}"),
     (ts.decode_history, "C999|TCB|{}"), (ts.decode_history, "1|TCB|{}")],
)
def test_unknown_frames(decode, frame):
    with pytest.raises(ts.UnknownFrame):
        decode(frame, NOW)


def test_websockets_is_a_dependency_new_enough_to_turn_pings_off():
    from websockets.sync.client import connect

    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert "websockets>=15.0,<18" in project["project"]["dependencies"]
    assert "ping_interval" in inspect.signature(connect).parameters


def test_importing_the_module_opens_no_connection():
    script = (
        "import socket, sys\n"
        "def refuse(*args, **kwargs): sys.exit('a connection was opened')\n"
        "socket.socket.connect = socket.socket.connect_ex = refuse\n"
        "socket.create_connection = socket.getaddrinfo = refuse\n"
        "import tradingagents.dataflows.vendors.tcbs_stream\n"
    )
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


# --- every kind of record (AC-24, AC-25) ------------------------------------------


BOARD_FRAMES = [BID, ASK, FOREIGN, BAND, SESSION, MATCH, HISTORY_MATCH, INDEX, PT_AD, PT_MATCH]
HISTORY_FRAMES = [C001, C002S60, C002S900]


@pytest.mark.parametrize(
    "decode, frame",
    [(ts.decode_board, f) for f in BOARD_FRAMES] + [(ts.decode_history, f) for f in HISTORY_FRAMES],
)
def test_every_record_keeps_the_time_it_was_given_and_the_json(decode, frame):
    received = datetime(2026, 12, 29, 3, 0, 1, tzinfo=UTC)
    (record,) = decode(frame, received)
    assert record.received_at is received
    assert record.raw == json.loads(frame.split("|", 2)[2])


def _numeric_values(record):
    """The numeric fields of a record, the three of each price level apart."""
    for field in fields(record):
        value = getattr(record, field.name)
        if field.type == "float | None" or field.type == float | None:
            yield field.name, value
        elif field.name in ("prices", "volumes"):
            yield from ((f"{field.name}[{i}]", level) for i, level in enumerate(value))


@pytest.mark.parametrize("unusable", [..., None, "", "n/a", "NaN", "Infinity", float("nan"), float("inf")])
@pytest.mark.parametrize(
    "decode, frame",
    [(ts.decode_board, f) for f in BOARD_FRAMES] + [(ts.decode_history, f) for f in HISTORY_FRAMES],
)
def test_no_numeric_field_of_any_record_turns_unusable_into_a_number(decode, frame, unusable):
    prefix, channel, text = frame.split("|", 2)
    sent = {} if unusable is ... else dict.fromkeys(json.loads(text), unusable)
    (record,) = decode(f"{prefix}|{channel}|{json.dumps(sent)}", NOW)
    numbers = dict(_numeric_values(record))
    assert numbers
    assert numbers == dict.fromkeys(numbers)


# --- the fake connection, clock and wait function (shared by the client's tests) ---


ACCEPTED = 'd|0|{"success": true}'
REFUSED = 'd|0|{"success": false, "error_code": "211110"}'
BOTH_STREAMS = [(ts.BoardStream, ts.BOARD_URL, "d|p|||", BID),
                (ts.HistoryStream, ts.HISTORY_URL, "d|po", C001)]


class Clock:
    """Fake time: it moves only when a fake ``recv`` or ``sleep`` waits."""

    def __init__(self):
        self.time, self.sleeps = 0.0, []

    def monotonic(self):
        return self.time

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.time += seconds


class FakeConnection:
    """One scripted connection.

    ``script`` holds ``(seconds after the previous one, item)``, or a bare item that
    is there at once. An item is a frame, an exception ``recv`` raises, or a
    function ``recv`` calls. After the last item the server is silent.
    """

    def __init__(self, clock, *script):
        self.clock = clock
        self.script = [list(s) if isinstance(s, tuple) else [0.0, s] for s in script]
        self.sent, self.sent_at, self.closes, self.send_error = [], [], 0, None

    def send(self, message):
        if self.send_error:
            raise self.send_error
        self.sent.append(message)
        self.sent_at.append(self.clock.time)

    def recv(self, timeout, decode=None):  # ``decode``: as the library's connection takes it
        assert timeout > 0 and self.clock.time < 3600, "the client would wait for ever"
        if not self.script or self.script[0][0] > timeout:
            if self.script:
                self.script[0][0] -= timeout
            self.clock.time += timeout
            raise TimeoutError
        delay, item = self.script.pop(0)
        self.clock.time += delay
        if callable(item):
            item()
            raise TimeoutError
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self):
        self.closes += 1


def fake_stream(cls=ts.BoardStream, *script, sign_in=(ACCEPTED,), **kwargs):
    """``(stream, connection, addresses connected to)`` on fake time."""
    clock = Clock()
    connection = FakeConnection(clock, *sign_in, *script)
    urls = []

    def connect(url):
        urls.append(url)
        return connection

    options = {"connect": connect, "now": lambda: NOW, "monotonic": clock.monotonic,
               "sleep": clock.sleep, **kwargs}
    return cls(**options), connection, urls


@pytest.fixture
def signed_in(monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", FAKE_TOKEN)


# --- connecting and signing in (AC-2, AC-6, AC-7) ---------------------------------


AUTH = "d|a|||" + base64.b64encode(FAKE_TOKEN.encode("utf-8")).decode("ascii")


@pytest.mark.parametrize("cls, url, ping, frame", BOTH_STREAMS)
def test_the_sign_in_is_the_first_message_and_waits_for_the_answer(signed_in, cls, url, ping, frame):
    seen = []
    stream, connection, urls = fake_stream(
        cls, frame, sign_in=("d|33|15", (1.0, lambda: seen.extend(connection.sent)), ACCEPTED))
    record = next(stream.records())
    assert urls == [url]
    assert seen == [AUTH] == connection.sent[:1]
    assert record.raw == json.loads(frame.split("|", 2)[2])
    assert record.received_at == NOW


def test_the_sign_in_message_is_exact(monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", "abc.def")
    stream, connection, _ = fake_stream(ts.BoardStream, BID)
    next(stream.records())
    assert connection.sent[0] == "d|a|||YWJjLmRlZg=="


@pytest.mark.parametrize("token", [None, ""])
def test_without_a_token_no_connection_is_opened(monkeypatch, token):
    monkeypatch.setattr(tcbs, "token", lambda: token)
    stream, _, urls = fake_stream()
    with pytest.raises(ts.VendorNotConfiguredError) as error:
        next(stream.records())
    assert str(error.value) == tcbs.LOGIN_HINT
    assert urls == []


def test_the_token_is_read_when_the_connection_is_made(monkeypatch):
    stream, connection, _ = fake_stream(ts.BoardStream, BID)
    monkeypatch.setenv("TCBS_TOKEN", "abc.def")
    next(stream.records())
    assert connection.sent[0] == "d|a|||YWJjLmRlZg=="


@pytest.mark.parametrize("cls", [ts.BoardStream, ts.HistoryStream])
@pytest.mark.parametrize("url", ["ws://openapi.tcbs.com.vn/x", "https://openapi.tcbs.com.vn/x", ""])
def test_an_address_that_is_not_wss_is_refused_before_the_token_is_read(monkeypatch, cls, url):
    def no_token():
        raise AssertionError("the token was read")

    monkeypatch.setattr(tcbs, "token", no_token)
    with pytest.raises(ValueError, match="wss://"):
        fake_stream(cls, url=url)


def test_tcbs_base_url_does_not_move_the_streams(signed_in, monkeypatch):
    monkeypatch.setenv("TCBS_BASE_URL", "http://localhost:1")
    stream, _, urls = fake_stream(ts.BoardStream, BID)
    next(stream.records())
    assert urls == [ts.BOARD_URL]


def test_the_real_connection_has_no_automatic_ping_takes_large_messages_and_does_not_log(
        signed_in, monkeypatch, caplog):
    calls = []
    connection = FakeConnection(Clock(), ACCEPTED, BID)

    def library_connect(url, **kwargs):
        calls.append((url, kwargs))
        return connection

    monkeypatch.setattr(sync_client, "connect", library_connect)
    stream = ts.BoardStream()
    next(stream.records())
    stream.close()
    assert connection.closes == 1

    ((url, kwargs),) = calls
    assert url == ts.BOARD_URL
    assert kwargs["ping_interval"] is None
    assert kwargs["max_size"] >= 16 * 1024 * 1024
    caplog.set_level("DEBUG")
    wire = Protocol(Side.CLIENT, state=OPEN, logger=kwargs["logger"])
    wire.send_frame(Frame(Opcode.TEXT, connection.sent[0].encode()))
    assert caplog.records == []
    assert kwargs["logger"] not in logging.Logger.manager.loggerDict.values()
    assert kwargs["logger"].parent is None


def test_the_clock_is_timezone_aware_by_default(signed_in):
    connection = FakeConnection(Clock(), ACCEPTED, BID)
    record = next(ts.BoardStream(connect=lambda url: connection).records())
    assert record.received_at.utcoffset() is not None


# --- a refused or lost connection -------------------------------------------------


def _everything_said(error, stream, caplog) -> str:
    return "".join(traceback.format_exception(error)) + repr(error) + repr(stream) + caplog.text


def _assert_no_token(said):
    assert FAKE_TOKEN not in said
    assert AUTH[6:] not in said


@pytest.mark.parametrize("answer, code", [
    (REFUSED, "211110"),
    ("d|0|" + json.dumps({"error": f"expired {FAKE_TOKEN}"}), None),
    ("d|0|" + json.dumps({"success": False, "error_code": AUTH[6:], "message": f"bad {FAKE_TOKEN}"}), None),
    ("d|0|" + json.dumps({"error": {"code": 401, "message": FAKE_TOKEN}}), "401"),
])
def test_a_refused_token_is_a_configuration_error_that_does_not_repeat_it(signed_in, caplog, answer, code):
    caplog.set_level("DEBUG")
    stream, connection, urls = fake_stream(sign_in=(answer,))
    with pytest.raises(ts.VendorNotConfiguredError, match="tradingagents login tcbs") as error:
        next(stream.records())
    if code:
        assert code in str(error.value)
    assert error.value.__context__ is None
    assert connection.closes == 1
    assert urls == [ts.BOARD_URL]
    assert connection.sent == [AUTH]
    _assert_no_token(_everything_said(error.value, stream, caplog))


def test_a_token_refused_later_in_the_session_ends_it_too(signed_in):
    stream, connection, urls = fake_stream(ts.HistoryStream, C001, REFUSED)
    reader = stream.records()
    next(reader)
    with pytest.raises(ts.VendorNotConfiguredError, match="tradingagents login tcbs"):
        next(reader)
    assert connection.closes == 1
    assert len(urls) == 1


@pytest.mark.parametrize("broken", ["connect", "send", "sign-in", "reading", "keepalive"])
def test_a_lost_connection_is_unavailable_and_does_not_repeat_the_token(signed_in, caplog, broken):
    caplog.set_level("DEBUG")
    loss = OSError(f"broke while sending {AUTH} for {FAKE_TOKEN}")

    def refuse(url):
        raise InvalidURI(FAKE_TOKEN, AUTH)

    stream, connection, _ = fake_stream(**({"connect": refuse} if broken == "connect" else {}))
    if broken == "send":
        connection.send_error = loss
    elif broken == "sign-in":
        connection.script = [[0.0, loss]] * 11
    elif broken == "reading":
        connection.script += [[0.0, ConnectionClosedError(None, None)], [0.0, loss]] * 11
    elif broken == "keepalive":
        connection.script.append([0.0, lambda: setattr(connection, "send_error", loss)])
    with pytest.raises(ts.VendorUnavailableError) as error:
        next(stream.records())
    assert error.value.__context__ is None
    assert connection.closes == (0 if broken == "connect" else 11)
    _assert_no_token(_everything_said(error.value, stream, caplog))


def test_no_answer_to_the_sign_in_within_ten_seconds_is_a_lost_connection(signed_in):
    stream, connection, _ = fake_stream(sign_in=("d|33|15",))
    with pytest.raises(ts.VendorUnavailableError):
        next(stream.records())
    # eleven attempts of ten seconds each, and the waits between them
    assert connection.clock.time == pytest.approx(11 * 10 + sum(WAITS))
    assert connection.sent == [AUTH] * 11


# --- keeping the connection alive (AC-13 to AC-15) --------------------------------


@pytest.mark.parametrize("every", [None, 0.1])
@pytest.mark.parametrize("cls, url, ping, frame", BOTH_STREAMS)
def test_keepalives_are_never_more_than_two_seconds_apart(signed_in, cls, url, ping, frame, every):
    traffic = [(every, "d|34|1")] * 200 if every else []
    stream, connection, _ = fake_stream(cls, *traffic)
    connection.script.append([0.0 if every else 20.0, frame])
    next(stream.records())
    assert set(connection.sent[1:]) == {ping}
    times = connection.sent_at + [connection.clock.time]
    assert times[-1] >= 20 - 1e-6
    assert max(later - earlier for earlier, later in pairwise(times)) <= 2


def test_ten_silent_minutes_keep_the_same_connection(signed_in):
    stream, connection, urls = fake_stream(ts.BoardStream, (600.0, BID))
    assert next(stream.records()).symbol == "TCB"
    assert len(urls) == 1
    assert connection.closes == 0


def test_the_keepalive_warning_is_logged_and_is_not_a_bad_frame(signed_in, caplog):
    stream, _, _ = fake_stream(ts.BoardStream, "d|33|15", BID)
    assert next(stream.records()).channel == "1"
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert "15" in caplog.text
    assert (stream.unknown_frames, stream.malformed_frames) == (0, 0)


def test_other_control_frames_are_ignored(signed_in, caplog):
    controls = ["d|34|1", "d|p|||", b"d|34|1", "d|99|not json", "d|", 'd|35|{"success": true}']
    stream, _, _ = fake_stream(ts.BoardStream, *controls, BID)
    assert next(stream.records()).channel == "1"
    assert caplog.records == []
    assert (stream.unknown_frames, stream.malformed_frames) == (0, 0)


def test_a_failed_subscription_warns_and_reading_goes_on(signed_in, caplog):
    failed = "d|34|" + json.dumps({"success": False, "error_code": "123", "message": f"no {FAKE_TOKEN}"})
    stream, _, _ = fake_stream(ts.BoardStream, failed, BID)
    assert next(stream.records()).channel == "1"
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert "123" in caplog.text
    assert FAKE_TOKEN not in caplog.text
    assert (stream.unknown_frames, stream.malformed_frames) == (0, 0)


# --- bad frames (AC-28) -----------------------------------------------------------


NOT_UTF8 = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")


@pytest.mark.parametrize("cls, bad, unknown, malformed", [
    (ts.BoardStream, "", 0, 1),
    (ts.BoardStream, "hello", 0, 1),
    (ts.BoardStream, 's|1|{"symbol":', 0, 1),
    (ts.BoardStream, "s|1|[1]", 0, 1),
    (ts.BoardStream, b"s|1|\xff", 0, 1),
    (ts.BoardStream, NOT_UTF8, 0, 1),
    (ts.BoardStream, "s|99|{}", 1, 0),
    (ts.HistoryStream, "C001|TCB", 0, 1),
    (ts.HistoryStream, "C999|TCB|{}", 1, 0),
])
def test_a_bad_frame_is_counted_and_the_next_one_still_arrives(signed_in, cls, bad, unknown, malformed):
    good = BID if cls is ts.BoardStream else C001
    stream, connection, urls = fake_stream(cls, bad, good.encode("utf-8"))
    assert next(stream.records()).symbol == "TCB"
    assert (stream.unknown_frames, stream.malformed_frames) == (unknown, malformed)
    assert len(urls) == 1
    assert connection.closes == 0


# --- closing (AC-16) --------------------------------------------------------------


@pytest.mark.parametrize("cls, url, ping, frame", BOTH_STREAMS)
def test_closing_ends_the_reading_loop_without_an_error(signed_in, cls, url, ping, frame):
    stream, connection, urls = fake_stream(cls, frame, frame)
    records = []
    for record in stream.records():
        records.append(record)
        stream.close()
    stream.close()
    assert len(records) == 1
    assert connection.closes == 1
    assert len(urls) == 1
    assert list(stream.records()) == []


@pytest.mark.parametrize("during", ["reading", "sign-in", "loss"])
def test_closing_while_waiting_ends_the_loop(signed_in, during):
    stream, connection, urls = fake_stream()

    def close():
        stream.close()
        if during == "loss":
            connection.script.insert(0, [0.0, ConnectionClosedError(None, None)])

    if during == "sign-in":
        connection.script = [[0.0, close]]
    else:
        connection.script.append([5.0, close])
    assert list(stream.records()) == []
    assert connection.closes == 1
    assert len(urls) == 1


def test_closing_before_connecting_is_harmless(signed_in):
    stream, _, urls = fake_stream()
    stream.close()
    stream.close()
    assert list(stream.records()) == []
    assert urls == []


def test_a_with_block_that_raises_closes_the_connection(signed_in):
    stream, connection, _ = fake_stream(ts.BoardStream, BID)
    with pytest.raises(RuntimeError), stream as entered:
        assert entered is stream
        next(stream.records())
        raise RuntimeError("the caller failed")
    assert connection.closes == 1


def test_an_error_while_closing_the_connection_is_ignored(signed_in):
    stream, connection, _ = fake_stream(ts.BoardStream, BID)
    next(stream.records())

    def broken():
        raise OSError("already gone")

    connection.close = broken
    stream.close()


def test_reading_can_stop_and_go_on_on_the_same_connection(signed_in):
    stream, _, urls = fake_stream(ts.BoardStream, BID, ASK)
    assert next(stream.records()).channel == "1"
    assert next(stream.records()).channel == "2"
    assert len(urls) == 1


@pytest.mark.parametrize("cls, url, ping, frame", BOTH_STREAMS)
def test_keepalives_go_out_between_data_frames_arriving_every_tenth_of_a_second(
        signed_in, cls, url, ping, frame):
    stream, connection, _ = fake_stream(cls, *[(0.1, frame)] * 200)
    reader = stream.records()
    for _ in range(200):
        next(reader)
    assert set(connection.sent[1:]) == {ping}
    times = connection.sent_at + [connection.clock.time]
    assert times[-1] >= 20 - 1e-6
    assert max(later - earlier for earlier, later in pairwise(times)) <= 2


# --- subscribing (AC-1, AC-8 to AC-12, AC-26, AC-29) ------------------------------


ALL_STOCK = ["bp", "bi", "tm", "mp", "op", "fe", "tmh"]
ALL_HISTORY = ["C001", "C002S60", "C002S900"]
TMH_UNNAMED = 's|22|{"time":"14:29:30","matchPrice":"24550","matchQtty":"5000"}'


def sent_requests(connection):
    """What was sent after the sign-in, keepalives aside."""
    return [m for m in connection.sent[1:] if m not in ("d|p|||", "d|po")]


def sign_in_stream(cls=ts.BoardStream, *frames):
    """A stream that has signed in and read one data frame; ``frames`` come after it."""
    first = BID if cls is ts.BoardStream else C001
    stream, connection, _ = fake_stream(cls, first, *frames)
    reader = stream.records()
    next(reader)
    return stream, connection, reader


BOARD_REQUESTS = [
    (lambda s: s.subscribe(["FPT", "VCB"], ALL_STOCK), "d|s|tk|bp+bi+tm+mp+op+fe+tmh|FPT,VCB"),
    (lambda s: s.subscribe(["FPT", "VCB"], ["tm", "bp"]), "d|s|tk|tm+bp|FPT,VCB"),
    (lambda s: s.subscribe_indices([1, 2]), "d|s|si|rt|1,2"),
    (lambda s: s.subscribe_put_through([1, 2, 3]), "d|s|pt|ptm+ptb+pts|1,2,3"),
    (lambda s: s.request_snapshot(["TCB", "VCB"]), "d|r|tk||TCB,VCB"),
    # section 5.2's own unsubscribe
    (lambda s: s.unsubscribe(["TCB", "VCB"], ["bp", "bi", "tm", "mp", "op", "fe"]),
     "d|u|tk|bp+bi+tm+mp+op+fe|TCB,VCB"),
]


@pytest.mark.parametrize("request_, message", BOARD_REQUESTS)
def test_a_board_request_on_a_signed_in_stream_is_sent_at_once(signed_in, request_, message):
    stream, connection, _ = sign_in_stream()
    request_(stream)
    assert sent_requests(connection) == [message]


def test_requests_made_before_the_sign_in_go_out_right_after_it(signed_in):
    seen = []
    stream, connection, _ = fake_stream(
        ts.BoardStream, BID, sign_in=((1.0, lambda: seen.extend(connection.sent)), ACCEPTED))
    for request_, _message in (BOARD_REQUESTS[0], *BOARD_REQUESTS[2:5]):
        request_(stream)
    assert connection.sent == []
    next(stream.records())
    assert seen == [AUTH]
    assert connection.sent == [
        AUTH,
        "d|s|tk|bp+bi+tm+mp+op+fe+tmh|FPT,VCB",
        "d|s|si|rt|1,2",
        "d|s|pt|ptm+ptb+pts|1,2,3",
        "d|r|tk||TCB,VCB",
    ]


@pytest.mark.parametrize("not_an_acceptance", [
    "d|33|15", "d|34|1", 'd|34|{"success": true}', "d|p|||", "d|0|{}", "d|0|not json",
    'd|0|{"success": "true"}', BID,
])
def test_nothing_requested_is_sent_before_the_sign_in_is_accepted(signed_in, not_an_acceptance):
    stream, connection, _ = fake_stream(sign_in=(not_an_acceptance,))
    stream.subscribe(["FPT"], ["tm"])
    stream.request_snapshot(["FPT"])
    with pytest.raises(ts.VendorUnavailableError):  # no answer in ten seconds
        next(stream.records())
    assert set(connection.sent) == {AUTH}


def test_nothing_requested_is_sent_when_the_token_is_refused(signed_in):
    stream, connection, _ = fake_stream(sign_in=(REFUSED,))
    stream.subscribe(["FPT"], ["tm"])
    stream.request_snapshot(["FPT"])
    with pytest.raises(ts.VendorNotConfiguredError):
        next(stream.records())
    assert connection.sent == [AUTH]


def test_history_subscribe_and_unsubscribe(signed_in):
    stream, connection, _ = sign_in_stream(ts.HistoryStream)
    stream.subscribe(["FPT", "VCB"], ALL_HISTORY)
    stream.unsubscribe(["FPT", "VCB"], ALL_HISTORY)
    stream.subscribe(["FPT"])
    assert sent_requests(connection) == [
        "d|st|C001+C002S60+C002S900|FPT,VCB",
        "d|ut|C001+C002S60+C002S900|FPT,VCB",
        "d|st|C001+C002S60|FPT",
    ]


def test_symbols_are_normalised_and_sent_once(signed_in):
    stream, connection, _ = sign_in_stream()
    stream.subscribe(["fpt", "VCB", "FPT.VN", "FPT"], ["tm", "tm"])
    stream.request_snapshot(iter(["vcb.hm", "VCB"]))
    stream.subscribe_indices([1, "1", 2])
    assert sent_requests(connection) == ["d|s|tk|tm|FPT,VCB", "d|r|tk||VCB", "d|s|si|rt|1,2"]


NOT_A_STOCK = ["AAPL.US", "VNINDEX", "^FPT", "VN30F1M", "FP|T", ""]


@pytest.mark.parametrize("symbol", NOT_A_STOCK)
@pytest.mark.parametrize("cls, method, channels", [
    (ts.BoardStream, "subscribe", ["tm"]),
    (ts.BoardStream, "unsubscribe", ["tm"]),
    (ts.BoardStream, "request_snapshot", None),
    (ts.HistoryStream, "subscribe", ["C001"]),
    (ts.HistoryStream, "unsubscribe", ["C001"]),
])
def test_a_symbol_that_is_not_a_stock_sends_nothing(signed_in, cls, method, channels, symbol):
    stream, connection, _ = sign_in_stream(cls)
    arguments = [["FPT", symbol]] + ([channels] if channels else [])
    with pytest.raises(NoMarketDataError):
        getattr(stream, method)(*arguments)
    assert sent_requests(connection) == []
    assert stream._subscriptions() == []


@pytest.mark.parametrize("cls, method, arguments", [
    (ts.BoardStream, "subscribe", ([], ["tm"])),
    (ts.BoardStream, "subscribe", (["FPT"], [])),
    (ts.BoardStream, "subscribe", (["FPT"], ["tm", "nope"])),
    (ts.BoardStream, "subscribe", (["FPT"], ["C001"])),
    (ts.BoardStream, "subscribe", (["FPT"], ["rt"])),
    (ts.BoardStream, "subscribe", (["FPT"], "tm")),
    (ts.BoardStream, "subscribe", ("FPT", ["tm"])),
    (ts.BoardStream, "unsubscribe", ([], ["tm"])),
    (ts.BoardStream, "unsubscribe", (["FPT"], [])),
    (ts.BoardStream, "unsubscribe", (["FPT"], ["C001"])),
    (ts.BoardStream, "request_snapshot", ([],)),
    (ts.BoardStream, "subscribe_indices", ([],)),
    (ts.BoardStream, "subscribe_indices", ([1, "2|3"],)),
    (ts.BoardStream, "subscribe_put_through", ([],)),
    (ts.BoardStream, "subscribe_put_through", ("12",)),
    (ts.HistoryStream, "subscribe", ([],)),
    (ts.HistoryStream, "subscribe", (["FPT"], [])),
    (ts.HistoryStream, "subscribe", (["FPT"], ["tm"])),
    (ts.HistoryStream, "subscribe", (["FPT"], ["C001", "C999"])),
    (ts.HistoryStream, "unsubscribe", (["FPT"], ["tmh"])),
])
def test_an_empty_list_or_a_wrong_channel_sends_nothing(signed_in, cls, method, arguments):
    stream, connection, _ = sign_in_stream(cls)
    with pytest.raises(ValueError):
        getattr(stream, method)(*arguments)
    assert sent_requests(connection) == []
    assert stream._subscriptions() == []


def test_the_active_subscriptions_are_what_was_not_unsubscribed(signed_in):
    stream, _, _ = fake_stream()
    stream.subscribe(["FPT", "VCB"], ["bp", "tm", "tmh"])
    stream.subscribe_indices([1])
    stream.subscribe_put_through([1])
    stream.request_snapshot(["TCB"])
    stream.unsubscribe(["FPT"], ["tm"])
    assert stream._subscriptions() == [
        (["bp", "tmh"], ["FPT", "VCB"]),
        (["tm"], ["VCB"]),
        (["rt"], ["1"]),
        (["ptm", "ptb", "pts"], ["1"]),
    ]


def test_what_was_unsubscribed_before_the_sign_in_is_not_sent(signed_in):
    stream, connection, _ = fake_stream(ts.HistoryStream, C001)
    stream.subscribe(["FPT", "VCB"])
    stream.unsubscribe(["FPT"], ["C001", "C002S60"])
    next(stream.records())
    assert sent_requests(connection) == ["d|st|C001+C002S60|VCB"]


def test_a_snapshot_is_sent_only_once(signed_in):
    stream, connection, _ = fake_stream(ts.BoardStream, BID)
    stream.subscribe(["FPT"], ["tm"])
    stream.request_snapshot(["TCB"])
    next(stream.records())
    stream._drop()  # the next read opens a new connection and signs in again
    connection.script = [[0.0, ACCEPTED], [0.0, BID]]
    connection.sent.clear()
    next(stream.records())
    assert connection.sent == [AUTH, "d|s|tk|tm|FPT"]


def test_a_request_that_cannot_be_sent_ends_as_a_lost_connection(signed_in):
    stream, connection, reader = sign_in_stream()
    connection.send_error = OSError(f"broke while sending for {FAKE_TOKEN}")
    stream.subscribe(["FPT"], ["tm"])  # no error here: it is the reading that reports it
    with pytest.raises(ts.VendorUnavailableError) as error:
        next(reader)
    assert FAKE_TOKEN not in str(error.value)
    assert stream._subscriptions() == [(["tm"], ["FPT"])]


@pytest.mark.parametrize("before_sign_in", [True, False])
def test_tmh_without_a_symbol_takes_the_only_one_subscribed(signed_in, before_sign_in):
    if before_sign_in:
        stream, _, _ = fake_stream(ts.BoardStream, TMH_UNNAMED)
        stream.subscribe(["tcb"], ["tmh"])
        reader = stream.records()
    else:
        stream, _, reader = sign_in_stream(ts.BoardStream, TMH_UNNAMED)
        stream.subscribe(["tcb"], ["tmh"])
    record = next(reader)
    assert (record.channel, record.symbol) == ("22", "TCB")
    assert "symbol" not in record.raw


@pytest.mark.parametrize("requests", [
    [],
    [("subscribe", ["TCB"], ["tm"])],
    [("subscribe", ["TCB", "VCB"], ["tmh"])],
    [("subscribe", ["TCB"], ["tmh"]), ("subscribe", ["VCB"], ["tmh"])],
    [("subscribe", ["TCB"], ["tmh"]), ("unsubscribe", ["TCB"], ["tmh"]),
     ("subscribe", ["VCB"], ["tmh"])],
])
def test_tmh_without_a_symbol_is_not_guessed(signed_in, requests):
    stream, _, reader = sign_in_stream(ts.BoardStream, TMH_UNNAMED)
    for method, symbols, channels in requests:
        getattr(stream, method)(symbols, channels)
    assert next(reader).symbol is None


def test_tmh_stops_taking_a_symbol_once_a_second_one_is_subscribed(signed_in):
    stream, _, reader = sign_in_stream(ts.BoardStream, TMH_UNNAMED, TMH_UNNAMED)
    stream.subscribe(["TCB"], ["tmh"])
    stream.subscribe(["tcb.vn"], ["tm", "tmh"])  # the same code again is still one
    assert next(reader).symbol == "TCB"
    stream.subscribe(["VCB"], ["tmh"])
    assert next(reader).symbol is None


def test_a_new_connection_forgets_the_tmh_symbols_of_the_old_one(signed_in):
    stream, connection, reader = sign_in_stream()
    stream.subscribe(["TCB"], ["tmh"])
    stream.unsubscribe(["TCB"], ["tmh"])
    stream.subscribe(["VCB"], ["tmh"])
    stream._drop()
    connection.script = [[0.0, ACCEPTED], [0.0, TMH_UNNAMED]]
    assert next(stream.records()).symbol == "VCB"


def test_tmh_that_names_its_symbol_keeps_it(signed_in):
    stream, _, reader = sign_in_stream(ts.BoardStream, HISTORY_MATCH)
    stream.subscribe(["VCB"], ["tmh"])
    assert next(reader).symbol == "TCB"


def test_a_refused_subscription_warns_and_reading_goes_on(signed_in, caplog):
    stream, connection, reader = sign_in_stream(ts.BoardStream, 'd|34|{"success": false}', ASK)
    stream.subscribe(["FPT"], ["tm"])
    assert next(reader).channel == "2"
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert connection.closes == 0
    assert (stream.unknown_frames, stream.malformed_frames) == (0, 0)


# --- the library's own connection, over a local socket pair (no network) ----------


@pytest.mark.parametrize("opcode", [Opcode.TEXT, Opcode.BINARY])
def test_bytes_that_are_not_utf8_are_skipped_on_the_same_real_connection(
        signed_in, monkeypatch, opcode):
    ours, server = socket.socketpair()
    connections = []

    def library_connect(url, **kwargs):
        protocol = ClientProtocol(parse_uri(url), state=OPEN, max_size=kwargs["max_size"],
                                  logger=kwargs["logger"])
        connections.append(sync_client.ClientConnection(
            ours, protocol, ping_interval=kwargs["ping_interval"], close_timeout=0.1))
        # There is no handshake here; without a response the library rejects every frame.
        connections[-1].response = Response(101, "Switching Protocols", Headers())
        for frame in (Frame(Opcode.TEXT, ACCEPTED.encode()), Frame(opcode, b"s|1|\xff"),
                      Frame(Opcode.TEXT, BID.encode())):
            server.sendall(frame.serialize(mask=False))
        return connections[-1]

    monkeypatch.setattr(sync_client, "connect", library_connect)
    stream = ts.BoardStream()
    try:
        assert next(stream.records()).symbol == "TCB"
        assert (stream.unknown_frames, stream.malformed_frames) == (0, 1)
        assert len(connections) == 1
    finally:
        server.close()
        stream.close()


# --- reconnecting (AC-3 to AC-5, AC-17 to AC-21) ----------------------------------


WAITS = [1, 2, 4, 8, 16, 30, 30, 30, 30, 30]
DROPPED = ConnectionClosedError(None, None)


def http_answer(status):
    return InvalidStatus(Response(status, "no", Headers()))


def dialled_stream(*attempts, cls=ts.BoardStream):
    """``(stream, clock, connections)``: one entry of ``attempts`` per connection.

    An entry is a script for a :class:`FakeConnection`, or an exception that
    opening it raises. After the last entry every attempt is refused by the network.
    ``connections`` holds the ones opened, ``None`` for a failed attempt.
    """
    clock, left, connections = Clock(), list(attempts), []

    def connect(url):
        entry = left.pop(0) if left else OSError("unreachable")
        if connections and connections[-1] is not None:
            assert connections[-1].closes == 1, "the old connection is still open"
        if isinstance(entry, BaseException):
            connections.append(None)
            raise entry
        connections.append(FakeConnection(clock, *entry))
        return connections[-1]

    stream = cls(connect=connect, now=lambda: NOW, monotonic=clock.monotonic, sleep=clock.sleep)
    return stream, clock, connections


@pytest.mark.parametrize("cls, url, ping, frame", BOTH_STREAMS)
def test_a_connection_that_never_opens_is_retried_ten_times(signed_in, cls, url, ping, frame):
    stream, clock, connections = dialled_stream(cls=cls)
    with pytest.raises(ts.VendorUnavailableError) as error:
        next(stream.records())
    assert clock.sleeps == WAITS
    assert len(connections) == 11
    assert error.value.__context__ is None
    assert stream.reconnects == 0


def test_the_first_connection_is_retried_and_is_not_counted_as_a_reconnect(signed_in):
    stream, clock, _ = dialled_stream(OSError("no"), http_answer(503), [ACCEPTED, BID])
    assert next(stream.records()).channel == "1"
    assert clock.sleeps == [1, 2]
    assert stream.reconnects == 0


@pytest.mark.parametrize("loss", [
    [ACCEPTED, BID, DROPPED],
    [ACCEPTED, BID, OSError("reset")],
    [ACCEPTED, BID, lambda: None],  # replaced below: sending the keepalive fails
])
def test_reading_goes_on_in_the_same_loop_after_a_loss(signed_in, loss):
    stream, clock, connections = dialled_stream(loss, [ACCEPTED, ASK])
    reader = stream.records()
    assert next(reader).channel == "1"
    if callable(loss[-1]):
        connections[0].send_error = OSError("broken pipe")
    assert next(reader).channel == "2"
    assert clock.sleeps == [1]
    assert connections[0].closes == 1
    assert stream.reconnects == 1


@pytest.mark.parametrize("first", [
    [DROPPED],  # while waiting for the answer to the sign-in
    [],  # no answer within ten seconds
    ["d|33|15"],
])
def test_a_failed_sign_in_is_retried_and_not_reported_as_a_refused_token(signed_in, first):
    stream, clock, connections = dialled_stream(first, [ACCEPTED, BID])
    assert next(stream.records()).channel == "1"
    assert clock.sleeps == [1]
    assert connections[0].closes == 1
    assert connections[0].sent == [AUTH]


def test_no_answer_to_the_sign_in_is_given_up_after_exactly_ten_seconds(signed_in):
    stream, clock, _ = dialled_stream([], [ACCEPTED, BID])
    next(stream.records())
    assert clock.time == pytest.approx(10 + 1)


def test_a_server_that_accepts_the_token_and_drops_the_connection_is_given_up_on(signed_in):
    # a control frame and a bad frame are not data, so they do not restore the attempts
    stream, clock, connections = dialled_stream(*[[ACCEPTED, "d|34|1", "junk", DROPPED]] * 20)
    with pytest.raises(ts.VendorUnavailableError):
        next(stream.records())
    assert clock.sleeps == WAITS
    assert len(connections) == 11
    assert [c.closes for c in connections] == [1] * 11
    assert stream.reconnects == 10


def test_a_data_frame_on_a_new_connection_restores_the_ten_attempts(signed_in):
    stream, clock, connections = dialled_stream(
        OSError("no"), OSError("no"), [ACCEPTED, DROPPED], [ACCEPTED, BID, DROPPED])
    reader = stream.records()
    next(reader)
    assert clock.sleeps == [1, 2, 4]
    clock.sleeps.clear()
    with pytest.raises(ts.VendorUnavailableError):
        next(reader)
    assert clock.sleeps == WAITS
    assert len(connections) == 4 + 10
    assert stream.reconnects == 1  # the one after the first accepted sign-in


def test_the_token_is_read_again_for_every_connection(monkeypatch):
    tokens = iter(["first", "renewed"])
    monkeypatch.setattr(tcbs, "token", lambda: next(tokens))
    stream, _, connections = dialled_stream([ACCEPTED, DROPPED], [ACCEPTED, BID])
    next(stream.records())
    assert [c.sent[0] for c in connections] == ["d|a|||Zmlyc3Q=", "d|a|||cmVuZXdlZA=="]


def test_a_token_that_is_gone_at_a_reconnect_ends_the_session(monkeypatch):
    tokens = iter(["first", None])
    monkeypatch.setattr(tcbs, "token", lambda: next(tokens))
    stream, clock, connections = dialled_stream([ACCEPTED, DROPPED])
    with pytest.raises(ts.VendorNotConfiguredError) as error:
        next(stream.records())
    assert str(error.value) == tcbs.LOGIN_HINT
    assert len(connections) == 1
    assert clock.sleeps == [1]


def test_a_token_refused_on_a_reconnection_is_not_retried(signed_in):
    stream, clock, connections = dialled_stream([ACCEPTED, DROPPED], [REFUSED], [ACCEPTED, BID])
    with pytest.raises(ts.VendorNotConfiguredError, match="tradingagents login tcbs"):
        next(stream.records())
    assert clock.sleeps == [1]
    assert len(connections) == 2
    assert connections[1].closes == 1
    assert stream.reconnects == 0


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("before", [[], [[ACCEPTED, DROPPED]]])
def test_an_unauthorised_handshake_is_a_refused_token(signed_in, caplog, status, before):
    caplog.set_level("DEBUG")
    stream, clock, connections = dialled_stream(*before, http_answer(status), [ACCEPTED, BID])
    with pytest.raises(ts.VendorNotConfiguredError, match="tradingagents login tcbs") as error:
        next(stream.records())
    assert str(status) in str(error.value)
    assert error.value.__context__ is None
    assert len(connections) == len(before) + 1
    assert clock.sleeps == [1] * len(before)
    _assert_no_token(_everything_said(error.value, stream, caplog))


def test_what_is_still_subscribed_is_sent_again_after_a_reconnect(signed_in):
    stream, _, connections = dialled_stream([ACCEPTED, BID, DROPPED], [ACCEPTED, ASK])
    stream.subscribe(["FPT", "VCB"], ["tm", "bp"])
    stream.subscribe_indices([1])
    stream.request_snapshot(["TCB"])
    reader = stream.records()
    next(reader)
    stream.unsubscribe(["FPT"], ["tm", "bp"])
    next(reader)
    assert connections[1].sent == [AUTH, "d|s|tk|tm+bp|VCB", "d|s|si|rt|1"]


def test_put_through_floors_are_sent_again_after_a_reconnect(signed_in):
    stream, _, connections = dialled_stream([ACCEPTED, BID, DROPPED], [ACCEPTED, ASK])
    stream.subscribe_put_through([1, 2, 3])
    reader = stream.records()
    next(reader)
    next(reader)
    assert connections[1].sent == [AUTH, "d|s|pt|ptm+ptb+pts|1,2,3"]


def test_history_subscriptions_still_active_are_sent_again_after_a_reconnect(signed_in):
    stream, _, connections = dialled_stream(
        [ACCEPTED, C001, DROPPED], [ACCEPTED, C001], cls=ts.HistoryStream)
    stream.subscribe(["FPT", "VCB"])
    reader = stream.records()
    next(reader)
    stream.unsubscribe(["VCB"], ["C002S60"])
    next(reader)
    assert connections[1].sent == [AUTH, "d|st|C001|FPT,VCB", "d|st|C002S60|FPT"]


def test_a_reconnect_forgets_the_tmh_symbols_no_longer_subscribed(signed_in):
    stream, _, connections = dialled_stream([ACCEPTED, BID, DROPPED], [ACCEPTED, TMH_UNNAMED])
    stream.subscribe(["TCB", "VCB"], ["tmh"])
    reader = stream.records()
    next(reader)
    stream.unsubscribe(["TCB"], ["tmh"])
    assert next(reader).symbol == "VCB"


def test_requests_made_while_waiting_to_reconnect_go_out_after_the_sign_in(signed_in):
    stream, clock, connections = dialled_stream([ACCEPTED, DROPPED], [ACCEPTED, BID])

    def sleep(seconds):
        stream.subscribe(["FPT"], ["tm"])
        stream.request_snapshot(["TCB"])

    stream._sleep = sleep
    next(stream.records())
    assert connections[0].sent == [AUTH]
    assert connections[1].sent == [AUTH, "d|s|tk|tm|FPT", "d|r|tk||TCB"]


def test_a_subscription_that_cannot_be_sent_is_sent_again_on_the_next_connection(signed_in):
    stream, _, connections = dialled_stream([ACCEPTED, BID], [ACCEPTED, ASK])
    reader = stream.records()
    next(reader)
    connections[0].send_error = OSError("broken pipe")
    stream.subscribe(["FPT"], ["tm"])
    assert next(reader).channel == "2"
    assert connections[1].sent == [AUTH, "d|s|tk|tm|FPT"]


def test_the_keepalive_deadline_starts_again_on_a_new_connection(signed_in):
    stream, _, connections = dialled_stream([ACCEPTED, DROPPED], [ACCEPTED, (5.0, BID)])
    next(stream.records())
    pings = connections[1].sent_at
    assert connections[1].sent[1:] == ["d|p|||"] * (len(pings) - 1)
    assert max(later - earlier for earlier, later in pairwise(pings)) <= 2


def test_closing_during_a_wait_ends_the_loop_without_another_connection(signed_in):
    stream, _, connections = dialled_stream([ACCEPTED, DROPPED], [ACCEPTED, BID])
    stream._sleep = lambda seconds: stream.close()
    assert list(stream.records()) == []
    assert len(connections) == 1
    assert connections[0].closes == 1


def test_the_docstring_warns_that_a_reconnect_can_repeat_data():
    said = " ".join(ts.__doc__.split())
    assert "reconnect" in said
    assert "duplicates are not removed" in said


# --- no token anywhere, with the library really logging (AC-30) -------------------


def _log_everything(caplog):
    """Every logger that exists, the library's included, at DEBUG."""
    names = {"websockets", "websockets.client", "websockets.protocol", ts.__name__,
             *logging.Logger.manager.loggerDict}
    for name in names:
        caplog.set_level(logging.DEBUG, logger=name)
    caplog.set_level(logging.DEBUG)


def _library_over_socketpair(monkeypatch, answer=None, *, gone=False):
    """Make the library's ``connect`` give its own connection over a socket pair.

    The server answers with ``answer``, or with ``gone`` has already hung up when
    the client sends. Returns the failures of ``send`` and a function that closes
    the server ends.
    """
    servers, failures = [], []

    def library_connect(url, **kwargs):
        ours, server = socket.socketpair()
        servers.append(server)
        protocol = ClientProtocol(parse_uri(url), state=OPEN, max_size=kwargs["max_size"],
                                  logger=kwargs["logger"])
        connection = sync_client.ClientConnection(
            ours, protocol, ping_interval=kwargs["ping_interval"], close_timeout=0.1)
        connection.response = Response(101, "Switching Protocols", Headers())
        if answer:
            server.sendall(Frame(Opcode.TEXT, answer.encode()).serialize(mask=False))
        if gone:
            server.close()
        send = connection.send

        def watched_send(message):
            try:
                send(message)
            except Exception as exc:
                failures.append(exc)
                raise

        connection.send = watched_send
        return connection

    monkeypatch.setattr(sync_client, "connect", library_connect)
    return failures, lambda: [server.close() for server in servers]


@pytest.mark.parametrize("cls", [ts.BoardStream, ts.HistoryStream])
@pytest.mark.parametrize("answer", [
    REFUSED,
    "d|0|" + json.dumps({"success": False, "error_code": AUTH[6:], "message": f"bad {FAKE_TOKEN} {AUTH}"}),
], ids=["refused", "refusal-repeats-the-token"])
def test_a_refusal_on_the_librarys_connection_leaks_no_token(signed_in, monkeypatch, caplog, cls, answer):
    _log_everything(caplog)
    _, hang_up = _library_over_socketpair(monkeypatch, answer)
    stream = cls(sleep=lambda seconds: None)
    try:
        with pytest.raises(ts.VendorNotConfiguredError) as error:
            next(stream.records())
    finally:
        hang_up()
        stream.close()
    assert error.value.__context__ is None
    assert error.value.__cause__ is None
    _assert_no_token(_everything_said(error.value, stream, caplog))


@pytest.mark.parametrize("cls", [ts.BoardStream, ts.HistoryStream])
def test_a_loss_while_the_library_sends_the_sign_in_leaks_no_token(signed_in, monkeypatch, caplog, cls):
    _log_everything(caplog)
    failures, hang_up = _library_over_socketpair(monkeypatch, gone=True)
    stream = cls(sleep=lambda seconds: None)
    try:
        with pytest.raises(ts.VendorUnavailableError) as error:
            next(stream.records())
    finally:
        hang_up()
        stream.close()
    assert len(failures) == 11  # every attempt was lost at the sign-in itself
    assert error.value.__context__ is None
    assert "reconnecting" in caplog.text  # the client's own log was captured
    _assert_no_token(_everything_said(error.value, stream, caplog))


@pytest.mark.parametrize("cls", [ts.BoardStream, ts.HistoryStream])
def test_a_connection_the_library_cannot_open_leaks_no_token(signed_in, monkeypatch, caplog, cls):
    _log_everything(caplog)
    library_connect = sync_client.connect

    def to_a_server_that_hung_up(url, **kwargs):
        ours, server = socket.socketpair()
        server.close()
        return library_connect(url, sock=ours, proxy=None, **kwargs)

    monkeypatch.setattr(sync_client, "connect", to_a_server_that_hung_up)
    stream = cls(sleep=lambda seconds: None)
    with pytest.raises(ts.VendorUnavailableError) as error:
        next(stream.records())
    assert error.value.__context__ is None
    _assert_no_token(_everything_said(error.value, stream, caplog))


def test_the_logger_given_to_the_library_is_off_at_debug(signed_in, monkeypatch, caplog):
    given = []

    def library_connect(url, **kwargs):
        given.append(kwargs["logger"])
        return FakeConnection(Clock(), ACCEPTED, BID)

    monkeypatch.setattr(sync_client, "connect", library_connect)
    _log_everything(caplog)
    with ts.BoardStream() as stream:
        next(stream.records())
    (wire,) = given
    assert not wire.isEnabledFor(logging.DEBUG)
    assert not wire.isEnabledFor(logging.CRITICAL)


# --- each stream on its own (AC-36) -----------------------------------------------


def _two_streams(board_script, history_script):
    """Both clients behind one ``connect``; an exception script cannot be opened."""
    clock, dialled = Clock(), []
    scripts = {ts.BOARD_URL: board_script, ts.HISTORY_URL: history_script}

    def connect(url):
        dialled.append(url)
        if isinstance(scripts[url], BaseException):
            raise scripts[url]
        return FakeConnection(clock, *scripts[url])

    options = {"connect": connect, "now": lambda: NOW, "monotonic": clock.monotonic, "sleep": clock.sleep}
    return ts.BoardStream(**options), ts.HistoryStream(**options), dialled


@pytest.mark.parametrize("read, url", [(0, ts.BOARD_URL), (1, ts.HISTORY_URL)])
def test_reading_one_stream_opens_no_connection_to_the_other(signed_in, read, url):
    *streams, dialled = _two_streams([ACCEPTED, BID], [ACCEPTED, C001])
    next(streams[read].records())
    assert dialled == [url]


@pytest.mark.parametrize("broken", [0, 1], ids=["board-fails", "history-fails"])
@pytest.mark.parametrize("failure, error", [
    (OSError("unreachable"), ts.VendorUnavailableError),
    ([REFUSED], ts.VendorNotConfiguredError),
], ids=["unreachable", "refused"])
def test_a_failure_of_one_stream_leaves_the_other_reading(signed_in, broken, failure, error):
    scripts = [[ACCEPTED, BID, BID], [ACCEPTED, C001, C001]]
    scripts[broken] = failure
    *streams, _ = _two_streams(*scripts)
    healthy = streams[1 - broken].records()
    first = next(healthy)
    with pytest.raises(error):
        next(streams[broken].records())
    assert next(healthy).raw == first.raw
    assert streams[1 - broken].reconnects == 0
