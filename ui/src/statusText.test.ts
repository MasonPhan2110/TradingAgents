import type { RunStatus, Status, Tcbs } from "./api";
import { status } from "./fixtures";
import type { StatusState } from "./status";
import { banners, dayText, priceText, runStrip, tcbsText, trouble, type Trouble } from "./statusText";

const S: Status = { ...status, day: "2026-12-22", phase: "open", price: { kind: "live", at: "10:42" } };

test.each([["none", "không có phiên"], ["before", "trước phiên"], ["open", "trong phiên"], ["after", "sau phiên"]])(
  "phase %s", (phase, text) => expect(dayText({ ...S, phase } as Status)).toBe(`Thứ Ba 22/12/2026, ${text}`));

test("a phase this page does not know leaves the day alone", () =>
  expect(dayText({ ...S, phase: "auction" } as unknown as Status)).toBe("Thứ Ba 22/12/2026"));

test("Sunday has its own name", () =>
  expect(dayText({ ...S, day: "2026-12-20", phase: "none" })).toBe("Chủ Nhật 20/12/2026, không có phiên"));

test.each([
  [{ kind: "live", at: "10:42" }, null, "Giá đang khớp, quét lúc 10:42", false],
  [{ kind: "last", at: "14:58" }, null, "Giá quét cuối phiên 14:58", false],
  [{ kind: "close", at: "2026-12-21" }, null, "Giá đóng cửa 21/12", false],
  [null, null, "Chưa quét giá lần nào", false],
  [{ kind: "live", at: "10:42" }, "stale", "Số cũ, quét lúc 10:42", true],
  [{ kind: "live", at: "10:42" }, "failing", "Số cũ, quét lúc 10:42", true],
  [{ kind: "live", at: "10:42" }, "lost", "Số cũ, quét lúc 10:42", true],
  [{ kind: "last", at: "14:58" }, "lost", "Giá quét cuối phiên 14:58", false],
  [{ kind: "close", at: "2026-12-22" }, "lost", "Giá đóng cửa 22/12", false],
])("price %j with trouble %s", (price, t, text, warn) =>
  expect(priceText({ ...S, price } as Status, t as Trouble)).toMatchObject({ text, warn }));

const tc = (o: Partial<Tcbs>) =>
  tcbsText({ signed_in: true, expired: false, expires_at: "2026-12-22T17:02+07:00", seconds_left: 22800, ...o });

test("TCBS", () => {
  const again = { href: "#/control?section=login", label: "Đăng nhập lại" };
  expect(tc({})).toEqual({ text: "TCBS còn 6 giờ 20 phút", warn: false });
  expect(tc({ seconds_left: 3600 })).toEqual({ text: "TCBS còn 1 giờ 0 phút", warn: false });
  expect(tc({ seconds_left: 3540 })).toEqual({ text: "TCBS còn 59 phút", warn: true, link: again });
  expect(tc({ seconds_left: 40 }).text).toBe("TCBS còn dưới 1 phút");
  expect(tc({ signed_in: false, expired: true, seconds_left: 0 }))
    .toEqual({ text: "TCBS đã hết hạn lúc 17:02", warn: true, link: again });
  expect(tc({ signed_in: false, expires_at: null, seconds_left: null }))
    .toMatchObject({ text: "TCBS chưa đăng nhập", link: { href: "#/control?section=login", label: "Đăng nhập" } });
  expect(tc({ expires_at: null, seconds_left: null })).toEqual({ text: "TCBS chưa rõ hạn", warn: true, link: again });
});

test("an older server: missing parts are hidden", () => {
  const { day, phase, price, kill, run, ...old } = S;
  expect(dayText(old)).toBeNull();
  expect(priceText(old, null)).toBeNull(); // absent, unlike null, which means never scanned
});

const state = (over: Partial<Status> = {}, lost = false): StatusState =>
  ({ status: { ...S, ...over }, lost, lastOk: "10:44", refresh: () => {} });
const scan = (o: object) => ({ scan: { ...S.scan, ...o } });

const fast = (listings: [number, number], indices: [number, number] = [0, 0]) => ({
  scan: { ...S.scan, fast: { running: true, at: "10:42", listings: { served: listings[0], total: listings[1] }, indices: { served: indices[0], total: indices[1] } } },
});

test.each([
  [fast([2, 2], [2, 2]), "Giá đang khớp, cập nhật lúc 10:42"],
  [fast([1, 2], [2, 2]), "Giá đang khớp, cập nhật lúc 10:42, 1 mã cập nhật mỗi 2 phút"],
  [fast([2, 2], [1, 2]), "Giá đang khớp, cập nhật lúc 10:42, 1 chỉ số cập nhật mỗi 2 phút"],
  [fast([1, 2], [1, 2]), "Giá đang khớp, cập nhật lúc 10:42, 1 mã và 1 chỉ số cập nhật mỗi 2 phút"],
])("fast status line: %j", (extra, text) => expect(priceText({ ...S, ...extra } as Status, null)?.text).toBe(text));

test("fast prices suppress a stale slow scan", () => {
  const s = { ...S, ...fast([2, 2]), scan: { ...S.scan, ...fast([2, 2]).scan, stale: true } } as Status;
  expect(trouble(state(s))).toBeNull();
  expect(priceText(s, trouble(state(s)))?.warn).toBe(false);
});

test("trouble: lost beats failing beats stale", () => {
  const all = scan({ red: true, in_session: true, stale: true });
  expect(trouble(state(all, true))).toBe("lost");
  expect(trouble({ status: null, lost: true, lastOk: null, refresh: () => {} })).toBe("lost");
  expect(trouble(state(all))).toBe("failing");
  expect(trouble(state(scan({ red: true, in_session: false })))).toBeNull();
  expect(trouble(state(scan({ stale: true })))).toBe("stale");
  expect(trouble(state({ ...scan({ stale: true }), price: { kind: "close", at: "2026-12-21" } }))).toBeNull();
  expect(trouble(state())).toBeNull();
  expect(trouble({ status: null, lost: false, lastOk: null, refresh: () => {} })).toBeNull();
});

const KILL = "Khóa lệnh KILL đang bật. Chỉ tắt được ngoài giao diện này.";
const failing = { red: true, in_session: true, failures: 3, last_try: "10:48", error: "timeout" };
const texts = (s: StatusState) => banners(s).map((b) => b.text);
const ids = (s: StatusState) => banners(s).map((b) => b.id);

test("banners: none in a normal state, or before the first answer", () => {
  expect(banners(state())).toEqual([]);
  expect(banners({ status: null, lost: false, lastOk: null, refresh: () => {} })).toEqual([]);
});

test("banners: each one's words and action", () => {
  expect(banners(state({ kill: true }))).toEqual([{ id: "kill", text: KILL, action: null }]);
  expect(banners(state({}, true))).toEqual([{ id: "lost", action: "retry",
    text: "Mất kết nối tới TradingAgents từ 10:44. Mọi màn đang giữ số cũ." }]);
  expect(banners({ status: null, lost: true, lastOk: null, refresh: () => {} }))
    .toEqual([{ id: "lost", text: "Mất kết nối tới TradingAgents.", action: "retry" }]);
  expect(banners(state(scan(failing)))).toEqual([{ id: "failing", action: "tasks",
    text: "Quét giá lỗi 3 lần liên tiếp, lần cuối lúc 10:48: timeout" }]);
  expect(banners(state(scan({ stale: true })))).toEqual([{ id: "stale", action: "tasks",
    text: "Số liệu đã cũ. Lần quét gần nhất lúc 10:42, bình thường quét mỗi 2 phút." }]);
});

test.each([null, "", undefined])("banners: a scan error of %j leaves a full sentence", (error) =>
  expect(texts(state(scan({ ...failing, error })))).toEqual(["Quét giá lỗi 3 lần liên tiếp, lần cuối lúc 10:48."]));

test("banners: what stays quiet, and the order of what does not", () => {
  expect(banners(state(scan({ ...failing, in_session: false })))).toEqual([]);
  expect(banners(state({ ...scan({ stale: true }), price: { kind: "close", at: "2026-12-21" } }))).toEqual([]);
  expect(ids(state({ kill: true, ...scan({ ...failing, stale: true }) }))).toEqual(["kill", "failing"]);
  expect(ids(state(scan(failing), true))).toEqual(["lost", "failing"]);
});

test("a failed slow scan says the account is old while fast prices continue", () => {
  const s = state({ ...fast([2, 2]), scan: { ...S.scan, ...fast([2, 2]).scan, red: true, in_session: true, failures: 4, last_try: "10:41", last_ok: "10:31", error: "timeout" } });
  expect(texts(s)).toEqual(["Tài khoản và lệnh khớp là số lúc 10:31, giá vẫn cập nhật. Quét lỗi 4 lần liên tiếp, lần cuối lúc 10:41: timeout"]);
});

test("a stale slow scan with fallback prices names the fallback count", () => {
  const s = state({ ...fast([1, 2], [2, 2]), scan: { ...S.scan, ...fast([1, 2], [2, 2]).scan, stale: true, last_ok: "10:31" } });
  expect(texts(s)).toEqual(["Tài khoản và lệnh khớp là số lúc 10:31, giá vẫn cập nhật, trừ 1 mã. Bình thường đọc mỗi 2 phút."]);
});

test("when both beats are old, the stale banner says both intervals", () => {
  const extra = fast([0, 0], [0, 0]);
  const s = state({ ...extra, scan: { ...S.scan, ...extra.scan, stale: true, last_ok: "10:31" }, price: { kind: "live", at: "10:31" } });
  expect(texts(s)).toEqual(["Số liệu đã cũ. Lần quét gần nhất lúc 10:31, bình thường giá cập nhật mỗi 5 giây, tài khoản mỗi 2 phút."]);
});

test("a lost connection still says the numbers are old, whatever the last fast status said", () => {
  const s = state(fast([2, 2], [2, 2]), true);
  expect(priceText(s.status!, trouble(s))).toEqual({ text: "Số cũ, quét lúc 10:42", warn: true });
});

test("a lost connection does not also raise the stale banner", () => {
  expect(ids(state(scan({ stale: true }), true))).toEqual(["lost"]);
});

test("when both beats are old, the stale banner gives the price's time, not a scan time of another day", () => {
  const extra = fast([0, 0], [0, 0]);
  const s = state({ ...extra, scan: { ...S.scan, ...extra.scan, stale: true, last_ok: "14:59" }, price: { kind: "live", at: "10:31" } });
  expect(texts(s)[0]).toContain("Lần quét gần nhất lúc 10:31,");
});

test("no listing or index served: the status line is as today", () => {
  const s = state(fast([0, 2], [0, 2]));
  expect(priceText(s.status!, trouble(s))).toEqual({ text: "Giá đang khớp, quét lúc 10:42", warn: false });
});

const run = (over: Partial<RunStatus>): RunStatus =>
  ({ status: "running", command: "research", ticker: "HPG", started_at: "10:31", finished_at: null,
    error: null, report: null, ...over });

test.each([
  ["research", "Đang phân tích HPG", "Đã phân tích xong HPG", "Phân tích HPG đã dừng vì lỗi"],
  ["morning", "Đang chạy báo cáo sáng", "Báo cáo sáng đã xong", "Báo cáo sáng đã dừng vì lỗi"],
  ["evening", "Đang chạy báo cáo chiều", "Báo cáo chiều đã xong", "Báo cáo chiều đã dừng vì lỗi"],
  ["collect", "Đang thu thập dữ liệu", "Thu thập dữ liệu đã xong", "Thu thập dữ liệu đã dừng vì lỗi"],
  ["rank", "Đang xếp hạng lại", "Xếp hạng lại đã xong", "Xếp hạng lại đã dừng vì lỗi"],
])("run strip: %s", (command, running, done, error) => {
  const tasks = "#/run";
  expect(runStrip(run({ command }))).toEqual({ state: "running", text: running, href: tasks });
  expect(runStrip(run({ command, status: "started" }))).toEqual({ state: "running", text: running, href: tasks });
  expect(runStrip(run({ command, status: "done" }))).toEqual({ state: "done", text: done, href: tasks });
  expect(runStrip(run({ command, status: "error" }))).toEqual({ state: "error", text: error, href: tasks });
});

test("run strip: the run screen even with a report, an analysis without a ticker, nothing to show", () => {
  expect(runStrip(run({ status: "done", report: "HPG 1.md" }))?.href).toBe("#/run");
  expect((["running", "done", "error"] as const).map((status) => runStrip(run({ status, ticker: null }))?.text))
    .toEqual(["Đang phân tích một mã", "Đã phân tích xong", "Phân tích mã đã dừng vì lỗi"]);
  expect(runStrip(run({ status: "idle" }))).toBeNull();
  expect(runStrip(run({ command: null }))).toBeNull();
  expect(runStrip(run({ command: "nosuch" }))).toBeNull();
  expect(runStrip(run({ command: "toString" }))).toBeNull();
});
