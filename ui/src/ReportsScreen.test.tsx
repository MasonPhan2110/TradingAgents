import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Report, RunStatus, Status } from "./api";
import { status as STATUS } from "./fixtures";
import ReportsScreen from "./ReportsScreen";
import { StatusProvider } from "./status";

const MORNING = "DAILY-VN30-morning_2026-12-22_08-12-00";
const EVENING = "DAILY-VN30-evening_2026-12-21_15-34-00.md";
const HPG = "HPG.VN_2026-12-21_14-05-00.md";
const RANKING = "VN30_2026-12-07_20-15-00";
const report = (name: string, over: Partial<Report>): Report =>
  ({ name, type: "research", date: "2026-12-21", time: "14:05", ticker: null, basket: null, is_dir: false, ...over });
const LIST = [
  report(MORNING, { type: "morning", date: "2026-12-22", time: "08:12", basket: "VN30", is_dir: true }),
  report(EVENING, { type: "evening", time: "15:34", basket: "VN30" }),
  report(HPG, { ticker: "HPG.VN" }),
  report(RANKING, { type: "ranking", date: "2026-12-07", time: null, basket: "VN30", is_dir: true }),
];
const FILES = [
  { path: "1_decision/stance.md", title: "Market Strategist", group: "Chief Investment Officer Decision" },
  { path: "1_decision/cio.md", title: "CIO", group: "Chief Investment Officer Decision" },
  { path: "3_cards/HPG.md", title: "HPG", group: "Listing Cards" },
];
const run = (over: Partial<RunStatus>): RunStatus =>
  ({ status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null, ...over });

let list: Report[];
let status: Status;
let broken: Set<string>;
let held: Map<string, () => void>;
let queue: (() => void)[];   // every held answer, in the order asked
let hold: Set<string>;
let urls: string[];
const scroll = vi.fn();

function body(url: string): unknown {
  if (url === "/api/status") return status;
  if (url === "/api/reports") return list;
  const [name, ...rest] = url.replace("/api/reports/", "").split("/").map(decodeURIComponent);
  const path = rest.join("/");
  if (path === "files") return name === RANKING ? FILES : [{ path: "1/a.md", title: "Chiến lược", group: "I" }];
  if (path === "full") return { content: "# Daily morning report: VN30\n\n## I. Mã đang giữ\n\n### Chiến lược\n\nBody of the morning\n\n## II. Lệnh\n\ntext" };
  if (path === "1_decision/stance.md") return { content: "Body of stance, see [CIO](1_decision/cio.md), [nowhere](gone.md) and [part](#x)" };
  return { content: `Body of ${path || name}` };
}

beforeEach(() => {
  list = LIST;
  status = { ...STATUS, run: run({}) };
  broken = new Set();
  hold = new Set();
  held = new Map();
  queue = [];
  urls = [];
  scroll.mockClear();
  Element.prototype.scrollIntoView = scroll;
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    urls.push(url);
    const ok = !broken.has(url);
    const answer = { ok, status: ok ? 200 : 500, json: async () => body(url) } as Response;
    return !hold.has(url) ? Promise.resolve(answer) : new Promise<Response>((done) => {
      const release = () => done(answer);
      held.set(url, release);
      queue.push(release);
    });
  }));
});
afterEach(() => {
  cleanup();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const open = async (hash: string) => {
  window.location.hash = hash;
  render(<StatusProvider><ReportsScreen /></StatusProvider>);
  await act(async () => {});
};
const go = (hash: string) => act(async () => {
  window.location.hash = hash;
  window.dispatchEvent(new HashChangeEvent("hashchange"));
});
/** Does ``action`` and waits until the page has been told of the address ``hash``. */
const moveTo = async (hash: string, action: () => void) => {
  await act(async () => {
    const arrived = window.location.hash === hash ? null : new Promise<void>((done) => {
      const on = () => { if (window.location.hash === hash) { window.removeEventListener("hashchange", on); done(); } };
      window.addEventListener("hashchange", on);
    });
    action();
    await arrived;
  });
  await settle();
};
/** A link leads to its own href; a button stays unless told otherwise. */
const click = (role: string, name: string | RegExp, hash?: string) => {
  const el = screen.getByRole(role, { name });
  return moveTo(hash ?? (role === "link" ? el.getAttribute("href")! : window.location.hash), () => { fireEvent.click(el); });
};
const title = () => screen.getByRole("heading", { level: 1 }).textContent;
const rows = () => screen.queryAllByRole("listitem").map((li) => li.textContent!.replace("›", ""));
const reads = () => urls.filter((u) => u.startsWith("/api/reports/"));
const lists = () => urls.filter((u) => u === "/api/reports").length;
const link = (name: string, file = "") => `#/reports?report=${encodeURIComponent(name)}${file && `&file=${encodeURIComponent(file)}`}`;

test("the list is grouped by day, newest first, with the count of each kind", async () => {
  await open("#/reports");
  expect(title()).toBe("Báo cáo");
  expect(screen.getByText("4 báo cáo")).toBeInTheDocument();
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["22/12/2026", "21/12/2026", "07/12/2026"]);
  expect(rows()).toEqual(["Báo cáo sáng 22/1208:12", "Báo cáo chiều 21/1215:34", "Phân tích HPG14:05", "Xếp hạng VN30"]);
  expect(within(screen.getByRole("group", { name: "Lọc theo loại" })).getAllByRole("button").map((b) => b.textContent))
    .toEqual(["Tất cả 4", "Báo cáo sáng 1", "Báo cáo chiều 1", "Phân tích mã 1", "Xếp hạng 1"]);
  expect(reads()).toEqual([]);
  expect(document.body).toHaveFocus();
});

test("search by day or code, together with the filter", async () => {
  await open("#/reports");
  const box = screen.getByRole("textbox", { name: "Tìm theo mã hoặc ngày" });
  fireEvent.change(box, { target: { value: "21/12" } });
  expect(rows()).toHaveLength(2);
  await click("button", "Phân tích mã 1", "#/reports?filter=research");
  expect(window.location.hash).toBe("#/reports?filter=research");
  expect(rows()).toEqual(["Phân tích HPG14:05"]);
  fireEvent.change(box, { target: { value: "fpt" } });
  expect(screen.getByText("Không có báo cáo nào khớp bộ lọc.")).toBeInTheDocument();
});

test("the filter comes from the address; an unknown one is all", async () => {
  await open("#/reports?filter=ranking");
  expect(screen.getByRole("button", { name: "Xếp hạng 1" })).toHaveAttribute("aria-pressed", "true");
  expect(rows()).toEqual(["Xếp hạng VN30"]);
  await go("#/reports?filter=zzz");
  expect(screen.getByRole("button", { name: "Tất cả 4" })).toHaveAttribute("aria-pressed", "true");
  expect(rows()).toHaveLength(4);
});

test("loading, a list that cannot be read, and no report yet", async () => {
  hold.add("/api/reports");
  broken.add("/api/reports");
  await open("#/reports");
  expect(screen.getByText("Đang tải…")).toBeInTheDocument();
  await act(async () => held.get("/api/reports")!());
  expect(screen.getByRole("alert")).toHaveTextContent("Không đọc được danh sách báo cáo.");
  hold.clear();
  broken.clear();
  list = [];
  await click("button", "Thử lại");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Chưa có báo cáo nào")).toBeInTheDocument();
  expect(screen.getByText("Báo cáo xuất hiện ở đây sau khi chạy báo cáo sáng, báo cáo chiều hoặc phân tích mã.")).toBeInTheDocument();
});

test("opening a report changes the address and focuses its title; its back link returns to the filtered list", async () => {
  await open("#/reports?filter=research");
  await click("link", "Phân tích HPG");
  expect(window.location.hash).toBe(`#/reports?filter=research&report=${HPG}`);
  expect(title()).toBe("Phân tích HPG");
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  expect(screen.getByText("14:05, 21/12/2026")).toBeInTheDocument();
  expect(screen.getByText(`Body of ${HPG}`)).toBeInTheDocument();
  await click("link", /Danh sách báo cáo/);
  expect(window.location.hash).toBe("#/reports?filter=research");
  expect(title()).toBe("Báo cáo");
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
});

test("the browser's Back goes from a file to the file before, then to the list", async () => {
  await open("#/reports");
  await click("link", "Xếp hạng VN30");
  await click("link", "Tiếp: Quyết định của CIO");
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
  await moveTo(link(RANKING), () => window.history.back());
  expect(screen.getByText(/Body of stance/)).toBeInTheDocument();
  await moveTo("#/reports", () => window.history.back());
  expect(rows()).toHaveLength(4);
});

test("opening after a run has finished reads the list once and the report once", async () => {
  status = { ...STATUS, run: run({ status: "done", command: "research", report: HPG }) };
  await open(link(HPG));
  await settle();
  expect(screen.getByText(`Body of ${HPG}`)).toBeInTheDocument();
  expect(lists()).toBe(1);
  expect(reads()).toEqual([`/api/reports/${HPG}`]);
});

test("a daily folder is read without its list of files, unless the address names a file", async () => {
  const files = `/api/reports/${MORNING}/files`;
  broken.add(files);
  await open(link(MORNING));
  expect(screen.getByText("Body of the morning")).toBeInTheDocument();
  expect(reads()).toEqual([`/api/reports/${MORNING}/full`]);
  broken.clear();
  await go(link(MORNING, "1/a.md"));
  expect(screen.getByText("Body of 1/a.md")).toBeInTheDocument();
  await go(link(MORNING));
  expect(screen.getByText("Body of the morning")).toBeInTheDocument();
});

test("a deep link opens the report without moving the focus", async () => {
  await open(link(HPG));
  expect(screen.getByText(`Body of ${HPG}`)).toBeInTheDocument();
  expect(document.body).toHaveFocus();
  expect(scroll).not.toHaveBeenCalled();
  expect(lists()).toBe(1);
  expect(reads()).toEqual([`/api/reports/${HPG}`]);
  expect(screen.queryByRole("navigation")).toBeNull();
});

test("a daily folder is one text with contents; a click there scrolls and leaves the address alone", async () => {
  await open(link(MORNING));
  const nav = screen.getByRole("navigation", { name: "Mục lục" });
  const toggle = within(nav).getByRole("button", { name: /^Mục lục: / });
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  const before = window.location.hash;
  fireEvent.click(within(nav).getByRole("button", { name: "Lệnh" }));
  const target = screen.getByRole("heading", { level: 2, name: "Lệnh" });
  expect(scroll.mock.contexts).toEqual([target]);
  expect(target).toHaveFocus();
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(window.location.hash).toBe(before);
  expect(reads()).toContain(`/api/reports/${MORNING}/full`);
  expect(screen.queryByText(/Daily morning report/)).toBeNull();
});

test("a ranking: its files in groups, the first one open, Trước and Tiếp", async () => {
  await open(link(RANKING));
  const nav = screen.getByRole("navigation", { name: "Các file" });
  expect(within(nav).getAllByRole("link").map((a) => a.textContent)).toEqual(["Quan điểm thị trường", "Quyết định của CIO", "HPG"]);
  expect(within(nav).getAllByText(/^(Quyết định|Thẻ từng mã)$/).map((e) => e.textContent)).toEqual(["Quyết định", "Thẻ từng mã"]);
  expect(within(nav).getByRole("button", { name: "Các file: Quan điểm thị trường" })).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("link", { name: /^Trước/ })).toBeNull();
  await click("link", "Tiếp: Quyết định của CIO");
  expect(window.location.hash).toBe(link(RANKING, "1_decision/cio.md"));
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
  expect(screen.getByRole("article")).toHaveFocus();
  expect(within(nav).getByRole("link", { name: "Quyết định của CIO" })).toHaveAttribute("aria-current", "true");
  await click("link", "Tiếp: HPG");
  expect(screen.queryByRole("link", { name: /^Tiếp/ })).toBeNull();
  await click("link", "Trước: Quyết định của CIO");
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
});

test("a link in the text carries the address of the file of the same report; a dead one goes nowhere", async () => {
  await open(link(RANKING));
  expect(screen.queryByRole("link", { name: "nowhere" })).toBeNull();
  await click("link", "part", link(RANKING));
  expect(window.location.hash).toBe(link(RANKING));
  expect(screen.getByRole("link", { name: "CIO" })).toHaveAttribute("href", link(RANKING, "1_decision/cio.md"));
  await click("link", "CIO");
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
});

test("a click with a modifier key is the browser's", async () => {
  await open(link(RANKING));
  const part = screen.getByRole("link", { name: "part" });
  expect(fireEvent.click(part)).toBe(false);
  let untouched = false;
  await moveTo("#x", () => { untouched = fireEvent.click(part, { ctrlKey: true }); });
  expect(untouched).toBe(true);
});

test("a file that cannot be read says so and can be tried again; so can the list of files", async () => {
  const file = `/api/reports/${RANKING}/1_decision/cio.md`;
  broken = new Set([file, `/api/reports/${RANKING}/files`]);
  await open(link(RANKING, "1_decision/cio.md"));
  expect(screen.getByRole("alert")).toHaveTextContent("Không đọc được báo cáo này.");
  broken.delete(`/api/reports/${RANKING}/files`);
  await click("button", "Thử lại");
  expect(screen.getByRole("alert")).toHaveTextContent("Không đọc được file này.");
  broken.clear();
  await click("button", "Thử lại");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
});

test("a late answer does not replace a newer selection", async () => {
  const slow = `/api/reports/${HPG}`;
  const slowFile = `/api/reports/${RANKING}/1_decision/stance.md`;
  hold = new Set([slow, slowFile]);
  await open(link(HPG));
  await go(link(EVENING));
  await act(async () => held.get(slow)!());
  expect(screen.getByText(`Body of ${EVENING}`)).toBeInTheDocument();
  expect(screen.queryByText(`Body of ${HPG}`)).toBeNull();
  await go(link(RANKING));
  await go(link(RANKING, "1_decision/cio.md"));
  await act(async () => held.get(slowFile)!());
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
  expect(screen.queryByText(/Body of stance/)).toBeNull();
});

test("a link to a report not listed reads the list once more, then says it is not there", async () => {
  await open(link("missing.md"));
  await settle();
  expect(lists()).toBe(2);
  expect(screen.getByText("Không tìm thấy báo cáo này.")).toBeInTheDocument();
  expect(reads()).toEqual([]);
  await click("link", /Danh sách báo cáo/);
  expect(rows()).toHaveLength(4);
});

test("only the newest list request says a report is not there", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  status = { ...STATUS, run: run({ status: "running", command: "research" }) };
  await open("#/reports");
  hold.add("/api/reports");
  await go(link("new.md"));
  status = { ...STATUS, run: run({ status: "done", command: "research", report: "new.md" }) };
  await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
  expect(queue).toHaveLength(2);
  await act(async () => queue[0]());
  expect(screen.queryByText("Không tìm thấy báo cáo này.")).toBeNull();
  expect(screen.getByText("Đang tải…")).toBeInTheDocument();
  await act(async () => queue[1]());
  expect(screen.getByText("Không tìm thấy báo cáo này.")).toBeInTheDocument();
  await go("#/reports");
  await go(link("new.md"));
  expect(screen.queryByText("Không tìm thấy báo cáo này.")).toBeNull();
  list = [report("new.md", { ticker: "FPT.VN" }), ...LIST];
  await act(async () => queue[2]());
  expect(screen.getByText("Body of new.md")).toBeInTheDocument();
});

test("a report written after the list was read opens from its link", async () => {
  await open("#/reports");
  list = [report("new.md", { ticker: "FPT.VN" }), ...LIST];
  await go(link("new.md"));
  expect(title()).toBe("Phân tích FPT");
  expect(screen.getByText("Body of new.md")).toBeInTheDocument();
  expect(lists()).toBe(2);
});

test("%E0 and a name with spaces and / survive the address", async () => {
  const odd = "a b/c.md";
  list = [report(odd, { ticker: "AAA" })];
  await open(link(odd));
  expect(screen.getByText("Body of a b/c.md")).toBeInTheDocument();
  await go("#/reports?report=%E0");
  await settle();
  expect(screen.getByText("Không tìm thấy báo cáo này.")).toBeInTheDocument();
  await go("#/reports?report=");
  expect(rows()).toHaveLength(1);
});

test("a finished run reloads the list and leaves the open file as it is", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  status = { ...STATUS, run: run({ status: "running", command: "morning" }) };
  await open(link(RANKING, "1_decision/cio.md"));
  const before = reads().length;
  list = [report("new.md", { ticker: "FPT.VN" }), ...LIST];
  status = { ...STATUS, run: run({ status: "done", command: "morning", report: "new.md" }) };
  await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(lists()).toBe(2);
  expect(reads()).toHaveLength(before);
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
  await go("#/reports");
  expect(rows()).toHaveLength(5);
});

test("works where scrollIntoView does not exist", async () => {
  delete (Element.prototype as Partial<Element>).scrollIntoView;
  await open("#/reports");
  await click("link", "Xếp hạng VN30");
  await click("link", "Tiếp: Quyết định của CIO");
  expect(screen.getByText("Body of 1_decision/cio.md")).toBeInTheDocument();
});
