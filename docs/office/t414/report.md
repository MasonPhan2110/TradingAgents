# t414 — report

## Live check

Run on 2026-12-29, 10:05 Hanoi time (inside the session). The stored TCBS token had expired about five days earlier and
both streams refused it (error `211110`), so **none of the six questions is verified**. Details, control frames and the
commands to run again are in [live-check.md](live-check.md).

No symbol was received on either stream.

1. **Both streams open at once with one token:** not verified — token refused.
2. **`C002S900`, foreign trading or 15-minute supply and demand (against `fe` and `C002S60`):** not verified — token
   refused. Its meaning stays unclear.
3. **Symbols per subscription:** not verified — token refused. Largest number tried: 0.
4. **Price unit on each stream (against `tcbs.fetch_quote`, VND):** not verified — token refused, on REST too.
5. **Earlier part of the session from `tmh` and `C001`, on subscribing and after a reconnect:** not verified — token
   refused.
6. **`tmh` naming its symbol; `C001` per match or per minute:** not verified — token refused.

Before the live check is tried again, someone needs to run `tradingagents login tcbs`.
