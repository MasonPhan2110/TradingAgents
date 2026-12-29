"""The TCBS websocket client, on fake connections.

No sample data frame here was captured live: the live check's token was refused
(docs/office/t414/live-check.md). Where each sample comes from, as TCBS's
documentation (sections 5.2 and 5.10) read on 2026-12-29:

* ids 3, 4, 5, 17, 22: the documentation's example frame, copied.
* ids 1, 2, 6, 8, 16 and C001, C002S60, C002S900: the documentation's example
  frame, rebuilt from its field names and values (the lines are too long to copy).
* id 38: NOT from any source. The documentation gives no example and no field
  table, so that frame is a placeholder made up for these tests.
"""

import base64
import importlib.util
import inspect
import json
import re
import subprocess
import sys
import threading
import time
import tomllib
from dataclasses import FrozenInstanceError, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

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
    for socket in sockets:
        assert all(message.startswith(read_only) for message in socket.sent), socket.sent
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
SNAPSHOT = 's|38|[{"symbol":"TCB","made":"up"},{"symbol":"VCB","made":"up"}]'  # placeholder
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
    first, second = ts.decode_board(SNAPSHOT, NOW)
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
    assert history('C001|TCB|{"action":"a|b"}'.encode()).action == "a|b"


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
    received = datetime(2026, 12, 29, 3, 0, 1, tzinfo=timezone.utc)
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
