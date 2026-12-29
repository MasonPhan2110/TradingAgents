# t414 — live check of TCBS's market-data websockets

Run on 2026-12-29 (Tuesday), 10:05–10:06 Hanoi time, inside the morning session, with `probe.py`. It read only: no
sign-in, no order, no `/ws/aither`. Connected for under a minute in all.

## Result: the token was refused, so no question is answered

`tcbs.token()` returned a token that had expired about 123 hours earlier (read from its `exp` claim; it was issued
147 hours earlier, so it lived 24 hours). Both streams answered the sign-in with error `211110`, and the REST quote
endpoint answered HTTP 401. Signing in again is out of bounds for this check (AC-35).

**To verify:** sign in (`tradingagents login tcbs`), then, during 09:15–11:30 or 13:00–14:30 on a working day, run
from the repository root:

```
python docs/office/t414/probe.py both   .office-scratch/live   # about 3 minutes: questions 1, 2, 4, 6
python docs/office/t414/probe.py replay .office-scratch/live   # under 1 minute:  questions 5, 6
python docs/office/t414/probe.py many   .office-scratch/live   # about 1 minute:  question 3
```

These three scenarios have not run past the sign-in yet, so expect to fix the script if the server differs from the
documentation.

## Second attempt, with the client itself: refused again

2026-12-29, 10:30–10:31 Hanoi time, inside the morning session. The stored token was the same one, by then expired
about 123.5 hours. Read only, no new sign-in.

`BoardStream` (asked for FPT, VCB on `bp bi tm mp op fe tmh`) and then `HistoryStream` (asked for FPT, VCB on
`C001 C002S60 C002S900`) each raised `VendorNotConfiguredError` within two seconds, naming error `211110`. The
subscriptions were never sent, because the sign-in was not accepted.

| Stream | Records per channel | `unknown_frames` | `malformed_frames` | `reconnects` |
|---|---|---|---|---|
| board | none | 0 | 0 | 0 |
| history | none | 0 | 0 | 0 |

So the client's handling of a refused token is verified against the real server. Its decoding of data frames is not:
none arrived.

`probe.py both` was run again at 10:31 for the open questions. The board stream answered `d|33|15`, then `d|0|` with
error `211110`, then `d|34|1`, and the script stopped at the sign-in.

## The six questions

Each was tried at 10:05 and again at 10:30 Hanoi time on 2026-12-29. No symbol was received on either stream.

| # | Question | Symbols | Evidence | Conclusion |
|---|---|---|---|---|
| 1 | Is either stream refused or dropped when both are open with one token? | none | Token refused on both (`211110`); the two were never signed in together | not verified: token refused |
| 2 | Is `C002S900` foreign trading or 15-minute supply and demand? | none | No `C002S900` or `fe` frame received | not verified: token refused. Treat the meaning as unclear |
| 3 | How many symbols does one subscription accept? | none | No subscription was made; largest number tried: 0 | not verified: token refused |
| 4 | What is the price unit on each stream? | FPT (REST) | No data frame; `tcbs.fetch_quote("FPT")` answered HTTP 401 | not verified: token refused |
| 5 | Do `tmh` and `C001` send the earlier part of the session, also after a reconnect? | none | No `tmh` or `C001` frame received | not verified: token refused |
| 6 | Do `tmh` frames name their symbol? Is `C001` per match or per minute? | none | No `tmh` or `C001` frame received | not verified: token refused |

## Frames received

No data frame (`s|<id>|…`, including `s|38`, or `CODE|SYMBOL|…`) was received, so there is no sample of any.

Control frames, as recorded. The probe cuts the `d|0` answer down to its success flag and error code, so that line is
not verbatim.

Board (`wss://openapi.tcbs.com.vn/ws/thesis/v1/stream/normal`):

```
10:05:43.999  d|33|15
10:05:44.168  d|0|{"success": false, "error_code": "211110"}
10:05:47.946  d|34|1
10:05:52.612  d|34|1
```

History (`wss://openapi.tcbs.com.vn/ws/ouranos/v1/stream`):

```
10:05:54.843  d|33|30
10:05:55.028  d|0|{"success": false, "error_code": "211110"}
```

What this shows:

- The history stream announces `d|33|30`, not the `d|33|15` of the documentation and of the board.
- The board sent `d|34|1` although nothing had been subscribed: only the sign-in and the `d|p|||` keepalives had gone
  out. So `d|34|1` is not only a subscription acknowledgement.
- Neither server closed the connection in the roughly 10 seconds after refusing the token.
- No `d|p|||` came back from the server.

## Read in the documentation, not checked against the server

- Section 5.2 also documents subscribing by board, `d|s|ro|<channels>|1,2,3`. The client does not do this; the task
  `stream-recorder` may want to consider it.
- Section 5.2 says a token lives up to 8 hours; the expired one here had a 24-hour life.
