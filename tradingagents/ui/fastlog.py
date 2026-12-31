"""Persist alerts discovered by the UI's in-memory market beat."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime

from tradingagents import daily

logger = logging.getLogger(__name__)


def record(config: dict, basket: str, state, now: datetime):
    """Write pending fast alerts once, returning a state with those keys settled.

    ``daily.update_top`` supplies the same per-day lock used by slow scans, the CLI and
    Telegram.  A competing writer therefore wins a key harmlessly rather than being
    overwritten by this beat.
    """
    pending = dict(state.unwritten)
    if not pending:
        return state

    entries = {}
    for key, entry in pending.items():
        # The dict is stored when the alert is first found, so a later calm removal
        # or level change cannot alter what this key means.  Accept old in-memory
        # states from before this representation as a safe transition.
        if isinstance(entry, datetime):
            symbol, kind, level = key
            held = state.alerts.get((symbol, kind))
            if held is None:
                continue
            entry = {"at": entry, "level": level, "symbol": symbol, "kind": kind,
                     "message": held.message}
        entries[key] = entry

    written = set()

    def merge(old):
        body = old or {"runs": 0, "alerts": []}
        alerts = body.get("alerts") or []
        body["alerts"] = alerts
        existing = {(item.get("symbol"), item.get("kind"), item.get("level")) for item in alerts}
        for key, item in sorted(entries.items(), key=lambda pair: (pair[1]["at"], pair[0])):
            item = {**item, "at": item["at"].strftime("%H:%M")}
            if key not in existing:
                alerts.append(item)
            written.add(key)
        alerts.sort(key=lambda item: item.get("at", ""))
        return body

    daily.update_top(config, basket, now.date().isoformat(), "scans", merge)
    daily._sync_warehouse(config, basket, now.date().isoformat())
    return replace(state, recorded=frozenset(set(state.recorded) | written),
                   unwritten={key: value for key, value in pending.items() if key not in written})
