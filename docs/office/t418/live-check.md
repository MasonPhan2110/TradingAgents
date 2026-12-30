# AC-50 live check

- **Attempt:** 2026-12-30 13:08 Hanoi, `FPT.VN`, using a temporary `market.db` and temporary results directory under `.office-scratch/`. The tool performed TCBS GETs only; no request was sent to the user's market database.
- **Result:** not completed. `get_order_flow` returned `DATA_UNAVAILABLE` for every part after TCBS request failures. Its text was:

  ```text
  Order flow for FPT (as of 2026-12-30).
  No session data is stored on or before the requested date.
  TCBS serves only the current day; no past data was requested.
  active: unavailable — DATA_UNAVAILABLE: TCBS request failed
  intraday: unavailable — DATA_UNAVAILABLE: TCBS request failed
  groups: unavailable — DATA_UNAVAILABLE: TCBS request failed
  foreign: unavailable — DATA_UNAVAILABLE: TCBS request failed
  large_trades: unavailable — DATA_UNAVAILABLE: TCBS request failed
  price_levels: unavailable — DATA_UNAVAILABLE: TCBS request failed
  average_price: unavailable — DATA_UNAVAILABLE: TCBS request failed
  order_book: unavailable — DATA_UNAVAILABLE: TCBS request failed
  put_through: unavailable — DATA_UNAVAILABLE: TCBS request failed
  ```

- **Requests and time:** 2 requests, 1.017 seconds for the tool attempt. TCBS returned a failure and the retry also failed. No result rows or `collect_runs` statuses were saved; the temporary database was not created.
- **Comparison:** not done. Direct calls for TCBS `supply_demand_day` and board data also failed, so day figures could not be compared and there is no `mismatch` or `undated` result to assess.
- **Market Analyst report:** not run; this live attempt did not produce flow figures to check in a report.
- **Credentials:** no token or account information was printed or recorded. The attempt does not establish whether the failure was sign-in or TCBS/network availability.


## Read-only retry at 13:32 Hanoi

- The isolated FPT.VN run made 1 GET to the TCBS minute-bars endpoint in 0.513 seconds. TCBS explicitly refused the existing sign-in with HTTP 401. The run stopped with no session date, figures, or saved statuses, and the temporary database was not created.
- The board comparison and Market Analyst run remain not done. TCBS sign-in must be renewed before a meaningful live retry.
- The focused documentation checks passed (11 tests). Local Ruff 0.17.2 found the same 61 findings on the integration branch and s9. s9 introduced no new Ruff findings.


## Successful live retry after renewing TCBS sign-in

- **Attempt:** 2026-12-30T13:40:39.538328+07:00, FPT.VN. The tool made 41 read-only TCBS requests in 17.062 seconds. The board and supply-demand comparison made 2 additional requests.
- **Persistence:** the session was still open, so figures were provisional. No collect statuses were saved and the scratch market database was not created. This run does not exercise saving after the close.
- **Board comparison:** the board day matched the tool's session day (2026-12-30). Foreign buy and sell matched (266,856 and 380,170 shares). Foreign room was 425,413,713 in the tool and 425,413,513 on the later board read, a difference of 200 shares between reads. No cause is assumed.
- **Supply and demand comparison:** the tool's buy ratio of 0.383700 rounds to 0.384, the value returned by the vendor's 13:39 row at its reported precision. The two endpoints were read separately.
- **Market Analyst report:** ran the Market Analyst with Anthropic Claude Sonnet 5.5 and supplied the captured live tool output through its order-flow tool. It called that tool once and quoted foreign buy of 266,856 shares, foreign sell of 380,170 shares and net selling of 113,314 shares. It dated the figures 2026-12-30 and labeled them provisional. The analyst check used the captured public data and no portfolio context.

The tool returned:

```text
Order flow for FPT (as of 2026-12-30).
Reading taken at 2026-12-30T13:40:39.538328+07:00; these in-session figures are provisional, not final.
Active flow (2026-12-30; bsa-ext): buy volume 822,000 shares, sell volume 1,320,300 shares, net volume -498,300 shares, buy ratio 38.37%.
avg_5 active buy ratio (5 of 5 sessions, 2026-12-23 to 2026-12-29; bsa-month): buy ratio 46.52%.
avg_20 active buy ratio (20 of 20 sessions, 2026-12-02 to 2026-12-29; bsa-month): buy ratio 51.95%.
15-minute active flow (2026-12-30; bsa-ext; B/S/N in shares): 09:15:00 B 103,700 shares, S 70,100 shares, N 33,600 shares, buy ratio 59.67%; 09:30:00 B 83,900 shares, S 65,100 shares, N 18,800 shares, buy ratio 56.31%; 09:45:00 B 69,800 shares, S 59,200 shares, N 10,600 shares, buy ratio 54.11%; 10:00:00 B 48,500 shares, S 60,800 shares, N -12,300 shares, buy ratio 44.37%; 10:15:00 B 52,000 shares, S 76,300 shares, N -24,300 shares, buy ratio 40.53%; 10:30:00 B 72,800 shares, S 138,600 shares, N -65,800 shares, buy ratio 34.44%; 10:45:00 B 18,300 shares, S 116,600 shares, N -98,300 shares, buy ratio 13.57%; 11:00:00 B 7,400 shares, S 46,900 shares, N -39,500 shares, buy ratio 13.63%; 11:15:00 B 24,900 shares, S 72,600 shares, N -47,700 shares, buy ratio 25.54%; 13:00:00 B 104,500 shares, S 367,700 shares, N -263,200 shares, buy ratio 22.13%; 13:15:00 B 145,000 shares, S 157,600 shares, N -12,600 shares, buy ratio 47.92%; 13:30:00 (unfinished) B 91,200 shares, S 88,800 shares, N 2,400 shares, buy ratio 50.67%.
individuals (sheep) net flow (2026-12-30; bsa-ext): -15,000 shares.
sheep net flow over 5 sessions: unavailable — No matched volumes for this group in the closed sessions
sheep net flow over 20 sessions: unavailable — No matched volumes for this group in the closed sessions
mid-sized institutions (wolf) net flow (2026-12-30; bsa-ext): -200,100 shares.
wolf net flow over 5 sessions: unavailable — No matched volumes for this group in the closed sessions
wolf net flow over 20 sessions: unavailable — No matched volumes for this group in the closed sessions
large institutions (shark) net flow (2026-12-30; bsa-ext): -283,200 shares.
shark net flow over 5 sessions: unavailable — No matched volumes for this group in the closed sessions
shark net flow over 20 sessions: unavailable — No matched volumes for this group in the closed sessions
Foreign flow (2026-12-30; board): foreign net volume -113,314 shares, foreign buy volume 266,856 shares, foreign sell volume 380,170 shares.
Foreign net flow over 5 sessions: unavailable — No closed sessions with both foreign volumes
Foreign net flow over 20 sessions: unavailable — No closed sessions with both foreign volumes
Foreign room (2026-12-30; board): remaining room 425,413,713 shares.
Large trades (2026-12-30; ticks; threshold threshold 200,000,000 VND): 101 trades, total value 40,501,555,000 VND, buy value 12,639,320,000 VND, sell value 27,862,235,000 VND, unsided value 0 VND, share of traded value 41.41%; largest: 13:33:56 price 45,000 VND, volume 50,000 shares, value 2,250,000,000 VND; 10:48:06 price 45,150 VND, volume 34,700 shares, value 1,566,705,000 VND; 10:46:51 price 45,100 VND, volume 27,100 shares, value 1,222,210,000 VND; 13:02:34 price 45,050 VND, volume 24,500 shares, value 1,103,725,000 VND; 13:00:00 price 45,000 VND, volume 23,400 shares, value 1,053,000,000 VND.
Price levels (2026-12-30; ticks): price 45,000 VND, volume 393,300 shares, share of volume 18.17%; price 45,100 VND, volume 211,100 shares, share of volume 9.75%; price 45,050 VND, volume 190,500 shares, share of volume 8.80%.
Average price (2026-12-30; ticks): price 45,187 VND.
Order book (2026-12-30; board): bids bid price 45,050 VND, bid volume 14,900 shares; bid price 45,000 VND, bid volume 56,300 shares; bid price 44,950 VND, bid volume 48,700 shares; asks ask price 45,100 VND, ask volume 4,600 shares; ask price 45,150 VND, ask volume 3,200 shares; ask price 45,200 VND, ask volume 106,500 shares; imbalance 2.39%.
Put-through deals (2026-12-30; put_through): 0 deals, volume 0 shares, value 0 VND; largest: none recorded.
TCBS does not publish the thresholds for sheep (individuals), wolf (mid-sized institutions), or shark (large institutions); a large order can be split into several matches.
```
