"""Run morning / evening / collect / research / rank in a background thread from the web UI."""
from __future__ import annotations

import collections
import contextlib
import io
import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from tradingagents.settings_store import redact_ids
from tradingagents.ui.progress import AgentProgress, CollectProgress, StepProgress

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

logger = logging.getLogger(__name__)

COMMANDS = {"morning", "evening", "collect", "research", "rank"}

MAX_LOG_LINES = 500


class _LogWriter(io.TextIOBase):
    """A writable stream that hands each line to ``append``."""

    def __init__(self, append: Callable[[str], None]) -> None:
        self._add = append
        self._partial = ""

    def write(self, s: str) -> int:
        self._partial += s
        while "\n" in self._partial:
            line, self._partial = self._partial.split("\n", 1)
            line = _ANSI_RE.sub("", line).rstrip()
            if line:
                self._add(line)
        return len(s)

    def flush(self) -> None:
        pass

    def drain(self) -> None:
        """Hand over a last line that never got its newline."""
        if self._partial:
            self._add(self._partial)
            self._partial = ""

    def close(self) -> None:
        self.drain()
        super().close()


class _DequeHandler(logging.Handler):
    """Logging handler that hands formatted records to ``append``."""

    def __init__(self, append: Callable[[str], None]) -> None:
        super().__init__(level=logging.INFO)
        self._add = append

    def emit(self, record: logging.LogRecord) -> None:
        with contextlib.suppress(Exception):
            self._add(_ANSI_RE.sub("", self.format(record)))


class CommandRunner:
    def __init__(self, portfolio: str | None = None) -> None:
        self._lock = threading.RLock()      # progress writes its notes while the lock is held
        self._thread: threading.Thread | None = None
        self._status: str = "idle"
        self._command: str | None = None
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._error: str | None = None
        self._portfolio = portfolio
        self._log_lines: collections.deque = collections.deque(maxlen=MAX_LOG_LINES)
        self._log_total = 0
        self._ticker: str | None = None
        self._report: str | None = None
        self._progress: AgentProgress | StepProgress | CollectProgress | None = None
        self._runs: list[dict] = []     # this server's runs; the last one is the current or latest

    def _append(self, text: str, note: bool = False) -> None:
        text = redact_ids(text)
        with self._lock:
            self._log_total += 1
            self._log_lines.append({"at": datetime.now().strftime("%H:%M"), "text": text, "note": note})

    def _note(self, text: str) -> None:
        self._append(text, note=True)

    def _tell(self, method: str, *args) -> None:
        """Progress only reports: a fault in it is logged, never raised into a paid run."""
        try:
            with self._lock:
                getattr(self._progress, method)(*args)
        except Exception:  # noqa: BLE001
            logger.exception("Progress %s failed", method)     # outside the lock: the log handler takes it

    def start(self, command: str, config: dict, basket: str, ticker: str | None = None,
              no_session: bool = False) -> dict:
        if command not in COMMANDS:
            raise ValueError(f"unknown command: {command}")
        with self._lock:
            if self._status == "running":
                raise RuntimeError("already running")
            self._status = "running"
            self._command = command
            self._started_at = datetime.now().strftime("%H:%M")
            self._finished_at = None
            self._error = None
            self._ticker = ticker
            self._report = None
            self._log_lines.clear()
            self._log_total = 0
            self._runs.append({"id": len(self._runs) + 1, "command": command, "ticker": ticker,
                               "began": datetime.now().isoformat(timespec="seconds"), "ended": None,
                               "status": "running", "error": None, "report": None, "rating": None})
            if command == "research":
                self._progress = AgentProgress(datetime.now, self._note)
                self._note(f"Bắt đầu phân tích {(ticker or '').removesuffix('.VN')}")
            elif command == "collect":
                self._progress = CollectProgress(datetime.now, self._note)
            else:
                self._progress = StepProgress(command, datetime.now, self._note)
        self._thread = threading.Thread(
            target=self._run, args=(command, config, basket, no_session), daemon=True,
        )
        self._thread.start()
        return {"status": "started", "command": command}

    def status(self, texts: bool = False) -> dict:
        with self._lock:
            run = self._runs[-1] if self._runs else None
            elapsed = None
            if run:
                end = datetime.fromisoformat(run["ended"]) if run["ended"] else datetime.now()
                elapsed = max(0, int((end - datetime.fromisoformat(run["began"])).total_seconds()))
            return {
                "status": self._status,
                "command": self._command,
                "started_at": self._started_at,
                "finished_at": self._finished_at,
                "error": self._error,
                "report": self._report,
                "ticker": self._ticker,
                "id": run["id"] if run else 0,
                "began": run["began"] if run else None,
                "ended": run["ended"] if run else None,
                "elapsed_s": elapsed,
                "progress": self._progress.view(texts) if self._progress else None,
            }

    @property
    def history(self) -> list[dict]:
        with self._lock:
            return [dict(run) for run in self._runs]

    def log(self, since: int = 0) -> dict:
        """The lines from the ``since``-th of this run on, as far as the buffer still holds them."""
        with self._lock:
            dropped = self._log_total - len(self._log_lines)
            return {"lines": list(self._log_lines)[max(0, since - dropped):], "total": self._log_total}

    def _load_book(self, required: bool = False):
        """The TCBS account. When it cannot be read: an error if ``required``, else None with a warning
        (the routine goes on)."""
        if self._portfolio != "tcbs":
            return None
        from tradingagents.dataflows.vendors import tcbs
        try:
            return tcbs.portfolio()
        except Exception as exc:  # noqa: BLE001 — external calls degrade, they don't abort
            if required:
                raise RuntimeError(f"Không đọc được tài khoản TCBS, chưa xếp hạng lại: {exc}") from exc
            self._append(f"⚠ Không đọc được tài khoản TCBS, chạy tiếp không có tài khoản: {exc}", note=True)
            return None

    def _find_report(self, config: dict, start_time: float) -> str | None:
        """The newest report written since ``start_time``; an analysis takes only its own listing's."""
        folder = config.get("final_reports_dir")
        if not folder:
            return None
        p = Path(folder).expanduser()
        if not p.is_dir():
            return None
        prefix = f"{self._ticker}_" if self._command == "research" else ""
        since = start_time - 0.05       # Linux stamps files from a clock up to 10 ms behind time.time()
        newest = None
        for f in p.iterdir():
            is_report = (f.is_file() and f.suffix == ".md") or (f.is_dir() and (f / "_index.md").exists())
            if is_report and f.name.startswith(prefix) and f.stat().st_mtime >= since and (
                    newest is None or f.stat().st_mtime > newest.stat().st_mtime):
                newest = f
        return newest.name if newest else None

    def _heartbeat(self, run_id: int, interval: float = 30) -> None:
        """Log a line every *interval* seconds of run ``run_id`` so the UI knows the command is alive."""
        start = time.time()
        while True:
            time.sleep(interval)
            with self._lock:        # no newer run can start between the check and the line
                if self._status != "running" or self._runs[-1]["id"] != run_id:
                    return
                m, s = divmod(int(time.time() - start), 60)
                self._append(f"⏳ Vẫn đang chạy… ({m}:{s:02d})")

    def _say(self, msg: str) -> None:
        self._append(msg)
        self._tell("say", msg)

    def _collect(self, config: dict, basket: str, no_session: bool) -> None:
        from tradingagents import collect, rank
        from tradingagents.dataflows.vendors import tcbs

        try:
            symbols = [r["symbol"] for r in tcbs.list_symbols(basket)]
        except Exception as exc:
            raise RuntimeError(f"Không đọc được danh sách mã của rổ: {exc}") from exc
        symbols += [c for c in rank.held_codes(None) if c not in symbols]
        if not symbols:
            raise RuntimeError("Không đọc được danh sách mã của rổ.")
        result = collect.run(config, symbols, progress=self._say, no_session=no_session)
        self._tell("finish", result)
        if result is not None and result.stopped:
            self._append(f"⚠ {result.stopped}")
            symbol = result.stopped.split(":")[0]
            raise RuntimeError(f"TCBS từ chối ở {symbol}. Chạy lại để tải tiếp.")

    def _end(self, status: str, error: str | None = None, report: str | None = None) -> None:
        with self._lock:
            now = datetime.now()
            self._status = status
            self._finished_at = now.strftime("%H:%M")
            self._error = error
            self._report = report
            progress = self._progress.view(texts=False)
            self._runs[-1].update(status=status, ended=now.isoformat(timespec="seconds"), error=error,
                                  report=report, rating=progress.get("rating"))

    def _last_output(self) -> str:
        """The command's own last words, for an exit that carries no message (typer.Exit)."""
        with self._lock:
            said = [line["text"] for line in self._log_lines
                    if not line["note"] and not line["text"].startswith(("▶", "⏳"))]
        return "\n".join(said[-3:])

    def _run(self, command: str, config: dict, basket: str, no_session: bool) -> None:
        writer = _LogWriter(self._append)
        start_time = time.time()
        hb = threading.Thread(target=self._heartbeat, args=(self._runs[-1]["id"],), daemon=True)
        hb.start()
        log_handler = _DequeHandler(self._append)
        log_handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))
        root = logging.getLogger()
        prev_level = root.level
        if root.level > logging.INFO:
            root.setLevel(logging.INFO)
        root.addHandler(log_handler)
        self._append(f"▶ Bắt đầu {command}…")
        try:
            with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
                if command == "morning":
                    from tradingagents import daily
                    result = daily.morning(config, basket, self._load_book(), progress=self._say)
                    self._say("viết báo cáo…")
                    daily.write_report(config, "morning", basket, result.day, daily.morning_parts(result))
                elif command == "evening":
                    from tradingagents import daily
                    result = daily.evening(config, basket, self._load_book(), progress=self._say)
                    self._say("viết báo cáo…")
                    daily.write_report(config, "evening", basket, result.day, daily.evening_parts(result))
                elif command == "rank":
                    from tradingagents import rank
                    ranking = rank.run(basket, book=self._load_book(required=True), config=config,
                                       progress=self._say)
                elif command == "collect":
                    self._collect(config, basket, no_session)
                elif command == "research":
                    from cli.run import run_analysis
                    book = self._load_book()
                    run_analysis(
                        checkpoint=None, portfolio=book,
                        flags={"ticker": self._ticker,
                               "date": datetime.now().strftime("%Y-%m-%d"),
                               "analysts": "market,social,news,fundamentals",
                               "save": True, "show": False, "html": False, "pdf": False},
                        on_state=lambda state, run_config: self._tell("feed", state, run_config),
                    )
            if command == "rank":
                # Only the folder this run wrote: the newest one in the listing may be another's.
                report = ranking.report_path.name if ranking.report_path else None
                if ranking.decision is None:
                    self._tell("finish", "cio")
                    where = f" Báo cáo tranh luận: {report}" if report else ""
                    raise RuntimeError("Không đọc được quyết định của CIO, không lưu kế hoạch mới; "
                                       f"kế hoạch cũ vẫn đang được dùng.{where}")
            else:
                report = self._find_report(config, start_time)
            if command == "research" and report is None:
                raise RuntimeError("Đã có kết luận nhưng không lưu được báo cáo")
            if command != "collect":
                self._tell("finish")
            self._end("done", report=report)
        except (Exception, SystemExit) as exc:
            writer.drain()
            # SystemExit(2) and typer.Exit(1) carry only an exit code, which says nothing.
            message = "" if str(exc).isdigit() else redact_ids(str(exc))
            error = message or self._last_output() or type(exc).__name__
            logger.exception("Command %s failed", command)
            self._tell("fail")
            self._end("error", error=error)
        finally:
            root.removeHandler(log_handler)
            root.setLevel(prev_level)
            writer.close()
