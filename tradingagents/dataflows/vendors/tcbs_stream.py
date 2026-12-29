"""TCBS's two market-data websockets (developers.tcbs.com.vn).

* **board** (:data:`BOARD_URL`, docs section 5.2): best three bids and asks,
  matches, the day's match history, foreign trading, price band, indices and
  put-through.
* **history** (:data:`HISTORY_URL`, docs section 5.10): price per match or
  minute (``C001``) and supply and demand (``C002S60``, ``C002S900``).

Live check, 2026-12-29 10:05 Hanoi time: the stored token had expired and TCBS
refused it on both streams (error ``211110``), so none of these is verified
(evidence in ``docs/office/t414/live-check.md``):

1. Whether both streams can be open at once with one token: not verified.
2. What ``C002S900`` means (foreign trading or 15-minute supply and demand):
   not verified, so its meaning is unclear.
3. How many symbols one subscription accepts: not verified.
4. The price unit of either stream: not verified. Prices are not to be rescaled.
5. Whether ``tmh`` and ``C001`` send the earlier part of the session, on
   subscribing or after a reconnect: not verified.
6. Whether ``tmh`` frames name their symbol, and whether ``C001`` is one record
   per match or per minute: not verified.

Seen with the refused token: before answering the sign-in, the board stream
sends ``d|33|15`` and the history stream ``d|33|30``.
"""

BOARD_URL = "wss://openapi.tcbs.com.vn/ws/thesis/v1/stream/normal"
HISTORY_URL = "wss://openapi.tcbs.com.vn/ws/ouranos/v1/stream"
