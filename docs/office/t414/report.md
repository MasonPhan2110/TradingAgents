# t414 — report

## Live check

Tried twice inside the morning session: on 2026-12-29, 10:05 Hanoi time with `probe.py`, and at 10:30 with the client
(`BoardStream`, then `HistoryStream`, asking for FPT and VCB), followed by `probe.py both` at 10:31.
The stored TCBS token had expired about five days earlier and both streams refused it (error `211110`), so **none of
the six questions is verified**. Details, control frames and the commands to run again are in
[live-check.md](live-check.md).

No symbol was received on either stream. The client read no record, counted 0 unknown and 0 malformed frames, and
raised `VendorNotConfiguredError` on each stream without retrying.

1. **Both streams open at once with one token:** not verified — token refused at 10:05 and 10:30, so the two were
   never signed in together. Symbols: none.
2. **`C002S900`, foreign trading or 15-minute supply and demand (against `fe` and `C002S60`):** not verified — token
   refused at 10:05 and 10:30; no `C002S900` or `fe` frame. Symbols asked for: FPT, VCB. Its meaning stays unclear.
3. **Symbols per subscription:** not verified — token refused at 10:05 and 10:30. Largest number tried: 0.
4. **Price unit on each stream (against `tcbs.fetch_quote`, VND):** not verified — token refused at 10:05 and 10:30;
   REST answered HTTP 401 for FPT at 10:05.
5. **Earlier part of the session from `tmh` and `C001`, on subscribing and after a reconnect:** not verified — token
   refused at 10:05 and 10:30; no `tmh` or `C001` frame. Symbols asked for: FPT, VCB.
6. **`tmh` naming its symbol; `C001` per match or per minute:** not verified — token refused at 10:05 and 10:30; no
   `tmh` or `C001` frame. Symbols asked for: FPT, VCB.

Before the live check is tried again, someone needs to run `tradingagents login tcbs`.
