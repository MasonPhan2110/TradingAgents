"""The TCBS websocket client, on fake connections."""

from tradingagents.dataflows.vendors import tcbs_stream


def test_stream_addresses():
    assert tcbs_stream.BOARD_URL == "wss://openapi.tcbs.com.vn/ws/thesis/v1/stream/normal"
    assert tcbs_stream.HISTORY_URL == "wss://openapi.tcbs.com.vn/ws/ouranos/v1/stream"
