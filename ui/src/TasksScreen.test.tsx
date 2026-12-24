import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import TasksScreen from "./TasksScreen";
import { StatusProvider } from "./status";
import { status as server, tasks as TASKS } from "./fixtures";
import type { RunStatus, Status, Tasks } from "./api";

const IDLE: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };
const STATUS: Status = { ...server, day: "2026-11-06", phase: "after", run: IDLE, kill: false };
const SIGNED_OUT: Status = { ...STATUS, tcbs: { ...STATUS.tcbs, signed_in: false, expired: false } };

let status: Status, tasks: Tasks, hasKey: boolean, scroll: ReturnType<typeof vi.fn>;
let posts: { url: string; body?: string }[], urls: string[];
let answer: { code: number; body: unknown };

beforeEach(() => {
  status = STATUS;
  tasks = { ...TASKS, collect_allowed: true };
  hasKey = true;
  posts = [];
  urls = [];
  answer = { code: 200, body: { status: "started", ok: true } };
  scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll as unknown as typeof Element.prototype.scrollIntoView;
  vi.spyOn(window, "confirm");
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    urls.push(url);
    const post = init?.method === "POST";
    if (post) posts.push({ url, body: init.body as string | undefined });
    const code = post ? answer.code : 200;
    const body = post ? answer.body
      : url === "/api/status" ? status : url === "/api/tasks" ? tasks : { has_api_key: hasKey };
    return Promise.resolve({ ok: code < 400, status: code, json: () => Promise.resolve(body) } as Response);
  }));
});
afterEach(() => {
  expect(window.confirm).not.toHaveBeenCalled();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.location.hash = "";
});

const open = async (hash = "#/control") => {
  window.location.hash = hash;
  const view = render(<StatusProvider><TasksScreen /></StatusProvider>);
  await act(async () => {});
  return view;
};
const click = (el: HTMLElement) => act(async () => { fireEvent.click(el); });
const row = (name: string) => screen.getByRole("heading", { name }).closest<HTMLElement>(".cl")!;
const button = (name: string) => within(row(name)).getByRole("button", { name: /^(Chạy|Phân tích)$/ });
const code = () => screen.getByLabelText("Mã");
const type = (text: string) => fireEvent.change(code(), { target: { value: text } });
const marked = () => Array.from(document.querySelectorAll(".deep-target"));

test("opening the page reads and runs nothing", async () => {
  await open();
  expect(posts).toEqual([]);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Hệ thống sẵn sàng, không có lệnh đang chạy");
  expect(screen.getByRole("table")).toHaveTextContent("Đăng nhập TCBS");
  expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(9);
});

test("the table has the ranking right after the analysis", async () => {
  await open();
  const names = within(screen.getByRole("table")).getAllByRole("row").slice(1)
    .map((r) => r.querySelector("td")!.textContent);
  expect(names).toEqual(["Quét giá", "Báo cáo sáng", "Báo cáo chiều", "Thu thập dữ liệu", "Phân tích mã", "Xếp hạng",
    "Đăng nhập TCBS", "DocGraph"]);
});

test("the settings are reached from here, as the phone menu leaves them out", async () => {
  await open();
  expect(screen.getByRole("link", { name: "Cài đặt" })).toHaveAttribute("href", "#/settings");
});

test("an AI command is sent only after it is confirmed, and leads to the run screen", async () => {
  await open();
  await click(button("Báo cáo sáng"));
  const ask = screen.getByRole("group", { name: "Xác nhận chạy lệnh" });
  expect(ask).toHaveTextContent("Chạy bây giờ? Báo cáo gọi model AI nên tốn tiền. Đã chạy thì không hủy được.");
  expect(within(ask).getByRole("button", { name: "Để sau" })).toHaveFocus();
  expect(posts).toEqual([]);
  await click(within(ask).getByRole("button", { name: "Xác nhận chạy" }));
  expect(posts.map((p) => p.url)).toEqual(["/api/run/morning"]);
  expect(window.location.hash).toBe("#/run");
  expect(urls.filter((u) => u === "/api/status")).toHaveLength(2);
});

test("asking with Enter clears an earlier refusal", async () => {
  answer = { code: 400, body: { detail: "Mã không hợp lệ" } };
  await open();
  type("HPG");
  await click(button("Phân tích một mã"));
  await click(screen.getByRole("button", { name: "Xác nhận chạy" }));
  expect(screen.getByRole("alert")).toBeInTheDocument();
  await act(async () => { fireEvent.keyDown(code(), { key: "Enter" }); });
  expect(screen.queryByRole("alert")).toBeNull();
});

test("an analysis sends the upper-cased code and says what twelve agents cost", async () => {
  await open();
  expect(button("Phân tích một mã")).toBeDisabled();
  type("hpg");
  await click(button("Phân tích một mã"));
  expect(screen.getByRole("group", { name: "Xác nhận chạy lệnh" })).toHaveTextContent("12 agent gọi model AI nên tốn tiền.");
  await click(screen.getByRole("button", { name: "Xác nhận chạy" }));
  expect(posts).toEqual([{ url: "/api/run/research", body: '{"ticker":"HPG"}' }]);
});

test("changing the code drops the question", async () => {
  await open();
  type("HPG");
  await click(button("Phân tích một mã"));
  type("VNM");
  expect(screen.queryByRole("group", { name: "Xác nhận chạy lệnh" })).toBeNull();
});

test("'later' sends nothing and gives the focus back", async () => {
  await open();
  await click(button("Báo cáo chiều"));
  await click(screen.getByRole("button", { name: "Để sau" }));
  expect(posts).toEqual([]);
  expect(screen.queryByRole("group", { name: "Xác nhận chạy lệnh" })).toBeNull();
  expect(button("Báo cáo chiều")).toHaveFocus();
});

test("collecting is sent at once, and a double click sends it once", async () => {
  await open();
  const go = button("Thu thập dữ liệu");
  await act(async () => { fireEvent.click(go); fireEvent.click(go); });
  expect(posts.map((p) => p.url)).toEqual(["/api/run/collect"]);
});

test("a confirmation clicked twice sends once", async () => {
  await open();
  await click(button("Báo cáo sáng"));
  const ok = screen.getByRole("button", { name: "Xác nhận chạy" });
  await act(async () => { fireEvent.click(ok); fireEvent.click(ok); });
  expect(posts).toHaveLength(1);
});

test.each([
  [409, "Đang có lệnh khác chạy. Mỗi lúc chỉ chạy một lệnh."],
  [409, "Chạy được sau 15:00"],
  [400, "Mã không hợp lệ"],
])("a %i shows the server's words under its row", async (status_, detail) => {
  answer = { code: status_, body: { detail } };
  await open();
  await click(button("Thu thập dữ liệu"));
  expect(within(row("Thu thập dữ liệu")).getByRole("alert")).toHaveTextContent(detail);
  expect(window.location.hash).toBe("#/control");
});

test("another failure says it did not start", async () => {
  answer = { code: 500, body: {} };
  await open();
  await click(button("Thu thập dữ liệu"));
  expect(within(row("Thu thập dữ liệu")).getByRole("alert")).toHaveTextContent("Không chạy được: run/collect: 500");
});

test("a run started in another tab locks the buttons within 10 s and drops an open question", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  await open();
  await click(button("Báo cáo sáng"));
  status = { ...STATUS, run: { ...IDLE, status: "running", command: "collect", id: 1 } };
  const reads = urls.filter((u) => u === "/api/tasks").length;
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  for (const name of ["Báo cáo sáng", "Báo cáo chiều", "Thu thập dữ liệu", "Phân tích một mã", "Xếp hạng lại"]) expect(button(name)).toBeDisabled();
  expect(screen.queryByRole("group", { name: "Xác nhận chạy lệnh" })).toBeNull();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Đang chạy thu thập dữ liệu");
  // the ten seconds' read, and one more for the new run
  expect(urls.filter((u) => u === "/api/tasks")).toHaveLength(reads + 2);
});

test("a server older than the page, without /api/tasks, leaves the screen usable", async () => {
  tasks = {} as Tasks;
  status = { ...STATUS, run: undefined, kill: undefined, llm: undefined };
  await open();
  expect(screen.getByRole("heading", { name: "Chạy lệnh" })).toBeInTheDocument();
  expect(button("Báo cáo sáng")).toBeEnabled();
});

test("the running and blocked states carry an icon beside the words", async () => {
  tasks = { ...tasks, tasks: [{ id: "scan", state: "running", at: null, error: null },
    { id: "morning", state: "blocked", at: null, error: null }, { id: "evening", state: "ready", at: null, error: null }] };
  await open();
  const rows = within(screen.getByRole("table")).getAllByRole("row");
  const icon = (i: number) => rows[i].querySelector('svg[aria-hidden="true"] path')?.getAttribute("d");
  expect(icon(1)).toBe("M3 1.5 10 6 3 10.5Z");
  expect(icon(2)).toBe("M8 2 15 14H1Z");
  expect(icon(3)).toBeUndefined();
});

test.each<[Tasks["tasks"][number]["state"], string, string, string | undefined]>([
  ["ready", "Sẵn sàng", "Cần TCBS còn đăng nhập", undefined],
  ["running", "Đang chạy", "Từ 09:12", "M3 1.5 10 6 3 10.5Z"],
  ["blocked", "Bị chặn", "Cần đăng nhập TCBS", "M8 2 15 14H1Z"],
  ["off", "Tắt", "—", undefined],
])("the ranking's row when it is %s", async (state, word, note, icon) => {
  tasks = { ...tasks, tasks: [{ id: "rank", state, at: "2026-11-06T09:12:00+07:00", error: null }] };
  await open();
  const cells = within(screen.getByRole("table")).getAllByRole("row")[1].querySelectorAll("td");
  expect(Array.from(cells, (c) => c.textContent)).toEqual(["Xếp hạng", word, note]);
  expect(cells[1]).toHaveClass(`task-${state}`);
  expect(cells[1].querySelector('svg[aria-hidden="true"] path')?.getAttribute("d")).toBe(icon);
});

test("the day's activity tells the start and the end of a ranking, each with its time", async () => {
  tasks = { ...tasks, activity: [
    { at: "09:41", kind: "run_done", command: "rank" },
    { at: "09:33", kind: "run_error", command: "rank" },
    { at: "09:12", kind: "run_start", command: "rank" },
  ] };
  await open();
  expect(Array.from(document.querySelectorAll(".nk"), (r) => Array.from(r.children, (c) => c.textContent))).toEqual([
    ["09:41", "Xếp hạng lại xong"], ["09:33", "Xếp hạng lại dừng vì lỗi"], ["09:12", "Bắt đầu xếp hạng lại"],
  ]);
});

test("the title names a ranking in progress, and the line under it what a missing sign-in blocks", async () => {
  status = { ...STATUS, run: { ...IDLE, status: "running", command: "rank", id: 1 } };
  const view = await open();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Đang chạy xếp hạng lại");
  view.unmount();
  status = SIGNED_OUT;
  await open();
  expect(screen.getByText("Quét giá, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.")).toBeInTheDocument();
});

test("a question dropped by a lock does not come back with the focus", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  await open();
  await click(button("Báo cáo sáng"));
  status = SIGNED_OUT;
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  status = STATUS;
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  expect(button("Báo cáo sáng")).toBeEnabled();
  expect(screen.queryByRole("group", { name: "Xác nhận chạy lệnh" })).toBeNull();
});

test("a refusal is cleared when the run it was about ends", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  answer = { code: 409, body: { detail: "Đang có lệnh khác chạy." } };
  await open();
  status = { ...STATUS, run: { ...IDLE, status: "running", command: "morning", id: 1 } };
  await click(button("Thu thập dữ liệu"));
  expect(screen.getByRole("alert")).toHaveTextContent("Đang có lệnh khác chạy.");
  status = { ...STATUS, run: { ...IDLE, status: "done", command: "morning", id: 1 } };
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  expect(screen.queryByRole("alert")).toBeNull();
});

test("Enter in the code box asks, never sends; spaces around the code are dropped", async () => {
  await open();
  const enter = () => act(async () => { fireEvent.keyDown(code(), { key: "Enter" }); });
  await enter();
  expect(screen.queryByRole("group", { name: "Xác nhận chạy lệnh" })).toBeNull();
  type(" hpg ");
  // the default is prevented, or the browser would press the newly focused "Để sau"
  expect(fireEvent.keyDown(code(), { key: "Enter" })).toBe(false);
  await enter();
  expect(screen.getByRole("group", { name: "Xác nhận chạy lệnh" })).toBeInTheDocument();
  expect(posts).toEqual([]);
  await click(screen.getByRole("button", { name: "Xác nhận chạy" }));
  expect(posts).toEqual([{ url: "/api/run/research", body: '{"ticker":"HPG"}' }]);
});

test("a lost connection keeps the screen, says so and locks the commands", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  await open();
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
  await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Mất kết nối tới TradingAgents");
  expect(screen.getAllByText("Mất kết nối, chưa chạy được lệnh")).toHaveLength(5);
  expect(button("Thu thập dữ liệu")).toBeDisabled();
});

test("with nothing ever read, the screen says it cannot read", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
  await open();
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  expect(screen.getByText("Không đọc được dữ liệu.")).toBeInTheDocument();
});

describe("TCBS sign-in", () => {
  test.each<[string, Status["price"], string]>([
    ["live prices", { kind: "live", at: "10:42" }, "Đã hết hạn lúc 10:43. Mọi màn đang giữ số của lần quét 10:42."],
    ["closes", { kind: "close", at: "2026-11-05" }, "Đã hết hạn lúc 10:43."],
  ])("expired with %s", async (_, price, text) => {
    status = { ...STATUS, price, scan: { running: true, last_ok: "14:45" },
      tcbs: { signed_in: false, expired: true, seconds_left: 0, expires_at: "2026-11-06T10:43" } };
    await open();
    expect(screen.getByRole("heading", { name: "Đăng nhập TCBS" }).nextSibling).toHaveTextContent(new RegExp(`^${text}$`));
  });

  const otp = () => screen.getByLabelText("Smart OTP 6 số trong app TCBS") as HTMLInputElement;
  const enter = (value: string) => fireEvent.change(otp(), { target: { value } });
  const submit = () => screen.getByRole("button", { name: "Đăng nhập" });

  test("signed in: the form opens on request", async () => {
    await open();
    expect(screen.queryByLabelText("Smart OTP 6 số trong app TCBS")).toBeNull();
    await click(screen.getByRole("button", { name: "Đăng nhập lại" }));
    expect(otp()).toHaveFocus();
  });

  test("six digits only; a refusal clears the box, keeps the form and says why", async () => {
    status = SIGNED_OUT;
    answer = { code: 401, body: { detail: "OTP sai" } };
    await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Chưa đăng nhập TCBS");
    enter("12a4 5");
    expect(otp().value).toBe("1245");
    expect(submit()).toBeDisabled();
    enter("123456");
    await click(submit());
    expect(posts).toEqual([{ url: "/api/login/tcbs", body: '{"otp":"123456"}' }]);
    expect(otp().value).toBe("");
    expect(screen.getByRole("alert")).toHaveTextContent("OTP sai");
  });

  test("Enter signs in once, clears the box and reads the status again", async () => {
    status = SIGNED_OUT;
    await open();
    enter("123456");
    status = STATUS;
    await act(async () => { fireEvent.keyDown(otp(), { key: "Enter" }); fireEvent.keyDown(otp(), { key: "Enter" }); });
    expect(posts).toHaveLength(1);
    expect(urls.filter((u) => u === "/api/status")).toHaveLength(2);
    expect(screen.queryByLabelText("Smart OTP 6 số trong app TCBS")).toBeNull();
  });

  test("without an API key there is no box, only the command for the terminal", async () => {
    status = SIGNED_OUT;
    hasKey = false;
    await open();
    expect(screen.queryByLabelText("Smart OTP 6 số trong app TCBS")).toBeNull();
    expect(screen.getByText("tradingagents login tcbs")).toBeInTheDocument();
    expect(screen.getByText(/chưa lưu API key/)).toBeInTheDocument();
  });

  test("the countdown under an hour is not announced as an alert", async () => {
    status = { ...STATUS, tcbs: { ...STATUS.tcbs, seconds_left: 2400 } };
    await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("TCBS sắp hết hạn, còn 40 phút");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("deep links", () => {
  test.each([["run", "Chạy lệnh"], ["login", "Đăng nhập TCBS"]])("section=%s scrolls to %s", async (section, name) => {
    await open(`#/control?section=${section}`);
    const el = document.querySelector<HTMLElement>(`[data-section="${section}"]`)!;
    expect(within(el).getByRole("heading", { name })).toBeInTheDocument();
    expect(marked()).toEqual([el]);
    expect(el).toHaveFocus();
    expect(scroll).toHaveBeenCalledTimes(1);
  });

  test("the link to the commands asks and starts nothing", async () => {
    await open("#/control?section=run");
    expect(screen.queryByRole("button", { name: "Xác nhận chạy" })).toBeNull();
    expect(vi.mocked(fetch).mock.calls.filter((c) => c[1]?.method === "POST")).toEqual([]);
  });

  test("the link to the sign-in opens the box when signed in", async () => {
    await open("#/control?section=login");
    expect(screen.getByLabelText("Smart OTP 6 số trong app TCBS")).toBeInTheDocument();
  });

  test.each(["foo", "", "RUN"])("an invalid section %j marks nothing", async (v) => {
    await open(`#/control?section=${v}`);
    expect(marked()).toHaveLength(0);
    expect(scroll).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(document.body);
  });

  test("nothing is marked while loading; unmounting drops the mark", async () => {
    const { unmount } = await open("#/control?section=run");
    const el = marked()[0];
    unmount();
    expect(el.classList.contains("deep-target")).toBe(false);
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    await open("#/control?section=run");
    expect(screen.getByText("Đang tải…")).toBeInTheDocument();
    expect(marked()).toHaveLength(0);
  });
});

describe("the side column and the day", () => {
  const system = () => screen.getByRole("heading", { name: "Hệ thống" }).closest("section")!;
  const value = (label: string) => within(system()).getByText(label).nextSibling!.textContent;

  test("the system list, with one number of rounds or both", async () => {
    status = { ...STATUS, kill: true, scan: { running: true, last_ok: "14:58" },
      collect: { day: "2026-11-05", at: "2026-11-05T15:10:00" }, llm: { provider: "anthropic", deep: "big", quick: "small" } };
    tasks = { ...tasks, rounds: { debate: 2, risk: 1 },
      tasks: [{ id: "scan", state: "ready", at: "2026-11-05T14:58:00+07:00", error: null }] };
    await open();
    expect(value("Khóa lệnh KILL")).toBe("Đang bật");
    expect(value("Quét giá gần nhất")).toBe("05/11 14:58");
    expect(value("Thu thập gần nhất")).toBe("05/11 15:10");
    expect(value("Nhà cung cấp AI")).toBe("anthropic");
    expect(value("Model chính")).toBe("big");
    expect(value("Model nhanh")).toBe("small");
    expect(within(system()).queryByText("Model")).toBeNull();
    expect(value("Lượt tranh luận")).toBe("Tranh luận 2, rủi ro 1");
  });

  test("one model for both is one row", async () => {
    status = { ...STATUS, llm: { provider: "anthropic", deep: "big", quick: "big" } };
    await open();
    expect(value("Model")).toBe("big");
    expect(within(system()).queryByText("Model nhanh")).toBeNull();
  });

  test("unknown values are dashes", async () => {
    status = { ...STATUS, kill: undefined, llm: undefined, collect: null, scan: { running: false } };
    tasks = {} as Tasks;
    await open();
    for (const label of ["Khóa lệnh KILL", "Quét giá gần nhất", "Thu thập gần nhất", "Nhà cung cấp AI", "Model", "Lượt tranh luận"])
      expect(value(label)).toBe("—");
  });

  test("no analysis today, and no activity", async () => {
    await open();
    expect(screen.getByText("Chưa phân tích mã nào.")).toBeInTheDocument();
    expect(screen.getByText("Chưa có hoạt động nào.")).toBeInTheDocument();
  });

  test("an analysis run on an earlier day is not offered under today's", async () => {
    status = { ...STATUS, run: { ...IDLE, status: "done", command: "research", began: "2026-11-05T22:10:00" } };
    await open();
    expect(screen.queryByRole("button", { name: "Xem lại quá trình" })).toBeNull();
  });

  test("today's analyses, an unread one among them, and the activity", async () => {
    status = { ...STATUS, run: { ...IDLE, status: "done", command: "research", began: "2026-11-06T10:31:00" } };
    tasks = { ...tasks, activity: [{ at: "10:40", kind: "run_done", command: "research", symbol: "HPG", rating: "Hold" }],
      analyses: { rows: [{ symbol: "HPG", at: "10:40", rating: "Hold", report: "a.md" },
        { symbol: "VNM", at: "10:50", rating: null, report: "b.md" }], buy: 0, hold: 1, sell: 0, unknown: 1 } };
    await open();
    const ai = screen.getByRole("heading", { name: "Phân tích AI hôm nay" }).closest("section")!;
    expect(within(ai).getByText("HPG").nextSibling).toHaveTextContent("Hold");
    expect(within(ai).getByText("VNM").nextSibling).toHaveTextContent("Chưa rõ");
    expect(ai).toHaveTextContent("Nghiêng mua 0, trung lập 1, nghiêng bán 0, chưa rõ 1");
    expect(screen.getByText("Phân tích HPG xong, kết luận Hold")).toBeInTheDocument();
    await click(within(ai).getByRole("button", { name: "Xem lại quá trình" }));
    expect(window.location.hash).toBe("#/run");
  });
});

describe("the re-ranking command", () => {
  const NAME = "Xếp hạng lại";
  const COST = "Gọi model AI, tốn tiền, là lệnh tốn nhất, thường 20–40 phút.";
  const NOTE = `${COST} Cần TCBS còn đăng nhập.`;
  const ASK = "Chạy bây giờ? Xếp hạng lại gọi model AI nên tốn tiền. Đã chạy thì không hủy được. "
    + "Kế hoạch hiện tại sẽ được thay khi chạy xong.";
  const note = () => row(NAME).querySelector<HTMLElement>(".cl-top h3 ~ p:last-of-type")!;
  const question = () => screen.queryByRole("group", { name: "Xác nhận chạy lệnh" });
  const ok = () => screen.getByRole("button", { name: "Xác nhận chạy" });
  const later = () => screen.getByRole("button", { name: "Để sau" });
  const poll = () => act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  const fakeClock = () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  };

  test("is the last of five commands, with its description and button", async () => {
    await open();
    const rows = Array.from(document.querySelectorAll('[data-section="run"] .cl'));
    expect(rows.map((r) => r.querySelector("h3")!.textContent)).toEqual(
      ["Phân tích một mã", "Báo cáo sáng", "Báo cáo chiều", "Thu thập dữ liệu", NAME]);
    expect(within(row(NAME)).getByText("Lập lại kế hoạch của rổ.")).toBeInTheDocument();
    expect(button(NAME)).toHaveTextContent("Chạy");
    expect(button(NAME)).toHaveClass("btn");
  });

  test("says what it costs, stressing only the price", async () => {
    await open();
    expect(note()).toHaveTextContent(NOTE, { normalizeWhitespace: false });
    expect(note()).toHaveClass("muted");
    expect(note().querySelector(".cl-cost")!.textContent).toBe(COST);
    expect(document.querySelectorAll(".cl-cost")).toHaveLength(1);
  });

  test("is not locked while the session is open", async () => {
    tasks = { ...tasks, collect_allowed: false };
    await open();
    expect(button("Thu thập dữ liệu")).toBeDisabled();
    expect(button(NAME)).toBeEnabled();
  });

  test("a locked row has only its lock line, in the warning colour for the sign-in", async () => {
    status = SIGNED_OUT;
    await open();
    expect(button(NAME)).toBeDisabled();
    expect(note().textContent).toBe("Bị chặn, cần đăng nhập TCBS");
    expect(note()).toHaveClass("warn-text");
    expect(document.querySelector(".cl-cost")).toBeNull();
  });

  test("asks in the page with its own words, and sends nothing yet", async () => {
    await open();
    await click(button(NAME));
    const ask = within(row(NAME)).getByRole("group", { name: "Xác nhận chạy lệnh" });
    expect(ask.querySelector("p")!.textContent).toBe(ASK);
    expect(ask.querySelector("p b")!.textContent).toBe("Chạy bây giờ?");
    expect(ask).toHaveAccessibleDescription(ASK);
    expect(ok()).toHaveClass("primary");
    expect(later()).toHaveFocus();
    expect(posts).toEqual([]);
  });

  test("confirming twice sends one request and opens the run screen", async () => {
    await open();
    await click(button(NAME));
    const go = ok();
    await act(async () => { fireEvent.click(go); fireEvent.click(go); });
    expect(posts).toEqual([{ url: "/api/run/rank", body: undefined }]);
    expect(window.location.hash).toBe("#/run");
  });

  test("'later' sends nothing and gives the focus back to its button", async () => {
    await open();
    await click(button(NAME));
    await click(later());
    expect(posts).toEqual([]);
    expect(question()).toBeNull();
    expect(button(NAME)).toHaveFocus();
  });

  test.each<[number, unknown, string]>([
    [400, { detail: "Chưa có rổ để xếp hạng." }, "Chưa có rổ để xếp hạng."],
    [409, { detail: "Đang có lệnh khác chạy." }, "Đang có lệnh khác chạy."],
    [500, {}, "Không chạy được: run/rank: 500"],
  ])("a %i is said under its row, and the page stays", async (status_, body, text) => {
    answer = { code: status_, body };
    await open();
    await click(button(NAME));
    await click(ok());
    const alert = within(row(NAME)).getByRole("alert");
    expect(alert.textContent).toBe(text);
    expect(alert).toHaveClass("warn-text");
    expect(window.location.hash).toBe("#/control");
  });

  test("a question dropped by a lock does not come back", async () => {
    fakeClock();
    await open();
    await click(button(NAME));
    status = SIGNED_OUT;
    await poll();
    expect(question()).toBeNull();
    status = STATUS;
    await poll();
    expect(button(NAME)).toBeEnabled();
    expect(question()).toBeNull();
    expect(posts).toEqual([]);
  });

  test.each(["another command runs", "the connection is lost"])(
    "the question is dropped when %s, and stays dropped", async (why) => {
      fakeClock();
      await open();
      await click(button(NAME));
      const online = globalThis.fetch;
      if (why === "another command runs") {
        status = { ...STATUS, run: { ...IDLE, status: "running", command: "collect", id: 1 } };
      } else {
        vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
      }
      for (let i = 0; i < 3; i++) await poll();
      expect(button(NAME)).toBeDisabled();
      expect(question()).toBeNull();
      vi.stubGlobal("fetch", online);
      status = STATUS;
      for (let i = 0; i < 3; i++) await poll();
      expect(button(NAME)).toBeEnabled();
      expect(question()).toBeNull();
      expect(posts).toEqual([]);
    });

  test("its row and question are laid out as its neighbours' are", async () => {
    await open();
    const shape = (el: Element): string => `${el.tagName}.${el.getAttribute("class") ?? ""}`
      + `(${Array.from(el.children).filter((c) => !c.matches(".cl-cost")).map(shape).join(",")})`;
    expect(shape(row(NAME))).toBe(shape(row("Báo cáo chiều")));
    await click(button("Báo cáo chiều"));
    const theirs = shape(row("Báo cáo chiều"));
    await click(later());
    await click(button(NAME));
    expect(shape(row(NAME))).toBe(theirs);
  });

  test("the keyboard reaches it last, opens the question, and dismisses or confirms it", async () => {
    const user = userEvent.setup();
    await open();
    button("Thu thập dữ liệu").focus();
    await user.tab();
    expect(button(NAME)).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(later()).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(question()).toBeNull();
    expect(button(NAME)).toHaveFocus();
    await user.keyboard("{Enter}");
    await user.tab({ shift: true });
    expect(ok()).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(posts.map((p) => p.url)).toEqual(["/api/run/rank"]);
  });

  test("every button of the list is described by its row's name and note", async () => {
    await open();
    expect(button(NAME)).toHaveAccessibleName("Chạy");
    expect(button(NAME)).toHaveAccessibleDescription(`${NAME} ${NOTE}`);
    expect(button("Báo cáo sáng")).toHaveAccessibleDescription(
      "Báo cáo sáng Gọi model AI, tốn tiền. Cần TCBS còn đăng nhập.");
    expect(button("Phân tích một mã")).toHaveAccessibleDescription("Phân tích một mã Nhập đủ 3 ký tự");
    for (const name of ["Báo cáo chiều", "Thu thập dữ liệu"]) expect(button(name)).toHaveAccessibleDescription(new RegExp(`^${name} `));
  });
});
