"""Where a command run from the web UI has got to: each agent of an analysis, each step of a
routine, each listing of a collection. ``now`` gives a datetime and ``note`` writes a line to the run log.

Not thread-safe: the runner holds its lock around every call."""
from __future__ import annotations

import copy
import re
from collections.abc import Callable

from tradingagents.agents.rating import is_review, run_rating
from tradingagents.settings_store import redact, redact_ids

AGENTS = ("market", "sentiment", "news", "fundamentals", "bull", "bear", "manager",
          "trader", "aggressive", "conservative", "neutral", "portfolio")
ROOMS = ((0, 4), (4, 3), (7, 1), (8, 3), (11, 1))      # first agent, how many

_AGENT_NAMES = ("Thị trường", "Tâm lý", "Tin tức", "Cơ bản", "Phe mua", "Phe bán", "Chủ trì", "Người lập",
                "Mạo hiểm", "Thận trọng", "Trung lập", "Quản lý")
_ROOM_NAMES = ("Phân tích", "Tranh luận", "Phương án", "Rủi ro", "Kết luận")
_REPORTS = ("market_report", "sentiment_report", "news_report", "fundamentals_report")
_HISTORIES = {"bull": "investment_debate_state", "bear": "investment_debate_state",
              "aggressive": "risk_debate_state", "conservative": "risk_debate_state", "neutral": "risk_debate_state"}


def _stamp(now: Callable) -> str:
    return now().isoformat(timespec="seconds")


class AgentProgress:
    """The twelve agents of one analysis, read from the graph's states in the order it runs them."""

    def __init__(self, now: Callable, note: Callable[[str], None]) -> None:
        self._now, self._note = now, note
        self._state: dict = {}
        self._seen: dict[str, str] = {}     # each debater's history as far as it has been read
        self._announced: set[int] = set()
        self._started = False
        self._failed: dict | None = None
        self._rating: str | None = None
        self._rounds = {"debate": 1, "risk": 1}
        self._agents = [{"id": a, "state": "waiting", "started": None, "ended": None, "turn": 0, "of": 1, "turns": []}
                        for a in AGENTS]

    def feed(self, state: dict, config: dict) -> None:
        self._started = True
        self._rounds = {"debate": config.get("max_debate_rounds", 1), "risk": config.get("max_risk_discuss_rounds", 1)}
        # An empty value never takes back a report an analyst's own step has already filed.
        self._state.update({k: v for k, v in state.items() if v})
        for i, (target, turn) in enumerate(self._targets()):
            self._apply(i, target, turn)
        if self._agents[-1]["state"] == "done":
            rating = run_rating(self._state)
            self._rating = None if is_review(rating) else rating

    def _targets(self) -> list[tuple[str, int]]:
        """Each agent's state and turns taken, by the graph's order: a later stage implies the earlier ones."""
        s = self._state
        rounds, risk_rounds = self._rounds["debate"], self._rounds["risk"]
        count = (s.get("investment_debate_state") or {}).get("count", 0)
        risk = (s.get("risk_debate_state") or {}).get("count", 0)
        final = bool(s.get("final_trade_decision"))
        past_risk = final or risk >= 3 * risk_rounds
        past_trader = final or bool(risk or s.get("trader_investment_plan"))
        past_manager = past_trader or bool(s.get("investment_plan"))
        past_debate = past_manager or count >= 2 * rounds
        past_analysts = past_debate or bool(count) or all(s.get(k) for k in _REPORTS)

        def one(done: bool, started: bool) -> tuple[str, int]:
            return ("done", 1) if done else ("running" if started else "waiting", 0)

        def speaker(turn: int, of: int, mine: bool, opened: bool, closed: bool) -> tuple[str, int]:
            if closed or turn >= of:
                return "done", turn
            if not opened:
                return "waiting", turn
            return "running" if mine else "between" if turn else "waiting", turn

        return [
            *(one(past_analysts or bool(s.get(k)), True) for k in _REPORTS),
            *(speaker((count + 1 - i) // 2, rounds, count % 2 == i, past_analysts, past_debate) for i in range(2)),
            one(past_manager, past_debate),
            one(past_trader, past_manager),
            *(speaker((risk + 2 - i) // 3, risk_rounds, risk % 3 == i, past_trader, past_risk) for i in range(3)),
            one(final, past_risk),
        ]

    def _apply(self, i: int, target: str, turn: int) -> None:
        agent = self._agents[i]
        name = agent["id"]
        room = next(r for r, (first, n) in enumerate(ROOMS) if first <= i < first + n)
        agent["of"] = self._rounds["debate"] if name in ("bull", "bear") else \
            self._rounds["risk"] if name in _HISTORIES else 1
        if target != "waiting":
            agent["started"] = agent["started"] or _stamp(self._now)
            if room not in self._announced:
                self._announced.add(room)
                self._note(f"Phòng {_ROOM_NAMES[room]} bắt đầu")
        if turn > agent["turn"]:
            agent["turn"] = turn
            suffix = f" lượt {turn}/{agent['of']}" if agent["of"] > 1 else ""
            self._note(f"{_AGENT_NAMES[i]} xong{suffix}")
        if target == "done" and agent["state"] != "done":
            agent["ended"] = _stamp(self._now)
        agent["state"] = target
        self._read(agent, i)

    def _read(self, agent: dict, i: int) -> None:
        name = agent["id"]
        if name in _HISTORIES:
            history = (self._state.get(_HISTORIES[name]) or {}).get(f"{name}_history", "")
            added = history[len(self._seen.get(name, "")):].strip()
            if added:
                self._seen[name] = history
                agent["turns"].append(redact(added))
        elif agent["state"] == "done" and not agent["turns"]:
            key = _REPORTS[i] if i < len(_REPORTS) else \
                {"manager": "investment_plan", "trader": "trader_investment_plan",
                 "portfolio": "final_trade_decision"}[name]
            if self._state.get(key):
                agent["turns"].append(redact(str(self._state[key])))

    def _room(self) -> int:
        return next((r for r, (first, n) in enumerate(ROOMS)
                     if any(a["state"] != "done" for a in self._agents[first:first + n])), len(ROOMS) - 1)

    def finish(self) -> None:
        pass    # the graph's last state has already closed every agent

    def fail(self) -> None:
        room = self._room()
        unfinished = self._started and any(a["state"] != "done" for a in self._agents)
        culprit = None
        for i, agent in enumerate(self._agents):
            if agent["state"] in ("running", "between"):
                # The four analysts run together, so the one that broke cannot be told apart.
                hit = room > 0 and agent["state"] == "running"
                agent["state"] = "error" if hit else "stopped"
                culprit = i if hit else culprit
            elif agent["state"] == "waiting":
                agent["state"] = "not_run"
        if not unfinished:
            return
        for i, agent in enumerate(self._agents):
            if agent["state"] == "stopped":
                self._note(f"{_AGENT_NAMES[i]} đã dừng")
        self._failed = {"room": room, "agent": None if culprit is None else AGENTS[culprit]}
        who = f"Phòng {_ROOM_NAMES[room]}" if culprit is None else _AGENT_NAMES[culprit]
        self._note(f"{who} lỗi, lệnh đã dừng")

    def view(self, texts: bool = True) -> dict:
        agents = copy.deepcopy(self._agents)
        if not texts:
            for agent in agents:
                del agent["turns"]
        return {"kind": "agents", "started": self._started, "room": self._room() if self._started else None,
                "rounds": dict(self._rounds), "failed": copy.copy(self._failed), "rating": self._rating,
                "agents": agents}


# id, label, calls a model, the starts of the messages daily.py, rank.py and the runner send on reaching it
_STEPS = {
    "morning": ("báo cáo sáng", (
        ("plan", "Đọc kế hoạch", False, ("đọc kế hoạch",)),
        ("world", "Đọc thị trường thế giới", False, ("đọc thị trường thế giới",)),
        ("news", "Đọc tin qua đêm", False, ("đọc tin tức qua đêm",)),
        ("news_ai", "Phân tích tin", True, ("phân tích tin tức",)),
        ("holdings", "Đánh giá danh mục", True, ("review danh mục",)),
        ("report", "Viết báo cáo", False, ("viết báo cáo",)),
    )),
    "evening": ("báo cáo chiều", (
        ("screen", "Lọc cổ phiếu trong rổ", False, ("chạy screen", "screening ")),
        ("breadth", "Tính độ rộng và điều kiện kích hoạt", False, ("tính breadth",)),
        ("indices", "Đọc chỉ số và kế hoạch", False, ("đọc chỉ số",)),
        ("holdings", "Đánh giá danh mục", True, ("reviewing the holdings",)),
        ("paper", "Khớp tài khoản giả lập", False, ("filling the paper account",)),
        ("report", "Viết báo cáo", False, ("viết báo cáo",)),
    )),
    "rank": ("xếp hạng lại", (
        ("settle", "Đọc tài khoản và tổng kết xếp hạng cũ", True, ("Settling earlier rankings",)),
        ("screen", "Lọc cổ phiếu trong rổ", False, ("Screening ",)),
        ("context", "Phân tích vĩ mô và ngành", True, ("Macro and sector analysts",)),
        ("stance", "Quan điểm thị trường", True, ("Market strategist",)),
        ("cards", "Viết thẻ từng mã", True, ("Card ",)),
        ("recall", "Đọc lại phân tích cũ", False, ("Recalling earlier analyses",)),
        ("debate", "Hội đồng tranh luận", True, ("Committee debate",)),
        ("cio", "Quyết định của CIO", True, ("CIO decision",)),
        ("report", "Viết báo cáo", False, ("Writing the report",)),
    )),
}


class StepProgress:
    """The steps of one routine: the morning or evening report, or a re-ranking."""

    def __init__(self, command: str, now: Callable, note: Callable[[str], None]) -> None:
        self._now, self._note = now, note
        title, spec = _STEPS[command]
        self._labels = [label for _, label, _, _ in spec]
        self._prefixes = [prefixes for _, _, _, prefixes in spec]
        self._steps = [{"id": i, "ai": ai, "state": "waiting", "started": None, "ended": None}
                       for i, _, ai, _ in spec]
        self._at = 0
        note(f"Bắt đầu {title}")
        self._begin(0)

    def _begin(self, i: int) -> None:
        self._at = i
        self._steps[i].update(state="running", started=_stamp(self._now))
        self._note(f"{self._labels[i]} đang chạy")

    def _close(self, i: int, state: str) -> None:
        self._steps[i]["state"] = state
        if state == "done":
            self._steps[i]["ended"] = _stamp(self._now)
        self._note(f"{self._labels[i]}: {'xong' if state == 'done' else 'bỏ qua'}")

    def say(self, msg: str) -> None:
        for i in range(self._at + 1, len(self._steps)):
            if msg.startswith(self._prefixes[i]):
                self._close(self._at, "done")
                for passed in range(self._at + 1, i):
                    self._close(passed, "skipped")
                self._begin(i)
                return

    def finish(self, failed: str | None = None) -> None:
        """Close every step; ``failed`` names one that turned out to have gone wrong."""
        for i, step in enumerate(self._steps):
            if step["state"] in ("running", "waiting"):
                self._close(i, "done" if step["state"] == "running" else "skipped")
        for i, step in enumerate(self._steps):
            if step["id"] == failed:
                step["state"] = "error"
                self._note(f"{self._labels[i]} lỗi, lệnh đã dừng")

    def fail(self) -> None:
        for step in self._steps:
            if step["state"] == "running":
                step.update(state="error", ended=_stamp(self._now))
                self._note(f"{self._labels[self._at]} lỗi, lệnh đã dừng")
            elif step["state"] == "waiting":
                step["state"] = "not_run"

    def view(self, texts: bool = True) -> dict:
        return {"kind": "steps", "steps": copy.deepcopy(self._steps)}


class CollectProgress:
    """The listing being collected, from collect.run's "HPG (3/30)" messages."""

    def __init__(self, now: Callable, note: Callable[[str], None]) -> None:
        self._note = note
        self._view = {"kind": "collect", "symbol": None, "index": 0, "done": 0, "total": 0, "stopped": None,
                      "missing": []}

    def say(self, msg: str) -> None:
        match = re.fullmatch(r"(\S+) \((\d+)/(\d+)\)", msg)
        if not match:
            return
        symbol, index, total = match[1], int(match[2]), int(match[3])
        if self._view["symbol"]:
            self._note(f"{self._view['symbol']} xong")
        else:
            self._note(f"Bắt đầu thu thập dữ liệu, {total} mã")
        self._view.update(symbol=symbol, index=index, done=index - 1, total=total)

    def finish(self, result=None) -> None:
        stopped = getattr(result, "stopped", None)
        self._view["stopped"] = redact_ids(stopped) if stopped else None
        if not stopped and self._view["symbol"]:
            self._view["done"] = self._view["total"]
            self._note(f"{self._view['symbol']} xong")
        statuses = getattr(result, "statuses", None) or {}
        missing = [s for status, symbols in statuses.items() if status not in ("ok", "already") for s in symbols]
        self._view["missing"] = missing
        if missing:
            self._note(f"Chưa lưu được đủ: {', '.join(missing)}. Chạy lại trong hôm nay.")

    def fail(self) -> None:
        pass

    def view(self, texts: bool = True) -> dict:
        return dict(self._view)
