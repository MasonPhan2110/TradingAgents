"""Read-only live check of TCBS's two market-data websockets (task t414, AC-34/AC-35).

Usage, from the repository root, during a continuous session::

    python docs/office/t414/probe.py both|replay|many|refused OUT_DIR

Each scenario writes ``OUT_DIR/<scenario>.jsonl``: one line per received frame or
event, with the Hanoi time. Sent frames are never written, and the answer to the
sign-in is reduced to its success flag and error code. It reads ``tcbs.token()``
and never signs in.
"""

from __future__ import annotations

import base64
import json
import logging
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tradingagents.dataflows.vendors import tcbs  # noqa: E402

URLS = {
    "board": "wss://openapi.tcbs.com.vn/ws/thesis/v1/stream/normal",
    "history": "wss://openapi.tcbs.com.vn/ws/ouranos/v1/stream",
}
KEEPALIVE = {"board": "d|p|||", "history": "d|po"}
# The library logs every frame it sends at DEBUG, the sign-in included.
SILENT = logging.getLogger("t414.probe.websockets")
SILENT.disabled = True

LINES: list[dict] = []


def note(conn: str, **fields) -> None:
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%H:%M:%S.%f")[:-3]
    LINES.append({"t": now, "conn": conn, **fields})


class Stream:
    """One signed-in connection, read and kept alive by its own thread."""

    def __init__(self, name: str, label: str = ""):
        self.name, self.label = name, label or name
        self.signed_in = threading.Event()
        self.stopping = threading.Event()
        jwt = tcbs.token()
        if not jwt:
            raise SystemExit(tcbs.LOGIN_HINT)
        self.secrets = (jwt, base64.b64encode(jwt.encode()).decode())
        self.ws = connect(URLS[name], ping_interval=None, max_size=32 * 1024 * 1024, logger=SILENT)
        note(self.label, event="opened")
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.ws.send("d|a|||" + self.secrets[1])
        self.thread.start()
        if not self.signed_in.wait(10):
            note(self.label, event="not signed in")
            self.close()
            raise SystemExit(f"{self.label}: sign-in failed")

    def _scrub(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, "<redacted>")
        return text

    def _read(self) -> None:
        last = time.monotonic()
        while not self.stopping.is_set():
            try:
                if time.monotonic() - last >= 2:
                    self.ws.send(KEEPALIVE[self.name])
                    last = time.monotonic()
                frame = self.ws.recv(timeout=0.5)
            except TimeoutError:
                continue
            except ConnectionClosed as exc:
                if not self.stopping.is_set():
                    note(self.label, event="closed by server", code=exc.rcvd and exc.rcvd.code,
                         reason=self._scrub(exc.rcvd.reason) if exc.rcvd else None)
                return
            binary = isinstance(frame, bytes)
            text = frame.decode("utf-8", "replace") if binary else frame
            if text.startswith("d|0|"):
                body = json.loads(text[4:])
                error = body.get("error") or {}
                text = "d|0|" + json.dumps({"success": body.get("success"), "error_code": error.get("code")})
                if body.get("success") is True:
                    self.signed_in.set()
            note(self.label, frame=self._scrub(text), **({"binary": True} if binary else {}))

    def send(self, message: str) -> None:
        note(self.label, event="sent", message=message)
        self.ws.send(message)

    def close(self) -> None:
        self.stopping.set()
        self.thread.join(5)
        self.ws.close()
        note(self.label, event="closed by us")


def quotes(symbols: list[str]) -> None:
    for symbol in symbols:
        quote, day = tcbs.fetch_quote(symbol)
        note("rest", symbol=symbol, trading_date=day, quote=quote)


def subscribe(board: Stream, history: Stream) -> None:
    board.send("d|s|tk|bp+bi+tm+mp+op+fe+tmh|FPT,VCB")
    history.send("d|st|C001+C002S60+C002S900|FPT,VCB")


def both() -> None:
    """Both streams open at once for over two minutes; unit and channel evidence."""
    board = Stream("board")
    board.send("d|s|tk|bp+bi+tm+mp+op+fe+tmh|FPT,VCB")
    board.send("d|s|si|rt|1,2")
    board.send("d|s|pt|ptm+ptb+pts|1,2,3")
    board.send("d|r|tk||TCB,VCB")
    time.sleep(20)
    history = Stream("history")
    history.send("d|st|C001+C002S60+C002S900|FPT,VCB")
    time.sleep(10)
    quotes(["FPT", "VCB"])
    time.sleep(120)
    quotes(["FPT", "VCB"])
    board.send("d|u|tk|bp+bi+tm+mp+op+fe+tmh|VCB")
    history.send("d|ut|C001+C002S60+C002S900|VCB")
    time.sleep(20)
    board.close()
    history.close()


def replay() -> None:
    """Subscribe, close, open again and subscribe again; then ``tmh`` for one symbol."""
    for turn in ("first", "second"):
        board, history = Stream("board", f"board-{turn}"), Stream("history", f"history-{turn}")
        subscribe(board, history)
        time.sleep(12)
        board.close()
        history.close()
    board = Stream("board", "board-one")
    board.send("d|s|tk|tmh|HPG")
    time.sleep(6)
    board.close()


def many() -> None:
    """One subscription of 10, 30, 100 and every HOSE symbol on each stream."""
    pool: list[str] = []
    for basket in ("VN30", "VN100", "HOSE"):
        pool += [r["symbol"] for r in tcbs.list_symbols(basket) if r["symbol"] not in pool and len(r["symbol"]) == 3]
    for size in (10, 30, 100, len(pool)):
        codes = ",".join(pool[:size])
        board, history = Stream("board", f"board-{size}"), Stream("history", f"history-{size}")
        board.send(f"d|s|tk|bp+bi+tm|{codes}")
        history.send(f"d|st|C001|{codes}")
        time.sleep(15)
        board.close()
        history.close()


def refused() -> None:
    """What each stream answers when TCBS refuses the token (it must already be expired)."""
    for name in URLS:
        try:
            Stream(name).close()
        except SystemExit as exc:
            print(exc)


if __name__ == "__main__":
    scenario, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    try:
        {"both": both, "replay": replay, "many": many, "refused": refused}[scenario]()
    finally:
        path = out / f"{scenario}.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in LINES), encoding="utf-8")
        print(path, len(LINES), "lines")
