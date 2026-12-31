# t420 live check

Checked 2026-12-31 at 07:40–07:42 (+07), before the session opened. The user's `market.db` was opened read-only; no TCBS request was made because the check was before the session and there was no usable signed-in session. The real store contained only `bars_1m`, `ticks`, and `collect_runs`; `flow_15m`, `day_summary`, `stream_latest`, and `stream_1m` were absent. With `day_totals=True`, `daily.flow_markdown(money_flow.read(...).day_record(...))` returned `Không có số liệu dòng tiền của ngày 2026-12-30. Chạy \`tradingagents collect\` để có.` for D=2026-12-30, and `Phiên chưa đóng cửa nên chưa có số liệu dòng tiền cả ngày.` for D=2026-12-31 before 15:00. `money_flow.read` returned `empty=True`, so the FPT card had no lines. No credentials or portfolio details are recorded. The real-data flow checks were not checked live because the required tables were absent.

## Safe replacement

The replacement was actually run on scratch data under `results_dir=/private/tmp/t420-live-check/results` and a derived temporary `market.db`; it used fake TCBS responses and no network. The captured outputs were:

- `results_dir`: `/private/tmp/t420-live-check/results`
- scan from websocket: `HDB price=21,800 ref=21,000 volume=500,000 source=websocket; foreign_buy=1,000 foreign_sell=3,000`.
- scan from REST fallback: `HDB price=20,000 ref=21,000 volume=1,000 source=rest; foreign_buy=500 foreign_sell=100`.
- evening **Dòng tiền** (the complete `daily.flow_markdown` output):

  ```text
  Nguồn: `collect` 1 mã, websocket 1 mã. Có số liệu cho 2/3 mã.
  - **Mua chủ động ròng**: TCB +60.0 tỷ (mua 71%)
  - **Bán chủ động ròng**: FPT -60.0 tỷ (mua 43%)
  - **Khối ngoại mua ròng**: TCB +30.0 tỷ
  - **Khối ngoại bán ròng**: FPT -40.0 tỷ
  ```
- one ranking card's flow lines (FPT, captured from the scratch fixture's `money_flow.read(...).lines("FPT")`):

  ```text
  Latest session 2026-10-29: buy ratio 72.73%; 5-session average 66.46% (3 of 5 sessions); 20-session average 66.46% (3 of 20 sessions).
  Large institutions (shark) net: latest 500 shares; 5-session 1,050 (3 of 5 sessions) shares; 20-session 1,050 (3 of 20 sessions) shares.
  Foreign net: latest 30 shares; 5-session 90 (3 of 5 sessions) shares; 20-session 90 (3 of 20 sessions) shares.
  Foreign room: 0 shares.
  ```

The three new alert kinds were not raised in this scratch price-source run: `sell_pressure` 0, `bid_dry` 0, `foreign_sell` 0. Threshold behaviour and missing-data wording were checked with scratch fixtures at the exact boundaries in the scan tests. A real-store websocket scan and REST scan were not possible before the session and without a usable sign-in, so the scratch price-source run is the replacement. The Hôm nay fixture was served by `.venv/bin/python` and checked in Chrome at 1440×900 and 360×900, in both `data-theme=light` and `data-theme=dark`; the alert list showed the three Vietnamese messages, `scrollWidth` equalled the viewport width in all four states, and no alert text exceeded its container. UI verification also recorded `npm run build` (pass) and `npx vitest run` (38 files, 1,134 tests pass). No threshold calibration judgement was made and constants were not changed.

Lint: `uvx ruff check tests/test_flow_docs.py` passed. The requested broad `uvx ruff check tradingagents cli tests` ran but reports 76 pre-existing findings in unrelated files; no unrelated lint changes were made.
