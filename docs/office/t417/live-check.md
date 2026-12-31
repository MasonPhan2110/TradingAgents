# t417: live run and checks (AC-44, AC-45, AC-46)

## Live run (AC-46): not run

`tradingagents stream` was not run live. When this step started it was Tuesday 2026-12-29, 15:01:51 Hanoi: the
session had closed at 15:00, and outside the session the command opens no connection. No sign-in was read or used,
and the real `market.db` was not touched.

| Asked for | Result |
|---|---|
| Start and end times | none |
| Listings followed, minutes stored, gaps | none |
| Unknown and malformed frames | none |
| Prices and total volumes against `tcbs.fetch_quote` | not compared |
| A minute's `volume` against `buy_volume + sell_volume` | not compared |
| One snapshot covering every listing | not seen |

What was seen live is only the probe of the same day, 13:31 to 13:35 (`requirements.md`, "Seen live"). It was made
with the probe script, not with this loop.

### Still unverified

- The loop and `market.db` against the real streams, for any length of time.
- A snapshot of over 2 listings (30 or more are asked for at once).
- Whether every subscription is honoured: a listing the server ignored would look like one that did not trade
  (volume 0). Compare the totals with REST.
- The opening and closing auctions, the lunch break, the time before 09:00, a holiday.
- A token expiring while connected, held listings outside HOSE, the meaning of `C002S900`.

### Command for a full session

Sign in first (`tradingagents login tcbs`; the token lasts 24 hours, so sign in that morning), make sure no other
`stream` or `ui` holds the connection, then before 09:00 on a trading day:

```bash
TRADINGAGENTS_MARKET_DB_PATH=/tmp/stream-check.db tradingagents stream VN30 --portfolio tcbs
```

Stop it with Ctrl+C after 15:00. The last line, `Khung tin lạ/hỏng: ...`, gives the unknown and malformed frames of
each stream (binary `tmh` frames, if any come, count as malformed). This line was added here so that the counts can
be read. Then, against the scratch file: count the rows of `stream_1m` per `time` for minutes and gaps, compare
`price` and `volume_total` of `stream_latest` with `tcbs.fetch_quote`, and `volume` with `buy_volume + sell_volume`
(they differ in the auctions, which have no active side).

## Checks (AC-44, AC-45)

- AC-1 to AC-43 were checked against the tests. Added: the opening auction (`test_market_stream_minutes.py`), the
  closing frame counts (`test_market_stream_closing.py`), and the documents (`test_market_stream_docs.py`).
- Tests of the stream, the client, layering, the documents and settings: 784 passed, 0 failed. They were run with the
  machine's `python -m pytest` (Anaconda 3.12, which prints NumPy warnings on import), not the project's `.venv`.
- `python scripts/codegraph.py --check`: "Code graph is up to date."
- The whole suite: not run in this step; Office runs it after the merge.
- `uvx ruff check tradingagents cli tests`: **not run**, the command needed an approval nobody could give and no
  other ruff is installed. It was therefore not compared with the base branch either.
