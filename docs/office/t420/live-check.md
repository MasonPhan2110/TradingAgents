# t420 live check

Checked 2026-12-31 at 07:40–07:42 (+07), before the session opened. The user's `market.db` was opened read-only; no TCBS request was made because the check was before the session and there was no usable signed-in session. The real store contained only `bars_1m`, `ticks`, and `collect_runs`; `flow_15m`, `day_summary`, `stream_latest`, and `stream_1m` were absent. With `day_totals=True`, `daily.flow_markdown(money_flow.read(...).day_record(...))` returned `Không có số liệu dòng tiền của ngày 2026-12-30. Chạy \`tradingagents collect\` để có.` for D=2026-12-30, and `Phiên chưa đóng cửa nên chưa có số liệu dòng tiền cả ngày.` for D=2026-12-31 before 15:00. `money_flow.read` returned `empty=True`, so the FPT card had no lines. No credentials or portfolio details are recorded. The real-data flow checks were not checked live because the required tables were absent.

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

The three new alert kinds were not raised in this scratch price-source run: `sell_pressure` 0, `bid_dry` 0, `foreign_sell` 0. Threshold behaviour and missing-data wording were checked with scratch fixtures at the exact boundaries in the scan tests. A real-store websocket scan and REST scan were not possible before the session and without a usable sign-in, so the scratch price-source run is the replacement. The Hôm nay browser check was also not completed: the fixture server failed while importing pandas compiled for NumPy 1.x under NumPy 2.5.5, before it could serve the page; the sandbox separately rejected the localhost bind with EPERM. Therefore desktop/phone and light/dark rendering were not observed; UI build and vitest were the available replacements. No threshold calibration judgement was made and constants were not changed.
