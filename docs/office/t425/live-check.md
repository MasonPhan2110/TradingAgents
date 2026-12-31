# Live check s12

Run: 2027-01-01, `Nhats-MacBook-Pro.local` (macOS arm64). The server was a fake
`create_app` instance with a `TemporaryDirectory` results directory, served at
`127.0.0.1:8711` (the real UI port 8700 was not used). No TCBS request, websocket
connection, or `~/.tradingagents` write was made.

## Browser check

At 1440 px the page rendered the navigation and the before-session status text
(`Chưa quét giá lần nào`, `Chưa có dữ liệu`) without an error. At 360 px the
navigation collapsed, the same status and task text remained readable, and
`document.documentElement.scrollWidth > innerWidth` was `false`. The browser
used the built `ui/dist` assets and the fake API routes.

The exact AC-49–AC-53 variants were also exercised by the existing status,
tasks, chart and screen tests: `Giá đang khớp, cập nhật lúc HH:MM`, fallback
`N mã cập nhật mỗi 2 phút` / `chỉ số`, `Giá đang khớp, quét lúc HH:MM`,
`giá lúc HH:MM`, the fresh-price/old-account banner, `Giá mỗi 5 giây, tài
khoản mỗi 2 phút`, and the chart lines `giá cập nhật mỗi 5 giây` /
`giá quét mỗi 2 phút`.

## Measurements

With 30 synthetic listings and 250 synthetic journal days, on the same machine:

- one `fastbeat.beat`: **0.482 ms**;
- one overview push build: **27.240 ms**.

The benchmark used only in-memory state and scratch journal files. It did not
measure a real TCBS account, a real websocket, or a Raspberry Pi; those remain
untested.
