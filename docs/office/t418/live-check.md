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
