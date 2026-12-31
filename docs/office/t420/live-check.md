# t420 live check

Checked 2026-12-31 after the market session. The market was closed and this worktree had no usable signed-in TCBS session, so no live request was made; these parts were not checked live. The user's market database was not opened. No credentials or portfolio details are recorded.

## Safe replacement

The replacement was actually run on scratch data under `results_dir=/private/tmp/t420-live-check/results` and a derived temporary `market.db`; it used fake TCBS responses and no network. The captured outputs were:

- `results_dir`: `/private/tmp/t420-live-check/results`
- scan from websocket: `HDB price=21,800 ref=21,000 volume=500,000 source=websocket; foreign_buy=1,000 foreign_sell=3,000`.
- scan from REST fallback: `HDB price=20,000 ref=21,000 volume=1,000 source=rest; foreign_buy=500 foreign_sell=100`.
- evening **Dòng tiền**: `Nguồn: \`collect\` 1 mã, websocket 1 mã. Có số liệu cho 2/3 mã.` followed by `Mua chủ động ròng: TCB +60.0 tỷ`, `Bán chủ động ròng: FPT -60.0 tỷ`, `Khối ngoại mua ròng: TCB +30.0 tỷ`, and `Khối ngoại bán ròng: FPT -40.0 tỷ`.
- one ranking card's flow lines (FPT, captured from the scratch fixture's `money_flow.read(...).lines("FPT")`):

  ```text
  Latest session 2026-10-29: buy ratio 72.73%; 5-session average 66.46% (3 of 5 sessions); 20-session average 66.46% (3 of 20 sessions).
  Large institutions (shark) net: latest 500 shares; 5-session 1,050 (3 of 5 sessions) shares; 20-session 1,050 (3 of 20 sessions) shares.
  Foreign net: latest 30 shares; 5-session 90 (3 of 5 sessions) shares; 20-session 90 (3 of 20 sessions) shares.
  Foreign room: 0 shares.
  ```

The three new alert kinds were not raised in this scratch price-source run: `sell_pressure` 0, `bid_dry` 0, `foreign_sell` 0. Threshold behaviour and missing-data wording were checked with scratch fixtures at the exact boundaries in the scan tests. Whether the user's `market.db` contains `stream_1m` or `stream_latest` was not checked because it was not opened. The Hôm nay screen was not checked in a browser because the market was closed and no live server session was started; UI build and vitest were the replacement. No threshold calibration judgement was made and constants were not changed.
