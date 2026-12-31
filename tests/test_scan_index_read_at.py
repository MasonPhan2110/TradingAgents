"""The basis a scan hands to the fast beat also says when it read the indices (t425 s3: AC-37)."""

from datetime import timedelta

from tradingagents import rank, scan
from tradingagents.ui import fastbeat

from .test_scan_basis_criteria import NOW, Rest, _closes, _members, _row, _scan, _store, config  # noqa: F401


def test_the_basis_times_each_index_just_before_its_bars_are_read(config, monkeypatch):  # noqa: F811
    _members(config, "HDB")
    _store(config, _row("HDB"))
    Rest(monkeypatch, basket=["HDB"])
    clock = [NOW]
    monkeypatch.setattr(rank, "hanoi_now", lambda: clock[0])

    def bars(code, day):
        clock[0] = NOW + timedelta(seconds=30)
        return _closes([1700, 1717], start="2026-11-03")

    result = scan.run(config, "VN30", None, index_bars=bars)

    for code in fastbeat.INDEXES:
        assert result.basis.read_at[code] >= NOW.isoformat()
    assert result.basis.read_at["VNINDEX"] <= clock[0].isoformat()
