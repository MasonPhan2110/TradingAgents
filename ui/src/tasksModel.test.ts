import { describe, expect, test } from "vitest";
import type { Activity, RunStatus, Status, Task } from "./api";
import { status, tasks } from "./fixtures";
import { activityText, commandRow, confirmText, heading, leansText, taskRow } from "./tasksModel";

const run = (command: string, more: Partial<RunStatus> = {}): RunStatus =>
  ({ status: "running", command, started_at: "10:31", finished_at: null, error: null, report: null, ...more });
const base: Status = { ...status, day: "2026-11-06", phase: "open", run: null, scan: { running: true } };
const tcbs = (more: Partial<Status["tcbs"]>): Status => ({ ...base, tcbs: { ...base.tcbs, ...more } });
const failing: Status = { ...base, scan: { running: true, in_session: true, red: true, failures: 3 } };

describe("heading", () => {
  const blocked = "Quét giá, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.";
  const idle = "Mỗi lúc chỉ chạy một lệnh. Lệnh đã chạy thì không hủy được.";
  test.each<[string, Status, boolean, string, string]>([
    ["lost", base, true, "Mất kết nối tới TradingAgents", idle],
    ["scan failing", failing, false, "Quét giá lỗi 3 lần liên tiếp", idle],
    ["expired", tcbs({ expired: true, signed_in: false }), false, "TCBS đã hết hạn, đang dừng quét giá", blocked],
    ["signed out", tcbs({ signed_in: false }), false, "Chưa đăng nhập TCBS", blocked],
    ["a morning run", { ...base, run: run("morning") }, false, "Đang chạy báo cáo sáng", "Các lệnh khác chờ tới khi lệnh này xong."],
    ["an analysis", { ...base, run: run("research", { ticker: "HPG.VN" }) }, false, "Đang chạy phân tích HPG", "Các lệnh khác chờ tới khi lệnh này xong."],
    ["a ranking", { ...base, run: run("rank") }, false, "Đang chạy xếp hạng lại", "Các lệnh khác chờ tới khi lệnh này xong."],
    ["running out", tcbs({ seconds_left: 3540 }), false, "TCBS sắp hết hạn, còn 59 phút", idle],
    ["ready", base, false, "Hệ thống sẵn sàng, không có lệnh đang chạy", idle],
  ])("%s", (_, s, lost, title, sub) => {
    expect(heading(s, lost)).toEqual({ title, sub });
  });

  test("a failing scan comes before an expired sign-in, and a finished run is not running", () => {
    expect(heading({ ...failing, tcbs: { ...base.tcbs, expired: true } }, false).title).toBe("Quét giá lỗi 3 lần liên tiếp");
    expect(heading({ ...base, run: run("morning", { status: "done" }) }, false).title).toMatch(/sẵn sàng/);
  });
});

describe("commandRow", () => {
  const free = { ...tasks, collect_allowed: true };
  const out = tcbs({ signed_in: false });
  test.each(["research", "morning", "evening", "collect"] as const)("%s is locked while the connection is lost", (id) => {
    expect(commandRow(id, base, free, "HPG", true)).toEqual({ locked: true, note: "Mất kết nối, chưa chạy được lệnh", warn: false });
  });
  test("collecting waits for the close", () => {
    expect(commandRow("collect", base, tasks, "", false)).toEqual({ locked: true, note: "Chạy được sau 15:00", warn: false });
    expect(commandRow("collect", base, free, "", false)).toEqual({ locked: false, note: "Không gọi model AI", warn: false });
  });
  test.each(["morning", "evening"] as const)("%s needs TCBS", (id) => {
    expect(commandRow(id, out, free, "", false)).toEqual({ locked: true, note: "Bị chặn, cần đăng nhập TCBS", warn: true });
    expect(commandRow(id, base, free, "", false)).toEqual({ locked: false, note: "Gọi model AI, tốn tiền. Cần TCBS còn đăng nhập.", warn: false });
  });
  test("analysing and collecting do not need TCBS", () => {
    expect(commandRow("research", out, free, "HPG", false).locked).toBe(false);
    expect(commandRow("collect", out, free, "", false).locked).toBe(false);
  });
  test.each(["research", "morning", "evening", "collect"] as const)("%s waits for the run in progress", (id) => {
    expect(commandRow(id, { ...base, run: run("collect", { status: "started" }) }, free, "HPG", false))
      .toEqual({ locked: true, note: "Chờ lệnh đang chạy xong. Mỗi lúc chỉ chạy một lệnh.", warn: false });
  });
  test.each(["HPG", "hpg", "HPG.VN", "vn1.vn"])("the code %s is accepted", (code) => {
    expect(commandRow("research", base, free, code, false)).toEqual({ locked: false, note: "Gọi model AI, tốn tiền", warn: false });
  });
  test.each(["", "HP", "HPGX", "HPG.HN", "HP-"])("the code %j is refused", (code) => {
    expect(commandRow("research", base, free, code, false)).toEqual({ locked: true, note: "Nhập đủ 3 ký tự", warn: false });
  });
});

describe("commandRow of the ranking", () => {
  const out = tcbs({ signed_in: false });
  const busy = { ...base, run: run("rank") };
  const cost = "Gọi model AI, tốn tiền, là lệnh tốn nhất, thường 20–40 phút.";
  const lost = { locked: true, note: "Mất kết nối, chưa chạy được lệnh", warn: false };
  const blocked = { locked: true, note: "Bị chặn, cần đăng nhập TCBS", warn: true };
  const waiting = { locked: true, note: "Chờ lệnh đang chạy xong. Mỗi lúc chỉ chạy một lệnh.", warn: false };

  test("says what it costs, also while the session is open", () => {
    expect(tasks.collect_allowed).toBe(false);
    expect(commandRow("rank", base, tasks, "", false))
      .toEqual({ locked: false, note: `${cost} Cần TCBS còn đăng nhập.`, warn: false, cost });
  });
  test.each<[string, Status, boolean, object]>([
    ["a lost connection comes first", { ...out, run: run("rank") }, true, lost],
    ["then the sign-in", { ...out, run: run("rank") }, false, blocked],
    ["an expired sign-in", tcbs({ expired: true }), false, blocked],
    ["then the run in progress", busy, false, waiting],
    ["a run of another command", { ...base, run: run("collect") }, false, waiting],
  ])("is locked, without a cost: %s", (_, s, isLost, row) => {
    expect(commandRow("rank", s, tasks, "", isLost)).toEqual(row);
  });
  test.each(["research", "morning", "evening", "collect"] as const)("%s waits while a ranking runs", (id) => {
    expect(commandRow(id, busy, { ...tasks, collect_allowed: true }, "HPG", false)).toEqual(waiting);
  });
  test("an earlier lock keeps its own line while a ranking runs", () => {
    expect(commandRow("collect", busy, tasks, "", false).note).toBe("Chạy được sau 15:00");
    expect(commandRow("morning", { ...out, run: run("rank") }, tasks, "", false)).toEqual(blocked);
  });
  test.each(["research", "morning", "evening", "collect"] as const)("%s has no emphasised cost", (id) => {
    expect(commandRow(id, base, { ...tasks, collect_allowed: true }, "HPG", false)).not.toHaveProperty("cost");
  });
});

describe("confirmText", () => {
  const paid = "gọi model AI nên tốn tiền.";
  const again = "Chạy lại là gọi lại từ đầu.";
  const final = "Đã chạy thì không hủy được.";
  const plan = "Kế hoạch hiện tại sẽ được thay khi chạy xong.";
  test.each<[string | null | undefined, string, string]>([
    ["research", `12 agent ${paid} ${final}`, `12 agent ${paid} ${again} ${final}`],
    ["morning", `Báo cáo ${paid} ${final}`, `Báo cáo ${paid} ${again} ${final}`],
    ["evening", `Báo cáo ${paid} ${final}`, `Báo cáo ${paid} ${again} ${final}`],
    ["collect", `Báo cáo ${paid} ${final}`, `Báo cáo ${paid} ${again} ${final}`],
    [null, `Báo cáo ${paid} ${final}`, `Báo cáo ${paid} ${again} ${final}`],
    [undefined, `Báo cáo ${paid} ${final}`, `Báo cáo ${paid} ${again} ${final}`],
    ["rank", `Xếp hạng lại ${paid} ${final} ${plan}`, `Xếp hạng lại ${paid} ${again} ${final} ${plan}`],
  ])("of %s", (command, first, rerun) => {
    expect(confirmText(command)).toBe(first);
    expect(confirmText(command, true)).toBe(rerun);
  });
});

describe("taskRow", () => {
  const t = (id: Task["id"], more: Partial<Task> = {}): Task => ({ id, state: "ready", at: null, error: null, ...more });
  test.each<[string, Task, string, string]>([
    ["a scan in session", t("scan", { state: "running", phase: "open", at: "2026-11-06T13:14:00+07:00" }), "Đang chạy", "Mỗi 2 phút, gần nhất 13:14"],
    ["a scan from the day before", t("scan", { phase: "open", last_ok: "14:45", at: "2026-11-05T14:45:00+07:00" }), "Sẵn sàng", "Mỗi 2 phút, gần nhất 05/11 14:45"],
    ["a scan before the open", t("scan", { phase: "before" }), "Sẵn sàng", "Bắt đầu lúc 09:00"],
    ["a scan after the close", t("scan", { phase: "after" }), "Sẵn sàng", "Hết phiên"],
    ["a scan on a holiday", t("scan", { phase: "none" }), "Sẵn sàng", "Không có phiên"],
    ["a failing scan", t("scan", { state: "blocked", failures: 3 }), "Bị chặn", "Lỗi 3 lần liên tiếp"],
    ["a scan without TCBS", t("scan", { state: "blocked", failures: 0 }), "Bị chặn", "Cần đăng nhập TCBS"],
    ["a routine", t("morning"), "Sẵn sàng", "Cần TCBS còn đăng nhập"],
    ["a routine without TCBS", t("evening", { state: "blocked" }), "Bị chặn", "Cần đăng nhập TCBS"],
    ["a running routine", t("evening", { state: "running", at: "2026-11-06T15:02:00+07:00" }), "Đang chạy", "Từ 15:02"],
    ["a failed run", t("morning", { error: "boom" }), "Sẵn sàng", "Lần chạy gần nhất lỗi: boom"],
    ["a collection", t("collect", { at: "2026-11-06T08:05:00+07:00" }), "Sẵn sàng", "Gần nhất 08:05"],
    ["an older collection", t("collect", { state: "waiting", at: "2026-11-05T15:05:00+07:00" }), "Chờ hết phiên", "Gần nhất 05/11 15:05"],
    ["no collection yet", t("collect"), "Sẵn sàng", "Chưa thu thập lần nào"],
    ["no analysis yet", t("research"), "Sẵn sàng", "Mỗi lần một mã"],
    ["a finished analysis", t("research", { symbol: "HPG", at: "2026-11-06T10:40:00+07:00" }), "Sẵn sàng", "HPG xong lúc 10:40"],
    ["a failed analysis", t("research", { symbol: "HPG", at: "2026-11-06T10:40:00+07:00", error: "x" }), "Sẵn sàng", "HPG lỗi lúc 10:40"],
    ["a sign-in", t("tcbs", { at: "2026-11-07T09:00:00+07:00" }), "Sẵn sàng", "Hết hạn lúc 07/11 09:00"],
    ["an expired sign-in", t("tcbs", { state: "blocked", expired: true }), "Bị chặn", "Cần Smart OTP"],
    ["a ranking", t("rank"), "Sẵn sàng", "Cần TCBS còn đăng nhập"],
    ["a failed ranking", t("rank", { at: "2026-11-06T10:40:00+07:00", error: "boom" }), "Sẵn sàng", "Lần chạy gần nhất lỗi: boom"],
    ["a running ranking", t("rank", { state: "running", at: "2026-11-06T09:12:00+07:00" }), "Đang chạy", "Từ 09:12"],
    ["a ranking without TCBS", t("rank", { state: "blocked" }), "Bị chặn", "Cần đăng nhập TCBS"],
    ["no runner for the ranking", t("rank", { state: "off" }), "Tắt", "—"],
    ["DocGraph off", t("docgraph", { state: "off" }), "Tắt", "—"],
  ])("%s", (_, task, state, note) => {
    expect(taskRow(task, base)).toEqual({ state, note });
  });
  test("a served fast beat names both intervals", () => {
    const task = t("scan", { state: "running", phase: "open", at: "2026-11-06T13:14:00+07:00" });
    const status = { ...base, scan: { ...base.scan, fast: { running: true, at: "13:14", listings: { served: 30, total: 30 }, indices: { served: 2, total: 2 } } } };
    expect(taskRow(task, status).note).toBe("Giá mỗi 5 giây, tài khoản mỗi 2 phút, gần nhất 13:14");
  });
  test.each<[number, number, string]>([
    [0, 0, "Mỗi 2 phút, gần nhất 13:14"],
    [0, 2, "Mỗi 2 phút, gần nhất 13:14"], // AC-52 speaks of listings: indices alone do not count
  ])("%i listings and %i indices served", (listings, indices, note) => {
    const task = t("scan", { state: "running", phase: "open", at: "2026-11-06T13:14:00+07:00" });
    const status = { ...base, scan: { ...base.scan, fast: { running: true, at: "13:14", listings: { served: listings, total: 30 }, indices: { served: indices, total: 2 } } } };
    expect(taskRow(task, status).note).toBe(note);
  });
  test("an expired TCBS with nothing served keeps today's heading (UX-26, UX-27)", () => {
    expect(heading(tcbs({ expired: true, signed_in: false }), false).title).toBe("TCBS đã hết hạn, đang dừng quét giá");
  });
  test("an expired TCBS with only indices served keeps fast-beat wording", () => {
    const status = { ...tcbs({ expired: true, signed_in: false }), scan: { ...base.scan,
      fast: { running: true, listings: { served: 0, total: 0 }, indices: { served: 2, total: 2 } } } };
    expect(heading(status, false)).toEqual({
      title: "TCBS đã hết hạn, tài khoản đang giữ số cũ",
      sub: "Đọc tài khoản, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.",
    });
  });
  test("a failing scan says when it last tried", () => {
    const status = { ...base, scan: { running: true, last_try: "13:16" } };
    expect(taskRow(t("scan", { state: "blocked", failures: 3 }), status).note).toBe("Lỗi 3 lần liên tiếp, lần cuối 13:16");
  });
  test("without an API key the sign-in needs the terminal", () => {
    expect(taskRow(t("tcbs", { state: "blocked" }), base, false).note).toBe("Cần chạy lệnh trong terminal");
  });

  test("a failing slow scan keeps its heading while fast prices are served (design 3.3 changes only the TCBS lines)", () => {
    const status = { ...failing, scan: { ...failing.scan, fast: { running: true, listings: { served: 30, total: 30 }, indices: { served: 2, total: 2 } } } };
    expect(heading(status, false).title).toBe("Quét giá lỗi 3 lần liên tiếp");
  });

  test("signed out without an expiry, prices served: the line under the heading names the account (design 3.3)", () => {
    const status = { ...tcbs({ signed_in: false }), scan: { ...base.scan, fast: { running: true, listings: { served: 30, total: 30 }, indices: { served: 2, total: 2 } } } };
    expect(heading(status, false).sub).toBe("Đọc tài khoản, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.");
  });

  test("an expired TCBS keeps the account wording", () => {
    const status = { ...tcbs({ expired: true, signed_in: false }), scan: { ...base.scan, fast: { running: true, listings: { served: 30, total: 30 }, indices: { served: 2, total: 2 } } } };
    expect(heading(status, false)).toEqual({
      title: "TCBS đã hết hạn, tài khoản đang giữ số cũ",
      sub: "Đọc tài khoản, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.",
    });
  });

  test("an expired TCBS with only indices served keeps fast-price wording", () => {
    const status = { ...tcbs({ expired: true, signed_in: false }), scan: { ...base.scan, fast: { running: true, listings: { served: 0, total: 30 }, indices: { served: 2, total: 2 } } } };
    expect(heading(status, false)).toEqual({
      title: "TCBS đã hết hạn, tài khoản đang giữ số cũ",
      sub: "Đọc tài khoản, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.",
    });
  });
});

test.each<[Partial<Activity>, string]>([
  [{ kind: "run_start", command: "research", symbol: "HPG" }, "Bắt đầu phân tích HPG"],
  [{ kind: "run_start", command: "morning" }, "Bắt đầu báo cáo sáng"],
  [{ kind: "run_done", command: "research", symbol: "HPG", rating: "Hold" }, "Phân tích HPG xong, kết luận Hold"],
  [{ kind: "run_done", command: "research", symbol: "HPG", rating: null }, "Phân tích HPG xong, chưa đọc được kết luận"],
  [{ kind: "run_done", command: "collect" }, "Thu thập dữ liệu xong"],
  [{ kind: "run_error", command: "evening" }, "Báo cáo chiều dừng vì lỗi"],
  [{ kind: "run_start", command: "rank" }, "Bắt đầu xếp hạng lại"],
  [{ kind: "run_done", command: "rank" }, "Xếp hạng lại xong"],
  [{ kind: "run_error", command: "rank" }, "Xếp hạng lại dừng vì lỗi"],
  [{ kind: "report", type: "research", symbol: "HPG" }, "Đã lưu báo cáo phân tích HPG"],
  [{ kind: "report", type: "morning" }, "Đã lưu báo cáo sáng"],
  [{ kind: "report", type: "ranking" }, "Đã lưu bản xếp hạng"],
  [{ kind: "report", type: "other" }, "Đã lưu báo cáo"],
  [{ kind: "collect", symbols: 28 }, "Thu thập dữ liệu xong, 28 mã"],
  [{ kind: "alert", alert: { at: "10:49", level: "info", symbol: "HDB", kind: "in_zone", message: "Giá trong vùng mua." } }, "Cảnh báo HDB: giá trong vùng mua."],
])("activity %o reads %j", (item, text) => {
  expect(activityText({ at: "10:49", ...item } as Activity)).toBe(text);
});

test("the leans, with the unread ones only when there are any", () => {
  const none = { rows: [], buy: 0, hold: 1, sell: 0, unknown: 0 };
  expect(leansText(none)).toBe("Nghiêng mua 0, trung lập 1, nghiêng bán 0");
  expect(leansText({ ...none, unknown: 2 })).toBe("Nghiêng mua 0, trung lập 1, nghiêng bán 0, chưa rõ 2");
});
