import { readFileSync } from "node:fs";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Results, ResultsView, RunStatus, Status } from "./api";
import { status as STATUS } from "./fixtures";
import ResultsScreen from "./ResultsScreen";
import { nothingYet, results, view } from "./resultsFixtures";
import { StatusProvider } from "./status";

type Answer = { code: number; body: unknown } | "down";
let got: Answer, posted: Answer, status: Status;
let calls: string[];
let held: (() => void)[] | null;     // answers kept back while not null
const scroll = vi.fn();

const ok = (body: ResultsView): Answer => ({ code: 200, body });

beforeEach(() => {
  vi.useFakeTimers();
  got = ok(view());
  posted = ok(view({ running: true, started_at: "2026-02-10T10:40:00+07:00" }));
  status = { ...STATUS, day: "2026-02-10" };
  calls = [];
  held = null;
  scroll.mockReset();
  Element.prototype.scrollIntoView = scroll;
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    const mine: Answer = url === "/api/status" ? { code: 200, body: status } : url === "/api/reports" ? { code: 200, body: [] } : init?.method === "POST" ? posted : got;
    if (url === "/api/results") calls.push(init?.method ?? "GET");
    const answer = mine === "down" ? Promise.reject(new Error("down"))
      : Promise.resolve({ ok: mine.code < 400, status: mine.code, json: () => Promise.resolve(mine.body) } as Response);
    if (!held || url === "/api/status") return answer;
    const queue = held;
    return new Promise((done) => { queue.push(() => done(answer)); });
  }));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const open = async (answer?: ResultsView, hash = "#/results") => {
  if (answer) got = ok(answer);
  const page = render(<StatusProvider><ResultsScreen hash={hash} memory={new Map()} /></StatusProvider>);
  await act(async () => {});
  return page;
};
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const click = (el: HTMLElement) => act(async () => { fireEvent.click(el); });
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const title = () => screen.getByRole("heading", { level: 1 }).textContent;
const section = (n: number) => screen.getByRole("heading", { level: 2, name: new RegExp(`^${n}\\. `) }).closest("section")!;
const table = (n: number) => within(section(n)).getByRole("table");
const rows = (n: number) => within(table(n)).getAllByRole("row").slice(1);
const cells = (row: HTMLElement) => within(row).getAllByRole("cell").map((c) => c.lastElementChild?.textContent ?? c.textContent);
const long = (n: number): Results => ({
  ...results,
  picks: { ...results.picks, rows: Array.from({ length: n }, (_, i) => ({ ...results.picks.rows[2], id: `r${i}`, as_of: `2026-01-${String(28 - i).padStart(2, "0")}` })) },
});

test("the server's words, the five lines with their counts and levels, and when it was computed", async () => {
  await open();
  expect(title()).toBe(results.title);
  expect(screen.getByText(results.sub)).toBeInTheDocument();
  const lines = within(screen.getByRole("list", { name: "Tóm tắt năm câu" })).getAllByRole("listitem");
  expect(lines).toHaveLength(5);
  results.questions.forEach((q, i) => {
    for (const text of [q.answer, q.value, q.count, i < 4 ? "Chưa đủ để kết luận" : "Đủ để tin là không có ích"])
      expect(lines[i]).toHaveTextContent(text);
  });
  expect(screen.getByText(/^Kết quả tính tới/)).toHaveTextContent("Kết quả tính tới giá đóng cửa 09/02");
  expect(screen.getByText(/^Tính lúc/)).toHaveTextContent("Tính lúc 08:06");
  expect(screen.getByText("Miễn phí, không gọi AI")).toBeInTheDocument();
  expect(button("Tính lại")).toBeEnabled();
  expect(calls).toEqual(["GET"]);
  await wait(10_000);
  expect(calls).toEqual(["GET"]);      // asked again only while it computes
});

test("a result of another day says which day it was computed on", async () => {
  status = { ...status, day: "2026-02-12" };
  await open();
  expect(screen.getByText(/^Tính lúc/)).toHaveTextContent("Tính lúc 10/02 08:06");
});

test("5 and 20 sessions change the table, the figure and the level of question 1", async () => {
  await open();
  const [five, twenty] = [button("5 phiên sau"), button("20 phiên sau")];
  expect(twenty).toHaveAttribute("aria-pressed", "true");
  expect(section(1)).toHaveTextContent("+0,5 điểm % so với ETF VN30, 1/2 bản hơn");
  expect(section(1)).toHaveTextContent("2 bản, 1 đợt tách biệt");
  expect(cells(rows(1)[2])).toEqual(["06/01", "+3,0%", "+1,5%", "+1,2%", "+1,8", "6/10"]);
  expect(within(table(1)).getByRole("columnheader", { name: "Trung bình rổ" })).toBeInTheDocument();
  await click(five);
  expect(five).toHaveAttribute("aria-pressed", "true");
  expect(section(1)).toHaveTextContent("−0,3 điểm % so với ETF VN30, 1/3 bản hơn");
  expect(section(1)).toHaveTextContent("3 bản, 2 đợt tách biệt");
  expect(section(1)).toHaveTextContent("Đủ để tin là không có ích");
  expect(cells(rows(1)[2])).toEqual(["06/01", "+1,2%", "+1,0%", "+0,2"]);
  expect(within(table(1)).queryByRole("columnheader", { name: "Trung bình rổ" })).toBeNull();
});

test("a waiting ranking shows dashes and how far it is; gains and losses have their colour", async () => {
  await open();
  expect(cells(rows(1)[0])).toEqual(["02/02", "—", "—", "—", "chờ, 4/20 phiên", "—"]);
  expect(within(rows(1)[2]).getByText("+1,8")).toHaveClass("up");
  expect(within(rows(1)[3]).getByText("−0,8")).toHaveClass("down");
  expect(within(rows(1)[2]).getByRole("link")).toHaveAttribute("href", "#/results?ranking=VN30_2026-01-06_200000");
});

test("a ranking whose pick has no prices is not said to be waiting", async () => {
  await open(view({ result: { ...results, missing: ["BBB"] } }));
  expect(cells(rows(1)[0])).toEqual(["02/02", "—", "—", "—", "không đo được", "—"]);
  expect(section(2)).not.toHaveTextContent("Đang chờ");
});

test("pressing a line of the summary moves the focus to its section", async () => {
  await open();
  await click(button("Cắt lỗ có đúng không? Xem chi tiết"));
  expect(screen.getByRole("heading", { name: "3. Cắt lỗ có đúng không?" })).toHaveFocus();
  expect(scroll).toHaveBeenCalled();
});

test("more than 10 rows show 8 and a button for all", async () => {
  await open(view({ result: long(11) }));
  expect(rows(1)).toHaveLength(8);
  await click(button("Xem cả 11 bản"));
  expect(rows(1)).toHaveLength(11);
  expect(screen.queryByRole("button", { name: /^Xem cả/ })).toBeNull();
  expect(screen.getByRole("heading", { name: /^1\. / })).toHaveFocus();
});

test("10 rows are shown whole", async () => {
  await open(view({ result: long(10) }));
  expect(rows(1)).toHaveLength(10);
  expect(screen.queryByRole("button", { name: /^Xem cả/ })).toBeNull();
});

test("question 2: what was saved and given up, the waiting ones named, a plan without tranches and a mark for the unchecked", async () => {
  await open();
  expect(section(2)).toHaveTextContent("+0,4 điểm % so với mua hết ngay từ đầu, 1/2 bản hơn");
  expect(section(2)).toHaveTextContent("Đỡ lỗ 1,4 điểm %1 bản, khi các mã giảm giá");
  expect(section(2)).toHaveTextContent("Bớt lãi 0,6 điểm %1 bản, khi các mã tăng giá");
  expect(section(2)).toHaveTextContent("Đang chờ: bản 02/02 (4/20 phiên).");
  expect(rows(2)).toHaveLength(3);
  expect(rows(2)[0]).toHaveTextContent("không có kế hoạch theo đợt");
  expect(rows(2)[1]).toHaveTextContent("có điều kiện chưa kiểm tra được");
  expect(section(2)).toHaveTextContent("Bản có điều kiện chưa kiểm tra được đầy đủ trên bản ghi, nên có thể đã đạt sớm hơn, hoặc đã đạt mà không thấy.");
  expect(rows(2)[2]).not.toHaveTextContent("có điều kiện chưa kiểm tra được");
  expect(within(rows(2)[1]).getByRole("cell", { name: "Theo kế hoạch +2,4%, mua hết ngay +3,0%" })).toBeInTheDocument();
  expect(rows(2)[1]).toHaveTextContent("60%");
});

test("question 3: right and wrong are told by words and marks, without the colours of gains", async () => {
  await open();
  expect(section(3)).toHaveTextContent("1/2 cắt đúng sau 20 phiên, giá trung bình +0,4%");
  expect(section(3)).toHaveTextContent("Sau 5 phiên: 2/3 lần giá thấp hơn lúc thủng, trung bình −0,6%.");
  expect(rows(3)[0]).toHaveTextContent("chờ, 1/5 phiên");
  expect(rows(3)[1]).toHaveTextContent("chờ, 8/20 phiên");
  for (const [row, word] of [[2, "bán hụt"], [3, "cắt đúng"]] as const) {
    const verdict = within(rows(3)[row]).getByText(word);
    expect(verdict.closest(".up, .down")).toBeNull();
    expect(verdict.querySelector("svg")).not.toBeNull();
  }
  expect(within(rows(3)[3]).getByRole("link", { name: "AAA, mở chi tiết mã" })).toHaveAttribute("href", "#/chart/AAA");
  expect(rows(3)[3]).toHaveTextContent("20.000");
});

test("a price unchanged after a break is neither right nor wrong", async () => {
  await open(view({ result: { ...results, stops: { ...results.stops, rows: [{ ...results.stops.rows[2], r20: 0 }] } } }));
  expect(rows(3)[0]).toHaveTextContent("không đổi");
});

test("questions 4 and 5: the groups by name, the unscored one without a score, the order, and links to those measured", async () => {
  await open();
  expect(section(4)).toHaveTextContent("5/9 đúng lời khuyên mua và bán, sau 5 phiên");
  expect(section(4)).toHaveTextContent("12 lượt, trong đó 3 lượt Giữ không chấm");
  expect(rows(4).map((r) => r.querySelector("a")!.textContent)).toEqual(["Mua thêm", "Giữ", "Bán bớt", "Bán hết"]);
  expect(within(rows(4)[2]).getByRole("link")).toHaveAttribute("href", "#/results?advice=trim");
  expect(rows(4)[1]).toHaveTextContent("Không chấm đúng, sai");
  expect(within(rows(4)[1]).getAllByRole("cell")[3]).toHaveTextContent("—");
  expect(section(5)).toHaveTextContent("10 lượt, trong đó 2 lượt Hold không chấm");
  expect(within(rows(5)[1]).getByRole("link")).toHaveAttribute("href", "#/results?rating=Overweight");
  expect(rows(5)[2]).toHaveTextContent("Ngược, cao hơn Overweight");
  expect(within(rows(5)[4]).queryByRole("link")).toBeNull();
  expect(rows(5)[4]).toHaveTextContent("Chưa có lượt");
  // points stand on the side of their figure
  expect(rows(5)[0].querySelector<HTMLElement>(".dot")!.style.left).toMatch(/^[5-9]\d/);
});

test("nothing measured yet: the levels say so and only the waiting ranking is listed", async () => {
  await open(view({ result: nothingYet }));
  expect(title()).toBe(nothingYet.title);
  expect(section(1)).toHaveTextContent("Chưa bản nào đủ 20 phiên. 0 bản đã đo");
  expect(section(2)).toHaveTextContent("Bản 02/02 đang chờ, mới qua 4 phiên.");
  expect(section(3)).toHaveTextContent("Chưa có lần nào thủng mức cắt lỗ.");
  expect(section(4)).toHaveTextContent("Chưa lượt nào đủ 5 phiên.");
  expect(screen.getAllByRole("table")).toHaveLength(1);
});

test("the side column: the levels, how it is measured, and what is due", async () => {
  await open();
  expect(screen.getByRole("heading", { name: "Mức bằng chứng" })).toBeInTheDocument();
  expect(screen.getByText("Bản 02/02, sau 5 phiên").parentElement).toHaveTextContent("10/02");
});

test("never computed: says what it does and offers the button", async () => {
  await open(view({ result: null }));
  expect(title()).toBe("Chưa tính lần nào");
  expect(screen.getByText(/mất khoảng một phút/)).toHaveTextContent("không gọi AI");
  expect(screen.queryByRole("table")).toBeNull();
  await click(button("Tính"));
  expect(calls).toEqual(["GET", "POST"]);
  expect(button("Đang tính")).toBeDisabled();
});

test("computing: the button is locked, the old figures stay with their time, then the end is announced", async () => {
  await open();
  await click(button("Tính lại"));
  expect(button("Đang tính")).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("Đang tải giá và tính lại Có thể mất vài chục giây. Các số bên dưới là kết quả lúc 08:06.");
  expect(screen.getByRole("status")).toHaveFocus();
  expect(rows(1)).toHaveLength(4);
  got = posted;
  await wait(2000);
  expect(calls).toEqual(["GET", "POST", "GET"]);
  got = ok(view({ result: { ...results, computed_at: "2026-02-10T10:41:00+07:00" } }));
  await wait(2000);
  expect(screen.getByRole("status")).toHaveTextContent("Tính xong lúc 10:41 Chưa có lượt nào mới tới hạn, kết quả không đổi.");
  expect(screen.getByRole("status")).toHaveFocus();
  expect(button("Tính lại")).toBeEnabled();
  await wait(10_000);
  expect(calls).toHaveLength(4);
});

test("figures that changed are not said to be the same", async () => {
  await open(view({ running: true }));
  got = ok(view({ result: { ...results, computed_at: "2026-02-10T10:41:00+07:00", closes_to: "2026-02-10" } }));
  await wait(2000);
  expect(screen.getByRole("status")).toHaveTextContent("Tính xong lúc 10:41 Các số bên dưới là kết quả mới.");
});

test("a failed run keeps the last result, says when and why, and offers to retry", async () => {
  await open(view({ error: { at: "2026-02-10T10:40:00+07:00", message: "Không tải được giá ETF VN30." } }));
  expect(screen.getByRole("alert")).toHaveTextContent("Không tính được lúc 10:40. Không tải được giá ETF VN30. Đang giữ kết quả lúc 08:06.");
  expect(rows(1)).toHaveLength(4);
  await click(button("Thử lại"));
  expect(calls).toEqual(["GET", "POST"]);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a run that fails at once is answered with its error, and the button is there again", async () => {
  await open(view({ result: null }));
  posted = ok(view({ result: null, error: { at: "2026-02-10T10:40:00+07:00", message: "Không tính được kết quả." } }));
  await click(button("Tính"));
  expect(screen.getByRole("alert")).toHaveTextContent("Không tính được lúc 10:40. Không tính được kết quả.");
  expect(screen.getByRole("alert")).not.toHaveTextContent("Đang giữ");
  expect(button("Tính")).toBeEnabled();
  expect(button("Tính")).toHaveFocus();
});

test("a refusal shows the server's reason", async () => {
  await open();
  posted = { code: 409, body: { detail: "Đang có lệnh khác chạy." } };
  await click(button("Tính lại"));
  expect(screen.getByRole("alert")).toHaveTextContent("Đang có lệnh khác chạy.");
  expect(screen.getByRole("alert")).toHaveFocus();
  expect(button("Tính lại")).toBeEnabled();
});

const LATER = "2026-02-10T10:41:00+07:00";
/** A run pressed and seen to its end. */
const finish = async () => {
  await open();
  await click(button("Tính lại"));
  got = ok(view({ result: { ...results, computed_at: LATER } }));
  await wait(2000);
  expect(screen.getByRole("status")).toHaveTextContent("Tính xong lúc 10:41");
};

test("a run cut short after a finished one is said to have stopped, not to have finished", async () => {
  await finish();
  posted = ok(view({ running: true, result: { ...results, computed_at: LATER } }));
  await click(button("Tính lại"));
  await wait(2000);                            // the server is back, idle, with the old result
  expect(screen.queryByText(/Tính xong/)).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent("Lần tính trước bị dừng giữa chừng. Bấm Tính lại.");
  expect(rows(1)).toHaveLength(4);
  expect(button("Tính lại")).toBeEnabled();
});

test("a first run cut short names the button there is", async () => {
  await open(view({ running: true, result: null }));
  got = ok(view({ result: null }));
  await wait(2000);
  expect(screen.getByRole("status")).toHaveTextContent("Lần tính trước bị dừng giữa chừng. Bấm Tính.");
});

test("a refusal after a finished run is the only thing said", async () => {
  await finish();
  posted = { code: 409, body: { detail: "Đang có lệnh khác chạy." } };
  await click(button("Tính lại"));
  expect(screen.getByRole("alert")).toHaveTextContent("Đang có lệnh khác chạy.");
  expect(screen.queryByRole("status")).toBeNull();
});

test("a run started elsewhere takes back the last one's end", async () => {
  await finish();
  got = ok(view({ running: true, result: { ...results, computed_at: LATER } }));
  status = { ...status, run: { status: "done", command: "collect", started_at: null, finished_at: null, error: null, report: null, id: 2 } };
  await wait(10_000);
  expect(screen.getByRole("status")).toHaveTextContent("Đang tải giá và tính lại");
});

test("busy: the refusal stays, with the focus, until the other command ends", async () => {
  const run: RunStatus = { status: "running", command: "morning", started_at: null, finished_at: null, error: null, report: null, id: 1 };
  status = { ...status, run };
  await open();
  const busy = "Đang có lệnh khác chạy. Tính lại khi lệnh đó xong.";
  posted = { code: 409, body: { detail: busy } };
  got = ok(view({ blocked: busy }));
  await click(button("Tính lại"));
  expect(screen.getByRole("alert")).toHaveTextContent(busy);
  expect(screen.getByRole("alert")).toHaveFocus();
  expect(button("Tính lại")).toBeDisabled();
  status = { ...status, run: { ...run, status: "done" } };
  got = ok(view());
  await wait(10_000);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button("Tính lại")).toHaveFocus();
});

test("a refusal that goes away leaves the focus where the reader has moved it", async () => {
  const run: RunStatus = { status: "running", command: "morning", started_at: null, finished_at: null, error: null, report: null, id: 1 };
  status = { ...status, run };
  await open();
  posted = { code: 409, body: { detail: "Bận." } };
  got = ok(view({ blocked: "Bận." }));
  await click(button("Tính lại"));
  button("5 phiên sau").focus();
  status = { ...status, run: { ...run, status: "done" } };
  got = ok(view());
  await wait(10_000);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button("5 phiên sau")).toHaveFocus();
});

const DETAIL = "#/results?ranking=VN30_2026-01-06_200000";
const DETAIL_TITLE = "Bản xếp hạng 06/01";
const detailUntil = async (next: Answer) => {
  await open(view({ running: true }), DETAIL);
  expect(title()).toBe(DETAIL_TITLE);
  expect(screen.getByRole("status")).toHaveTextContent("Đang tải giá và tính lại");
  got = next;
  await wait(2000);
};

test("on a detail: a failed run is told, and retrying from there moves the focus to the running note", async () => {
  await detailUntil(ok(view({ error: { at: "2026-02-10T10:41:00+07:00", message: "Không tải được giá ETF VN30." } })));
  expect(title()).toBe(DETAIL_TITLE);
  expect(screen.getByRole("alert")).toHaveTextContent("Không tính được lúc 10:41. Không tải được giá ETF VN30. Đang giữ kết quả lúc 08:06.");
  button("Thử lại").focus();
  await click(button("Thử lại"));
  expect(calls).toContain("POST");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("status")).toHaveFocus();
});

test("on a detail: an unreadable server is told and can be asked again", async () => {
  await detailUntil("down");
  expect(screen.getByRole("alert")).toHaveTextContent("Không đọc được kết quả từ máy chủ. Đang giữ số đã đọc.");
  got = ok(view());
  button("Thử lại").focus();
  await click(button("Thử lại"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("heading", { level: 1, name: DETAIL_TITLE })).toHaveFocus();
});

test("on a detail: a run cut short says where to press", async () => {
  await detailUntil(ok(view()));
  expect(screen.getByRole("status")).toHaveTextContent("Lần tính trước bị dừng giữa chừng. Bấm Tính lại ở màn Kết quả.");
});

test("on a detail: a failure that cannot be retried now says why", async () => {
  await detailUntil(ok(view({ blocked: "Đang có lệnh khác chạy.", error: { at: "2026-02-10T10:41:00+07:00", message: "Lỗi." } })));
  expect(button("Thử lại")).toBeDisabled();
  expect(screen.getByRole("alert")).toHaveTextContent("Đang có lệnh khác chạy.");
});

test("a run that removes the open detail shows the main screen, with the focus on its title", async () => {
  await open(view({ running: true }), DETAIL);
  screen.getByRole("link", { name: /^AAA/ }).focus();
  const without = { ...results, computed_at: "2026-02-10T10:41:00+07:00", picks: { ...results.picks, rows: results.picks.rows.slice(0, 2) } };
  got = ok(view({ result: without }));
  await wait(2000);
  expect(screen.getByRole("heading", { level: 1, name: results.title })).toHaveFocus();
});

test("refused because another tab computes: the running note says it, with the focus", async () => {
  await open();
  posted = { code: 409, body: { detail: "Đang tính kết quả." } };
  got = ok(view({ running: true }));
  await click(button("Tính lại"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("status")).toHaveFocus();
});

test("a poll that is never answered counts as lost, and the next one is sent", async () => {
  await open(view({ running: true }));
  held = [];
  await wait(2000);
  expect(calls).toEqual(["GET", "GET"]);
  await wait(10_000);
  expect(screen.getByRole("alert")).toHaveTextContent("Không đọc được kết quả từ máy chủ.");
  held = null;
  got = ok(view());
  await wait(2000);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button("Tính lại")).toBeEnabled();
});

test("a press that is never answered frees the button", async () => {
  await open();
  held = [];
  await click(button("Tính lại"));
  held = null;
  await wait(10_000);
  expect(screen.getByRole("alert")).toHaveTextContent("Máy chủ không trả lời.");
  expect(button("Tính lại")).toBeEnabled();
});

test.each([[true], [false]])("retrying an unreadable server keeps the focus (figures on screen: %s)", async (seen) => {
  if (seen) await open(view({ running: true }));
  got = "down";
  if (seen) await wait(2000);
  else await open();
  const retry = button("Thử lại");
  retry.focus();
  await click(retry);
  expect(button("Thử lại")).toHaveFocus();     // still down
  got = ok(view());
  await click(button("Thử lại"));
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
});

test("figures a narrow screen moves or leaves out keep their headings for screen readers", () => {
  const css = readFileSync("src/styles.css", "utf8");
  const narrow = css.slice(css.indexOf("@container (max-width: 680px)"));
  const hidden = /([^{}]*\.result-row\.head \.under[^{}]*)\{([^}]*)\}/.exec(narrow)!;
  for (const part of [".waits .under", ".dots-head", ".head .verdict-cell"]) expect(hidden[1]).toContain(part);
  expect(hidden[2]).toMatch(/position: absolute[\s\S]*clip/);
  expect(narrow.slice(0, narrow.indexOf("\n}")).match(/[^{}]*\{ display: none; \}/g)).toHaveLength(1);   // the long names alone
});

test("a waiting stop is on one line, short on a narrow screen, whole for screen readers", async () => {
  await open();
  const waits = within(rows(3)[0]).getAllByText(/^chờ, 1/);
  expect(waits.map((w) => w.textContent)).toEqual(["chờ, 1/5 phiên", "chờ, 1/20 phiên"]);
  for (const w of waits) {
    expect(w).toHaveClass("waiting");
    expect(w.querySelector(".unit")).toHaveTextContent("phiên");
  }
  expect(readFileSync("src/styles.css", "utf8")).toMatch(/\.waiting \{ white-space: nowrap; \}/);
});

test("busy with another command: locked with the reason, and free again when that command ends", async () => {
  const run = (over: Partial<RunStatus>): RunStatus =>
    ({ status: "running", command: "morning", started_at: null, finished_at: null, error: null, report: null, id: 1, ...over });
  status = { ...status, run: run({}) };
  await open(view({ blocked: "Đang có lệnh khác chạy. Tính lại khi lệnh đó xong." }));
  expect(button("Tính lại")).toBeDisabled();
  expect(button("Tính lại")).toHaveAccessibleDescription("Đang có lệnh khác chạy. Tính lại khi lệnh đó xong.");
  status = { ...status, run: run({ status: "done" }) };
  got = ok(view());
  await wait(10_000);
  expect(button("Tính lại")).toBeEnabled();
});

test("missing prices and unreadable records are named", async () => {
  await open(view({ result: { ...results, missing: ["PPP", "QQQ"], skipped: ["VN30_2026-01-02.json"] } }));
  const note = screen.getByText("Thiếu giá của 2 mã: PPP, QQQ").closest(".result-note")!;
  expect(note).toHaveTextContent("Bỏ qua 1 bản ghi không đọc được: VN30_2026-01-02.json");
});

test("an unreadable server keeps the figures and is asked again while computing", async () => {
  await open(view({ running: true }));
  got = "down";
  await wait(2000);
  expect(screen.getByRole("alert")).toHaveTextContent("Không đọc được kết quả từ máy chủ. Đang giữ số đã đọc.");
  expect(rows(1)).toHaveLength(4);
  got = ok(view());
  await wait(2000);
  expect(calls).toEqual(["GET", "GET", "GET"]);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("an unreadable server at the first visit offers to retry", async () => {
  got = "down";
  await open();
  expect(title()).toBe("Kết quả");
  got = ok(view());
  await click(button("Thử lại"));
  expect(title()).toBe(results.title);
});

test("an answer to an earlier question does not undo the press that followed it", async () => {
  await open();
  held = [];
  // a read is on its way when the button is pressed
  status = { ...status, run: { status: "done", command: "collect", started_at: null, finished_at: null, error: null, report: null, id: 2 } };
  await wait(10_000);
  expect(held).toHaveLength(1);
  await click(button("Tính lại"));
  await act(async () => { held![1](); });
  await act(async () => { held![0](); });
  expect(button("Đang tính")).toBeDisabled();
});

test("a read that overtakes the press leaves the button locked, then free at the end", async () => {
  await open();
  await wait(5000);                            // the press must not come to its own time limit here
  held = [];
  await click(button("Tính lại"));
  status = { ...status, run: { status: "done", command: "collect", started_at: null, finished_at: null, error: null, report: null, id: 2 } };
  await wait(5000);
  expect(held).toHaveLength(2);
  await act(async () => { held![1](); });      // read before the server took the press
  expect(button("Đang tính")).toBeDisabled();
  await act(async () => { held![0](); });
  held = null;
  await wait(2000);
  expect(button("Tính lại")).toBeEnabled();
});

test("leaving the screen stops the questions, and a late answer starts none", async () => {
  held = [];
  got = ok(view({ running: true }));
  const page = await open();
  page.unmount();
  await act(async () => { held![0](); });
  await wait(10_000);
  expect(calls).toEqual(["GET"]);
});
