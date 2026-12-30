# t420 live check

Checked 2026-12-31 after the market session. The market was closed and this worktree had no usable signed-in TCBS session, so no live request was made; these parts were not checked live. The user's market database was not opened. No credentials or portfolio details are recorded.

## Safe replacement

The replacement used scratch data under a temporary `results_dir` and a derived temporary `market.db`, with the existing fake-store tests and no network:

- `results_dir`: `/private/tmp/t420-live-check/results`
- scan from websocket: exercised by `tests/test_scan_price_sources.py`; the quote source was `websocket`.
- scan from REST fallback: exercised by the same fake-request tests; the quote source was `rest`.
- evening **Dòng tiền**: exercised by `tests/test_evening_flow_criteria.py`, including the `collect` and websocket-source forms.
- one ranking card: exercised by `tests/test_rank_flow_criteria.py`; the card contained the latest-session flow lines.

The three new alert kinds were not raised in a live market run: `sell_pressure` 0, `bid_dry` 0, `foreign_sell` 0. Threshold behaviour and missing-data wording were checked with scratch fixtures at the exact boundaries in the scan tests. Because no stored live stream sample was available, no live threshold calibration judgement was made and constants were not changed.
