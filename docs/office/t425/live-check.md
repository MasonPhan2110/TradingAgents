# Live check s12

Run: 2027-01-01, `Nhats-MacBook-Pro.local` (macOS arm64). Four fake
`create_app` instances used a `ScanLoop` with an in-session fake clock, fake
`read_book`, `run` and `read_live`, and a `TemporaryDirectory` results directory.
The browser helper selected `127.0.0.1:59179`, `59196`, `59212` and `59228`
(the real UI port 8700 was not used). No TCBS request, websocket connection, or
`~/.tradingagents` write was made.

## Browser check

The browser loaded the real built interface at 1440 px, navigated to Tác vụ and
the HDB chart, triggered a new fast alert through the fake server, toggled the
theme through `data-theme="light"` and the system/dark state, then checked 360
px. Every run reported `overflow: false`. The alert bar read `Cảnh báo mới:
TCB vừa biến động mạnh lúc 09:00` (and HDB in the all-served run); the updated
row visibly included `Theo dõi 09:00 Mới`.

Observed screen words by fake state:

- all listings and indices served: `Giá đang khớp, cập nhật lúc 09:00`,
  `Giá mỗi 5 giây, tài khoản mỗi 2 phút, gần nhất 09:00`, and the chart line
  `giá cập nhật mỗi 5 giây`;
- one listing and one index on fallback: `Giá đang khớp, cập nhật lúc 09:00,
  1 mã và 1 chỉ số cập nhật mỗi 2 phút`, HDB `giá lúc 09:00`, and
  `giá quét mỗi 2 phút` on its chart;
- no listing or index served: `Giá đang khớp, quét lúc 09:00`,
  `Mỗi 2 phút, gần nhất 09:00`, and `giá quét mỗi 2 phút`;
- three failed slow scans after the initial successful scan: `Tài khoản và lệnh
  khớp là số lúc 09:00, giá vẫn cập nhật. Quét lỗi 3 lần liên tiếp, lần cuối
  lúc 09:06: fake slow scan`, while the status still said `Giá đang khớp,
  cập nhật lúc 09:06`, and the chart said `giá cập nhật mỗi 5 giây`.

These observations cover AC-49–AC-53 directly on the screens, including the
previously missing `Giá đang khớp, quét lúc HH:MM` case and the alert bar/
`Mới` row in both wide and narrow layouts.

## Measurements

With 30 synthetic listings, both indices, a scratch `market.db` written by
`market_stream.Store`, 250 synthetic journal days, and 250 daily bars per
listing, on the same machine:

- one complete `ScanLoop.fast_tick()` (SQLite open, the two `live_state`
  queries, `fastbeat.beat`, and state publication): **1.083 ms**;
- one overview push build: **30.796 ms**;
- one listing chart push build, including its daily-bar read:
  **34.816 ms**;
- an overview plus its listing chart, representing the combined push for a page
  following a listing: **65.612 ms**.

The beat and push measurements used only scratch SQLite/journal data and no
real TCBS account or websocket. They were not run on a Raspberry Pi; that
remains untested.
