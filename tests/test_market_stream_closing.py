"""The line ``MarketStream`` closes with: how many frames its clients could not read (t417: AC-46)."""

import pytest

from tests.test_market_stream_loop import world  # noqa: F401

pytestmark = pytest.mark.unit


def _counted(fake, unknown, malformed):
    fake.unknown_frames, fake.malformed_frames = unknown, malformed


def test_closing_tells_each_streams_unread_frames_over_all_its_connections(world):  # noqa: F811
    w = world("14:58:00")
    w.step()
    _counted(w.board, 2, 1)
    w.board.fail(RuntimeError("boom"))  # given up on, and started again a minute later
    w.until("15:00:00")
    _counted(w.board, 3, 4)
    _counted(w.history, 0, 5)
    w.until("15:00:40")

    w.loop.close()
    w.loop.close()

    assert w.told("Khung tin") == ["Khung tin lạ/hỏng: bảng giá 5/5, luồng khớp lệnh 0/5."]


def test_a_run_that_never_connected_tells_no_frames(world):  # noqa: F811
    w = world("08:00:00")
    w.step()

    w.loop.close()

    assert w.told("Khung tin") == []
