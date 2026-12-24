import { readFileSync } from "node:fs";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import RunScreen from "./RunScreen";
import { StatusProvider } from "./status";
import { status as server, tasks as TASKS } from "./fixtures";
import { agentsProgress, runOf, stepsProgress } from "./runFixtures";
import type { AgentState, RunStatus, Status, StepState, Tasks } from "./api";

type Line = { at: string; text: string; note: boolean };
let run: RunStatus, lines: Line[], down: boolean, sinces: string[];
let posts: { url: string; body?: string }[];
let status: Status, tasks: Tasks, hung: boolean, statusDown: boolean, statusReads: number;
let answer: { code: number; body: unknown };

beforeEach(() => {
  vi.useFakeTimers();
  run = runOf({ ticker: "HPG.VN", progress: agentsProgress(["running", "running", "running", "running"]) });
  lines = [{ at: "10:31", text: "Bắt đầu phân tích HPG", note: true }];
  down = false;
  sinces = [];
  posts = [];
  status = server;
  tasks = { ...TASKS, collect_allowed: true };
  hung = statusDown = false;
  statusReads = 0;
  answer = { code: 200, body: { status: "started" } };
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    if (down) return Promise.reject(new TypeError("offline"));
    const post = init?.method === "POST";
    if (url === "/api/status") statusReads++;
    if (statusDown && url === "/api/status") return Promise.reject(new TypeError("offline"));
    if (hung && url.startsWith("/api/run") && !post) return new Promise<Response>(() => {});
    if (post) posts.push({ url, body: init.body as string | undefined });
    const since = Number(url.split("since=")[1]);
    if (url.startsWith("/api/run/log")) sinces.push(String(since));
    const body = post ? answer.body : url === "/api/status" ? { ...status, run }
      : url === "/api/tasks" ? tasks : url === "/api/run" ? run : { lines: lines.slice(since), total: lines.length };
    const code = post ? answer.code : 200;
    return Promise.resolve({ ok: code < 400, status: code, json: () => Promise.resolve(body) } as Response);
  }));
  window.location.hash = "#/run";
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const wait = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const open = async () => {
  render(<StatusProvider><RunScreen /></StatusProvider>);
  await wait();
  await wait();
};
const click = async (el: HTMLElement) => { await act(async () => { fireEvent.click(el); }); await wait(); };
const h1 = () => screen.getByRole("heading", { level: 1 });
const rooms = () => within(screen.getByRole("list", { name: "Các phòng" })).getAllByRole("button");
const shownRoom = () => within(screen.getByRole("region", { name: "Phòng đang xem" })).getByRole("heading").textContent;
const logBox = () => screen.getByRole("heading", { name: "Log chạy" }).closest("section")!;
const texts = () => Array.from(logBox().querySelectorAll(".nk > span:last-child"), (e) => e.textContent);
const ALL_DONE = Array<AgentState>(12).fill("done");

test("the screen asks every 2 s while running and takes only the new lines", async () => {
  await open();
  expect(h1()).toHaveTextContent("HPG: 4 agent đang phân tích cùng lúc");
  expect(rooms()).toHaveLength(5);
  expect(shownRoom()).toBe("Phân tích");
  lines = [...lines, { at: "10:33", text: "Thị trường xong", note: true }];
  await wait(2000);
  expect(texts()).toEqual(["Thị trường xong", "Bắt đầu phân tích HPG"]);
  expect(sinces.at(-1)).toBe("1");
});

test("it stops asking once the finished run's last lines are in", async () => {
  run = { ...run, status: "done", ended: "2026-11-06T10:46:00", report: "HPG 1.md",
    progress: agentsProgress(ALL_DONE, { room: 4, rating: "Hold" }) };
  await open();
  await wait(4000);
  const asked = sinces.length;
  await wait(60000);
  expect(sinces).toHaveLength(asked);
  expect(h1()).toHaveTextContent("HPG: kết luận Hold");
  expect(screen.getByRole("link", { name: "Đọc báo cáo" })).toHaveAttribute("href", "#/reports?report=HPG%201.md");
  expect(screen.queryByRole("button", { name: "Chạy lại từ đầu" })).toBeNull();
});

test("the running room is shown until another is picked, and a new run drops the pick", async () => {
  await open();
  run = { ...run, progress: agentsProgress([...ALL_DONE.slice(0, 4), "running"], { room: 1 }) };
  await wait(2000);
  expect(shownRoom()).toBe("Tranh luận");
  await click(rooms()[0]);
  await wait(2000);
  expect(shownRoom()).toBe("Phân tích");
  // another tab starts a new run while this one still holds the old lines
  run = runOf({ id: 2, ticker: "FPT.VN", began: "2026-11-06T10:50:00",
    progress: agentsProgress([...ALL_DONE.slice(0, 4), "running"], { room: 1 }) });
  lines = [{ at: "10:50", text: "Bắt đầu phân tích FPT", note: true }];
  await wait(2000);
  await wait(1);
  expect(h1()).toHaveTextContent("FPT: phe mua và phe bán đang tranh luận");
  expect(shownRoom()).toBe("Tranh luận");
  expect(texts()).toEqual(["Bắt đầu phân tích FPT"]);
});

test("a run started elsewhere is picked up after this one has ended", async () => {
  run = { ...run, status: "done", progress: agentsProgress(ALL_DONE, { room: 4 }) };
  await open();
  await wait(4000);
  run = runOf({ id: 2, ticker: "FPT.VN", progress: agentsProgress(["running"]) });
  await wait(10000);
  await wait();
  expect(h1()).toHaveTextContent("FPT: 4 agent");
});

test("a lost connection keeps what was read and says so", async () => {
  await open();
  down = true;
  await wait(2000);
  expect(h1()).toHaveTextContent("HPG: 4 agent đang phân tích cùng lúc");
  expect(screen.getByText("Mất kết nối, đang giữ nội dung đọc được lần cuối.")).toBeInTheDocument();
  expect(texts()).toEqual(["Bắt đầu phân tích HPG"]);
  expect(window.location.hash).toBe("#/run");
  down = false;
  await wait(2000);
  expect(screen.queryByText("Mất kết nối, đang giữ nội dung đọc được lần cuối.")).toBeNull();
});

test("no command yet: on to the tasks screen", async () => {
  run = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };
  await open();
  expect(window.location.hash).toBe("#/control");
});

test("the compact log is the 8 newest notes, the full one every line oldest first", async () => {
  lines = Array.from({ length: 10 }, (_, i) => ({ at: "10:31", text: `mốc ${i}`, note: true }));
  lines.splice(1, 0, { at: "10:31", text: "<b>thô</b>", note: false });
  await open();
  expect(texts()).toEqual([9, 8, 7, 6, 5, 4, 3, 2].map((i) => `mốc ${i}`));
  await click(screen.getByRole("button", { name: "Xem cả log, 11 dòng" }));
  expect(texts()).toHaveLength(11);
  expect(texts().slice(0, 2)).toEqual(["mốc 0", "<b>thô</b>"]);
  expect(logBox().querySelector("b")).toBeNull();
  await click(screen.getByRole("button", { name: "Thu gọn log" }));
  expect(texts()).toHaveLength(8);
});

test("agent text is plain and opens in place", async () => {
  run = { ...run, progress: agentsProgress(["done"], { texts: { 0: ["<img src=x> giá tăng"] } }) };
  await open();
  const text = screen.getByText("<img src=x> giá tăng");
  expect(text).toHaveClass("van", "cut");
  await click(screen.getByRole("button", { name: "Xem đầy đủ" }));
  expect(text).not.toHaveClass("cut");
  expect(screen.getByRole("button", { name: "Thu gọn" })).toHaveAttribute("aria-expanded", "true");
});

test("a debater between turns has a done desk in the room list and keeps its words", async () => {
  run = { ...run, progress: agentsProgress(["done", "done", "done", "done", "between", "running"],
    { room: 1, rounds: 2, turns: { 4: 1 } }) };
  await open();
  expect(rooms()[1].querySelectorAll(".g")[0]).toHaveClass("done");
  expect(screen.getByText("Xong lượt 1/2, chờ lượt sau")).toHaveClass("waiting");
});

test("the room list keeps the icon's gap beside its state words", () => {
  const css: string = readFileSync("src/styles.css", "utf8");
  expect(css).not.toContain(".doc button > span:first-child > span");
  expect(css).toMatch(/\.doc button > span:first-child \{[^}]*flex-direction: column/);
});

test("a failed run shows the error and reruns only after the question", async () => {
  run = { ...run, status: "error", error: "thiếu API key", ended: "2026-11-06T10:44:00",
    progress: agentsProgress(Array<AgentState>(12).fill("not_run"), { started: false }) };
  await open();
  expect(screen.getByText("Không bắt đầu được")).toBeInTheDocument();
  expect(screen.getByText("thiếu API key")).toBeInTheDocument();
  expect(document.querySelector(".doc li.error")).toBeNull();
  await click(screen.getByRole("button", { name: "Chạy lại từ đầu" }));
  const ask = screen.getByRole("group", { name: "Xác nhận chạy lệnh" });
  expect(ask).toHaveTextContent("12 agent gọi model AI nên tốn tiền. Chạy lại là gọi lại từ đầu. Đã chạy thì không hủy được.");
  expect(posts).toEqual([]);
  answer = { code: 409, body: { detail: "Đang có lệnh khác chạy. Mỗi lúc chỉ chạy một lệnh." } };
  await click(within(ask).getByRole("button", { name: "Xác nhận chạy" }));
  expect(posts).toEqual([{ url: "/api/run/research", body: JSON.stringify({ ticker: "HPG" }) }]);
  expect(screen.getByRole("alert")).toHaveTextContent("Đang có lệnh khác chạy. Mỗi lúc chỉ chạy một lệnh.");
});

test("a collection reruns without a question and shows where it got to", async () => {
  run = runOf({ command: "collect", status: "error", error: "TCBS từ chối ở VNM. Chạy lại để tải tiếp.",
    ended: "2026-11-06T10:44:00",
    progress: { kind: "collect", symbol: "VNM", index: 3, done: 2, total: 28, stopped: "VNM: 403" } });
  await open();
  expect(h1()).toHaveTextContent("Thu thập dữ liệu đã dừng vì lỗi");
  expect(screen.getByText("VNM (3/28)")).toBeInTheDocument();
  expect(screen.getByText("Đã xong 2 mã, dừng ở VNM")).toBeInTheDocument();
  const bar = screen.getByRole("progressbar", { name: "Số mã đã xong" });
  expect(bar).toHaveAttribute("aria-valuenow", "2");
  expect(bar).toHaveAttribute("aria-valuemax", "28");
  await click(screen.getByRole("button", { name: "Chạy lại từ đầu" }));
  expect(screen.queryByRole("group", { name: "Xác nhận chạy lệnh" })).toBeNull();
  expect(posts.map((p) => p.url)).toEqual(["/api/run/collect"]);
});

test("a routine lists its steps", async () => {
  run = runOf({ command: "evening", progress: stepsProgress("evening", ["done", "running", "waiting", "waiting", "waiting", "waiting"]) });
  await open();
  const steps = screen.getByRole("heading", { name: "Các bước" }).closest("section")!;
  expect(within(steps).getAllByRole("listitem")).toHaveLength(6);
  expect(steps).toHaveTextContent("Đánh giá danh mục (gọi model AI)Chờ");
});

test("an older server's shapes: string log lines, a run without id, times or progress", async () => {
  run = { status: "running", command: "morning", started_at: "10:31", finished_at: null, error: null, report: null };
  lines = ["▶ Bắt đầu morning…", "đọc kế hoạch"] as unknown as Line[];
  await open();
  await wait(2000);
  expect(h1()).toHaveTextContent("Đang chạy báo cáo sáng");
  expect(screen.getByText("Bắt đầu 10:31. Không hủy được. Rời màn này thì lệnh vẫn chạy.")).toBeInTheDocument();
  expect(texts()).toEqual(["đọc kế hoạch", "▶ Bắt đầu morning…"]);
  run = { ...run, status: "done", finished_at: "10:46" };
  await wait(2000);
  expect(screen.getByText("Chạy từ 10:31 đến 10:46.")).toBeInTheDocument();
});

test("a read that hangs counts as lost, and reading goes on", async () => {
  await open();
  hung = true;
  await wait(2000 + 10000);
  expect(screen.getByText("Mất kết nối, đang giữ nội dung đọc được lần cuối.")).toBeInTheDocument();
  expect(texts()).toEqual(["Bắt đầu phân tích HPG"]);
  hung = false;
  await wait(2000);
  expect(screen.queryByText("Mất kết nối, đang giữ nội dung đọc được lần cuối.")).toBeNull();
});

const rerun = () => screen.getByRole("button", { name: "Chạy lại từ đầu" });
const broken = (command: string): RunStatus =>
  runOf({ command, ticker: command === "research" ? "HPG.VN" : null, status: "error", error: "x", ended: "2026-11-06T10:44:00" });

test.each(["morning", "evening"])("no rerun of %s without TCBS, and it says why", async (command) => {
  run = broken(command);
  status = { ...server, tcbs: { ...server.tcbs, signed_in: false } };
  await open();
  expect(rerun()).toBeDisabled();
  expect(screen.getByText("Bị chặn, cần đăng nhập TCBS")).toBeInTheDocument();
});

test("no collect rerun while the session forbids it", async () => {
  run = broken("collect");
  tasks = { ...tasks, collect_allowed: false };
  await open();
  expect(rerun()).toBeDisabled();
  expect(screen.getByText("Chạy được sau 15:00")).toBeInTheDocument();
});

test("no rerun once the status reader has lost the server", async () => {
  run = broken("research");
  await open();
  expect(rerun()).toBeEnabled();
  statusDown = true;
  await wait(20000);
  expect(rerun()).toBeDisabled();
  expect(screen.getByText("Mất kết nối, chưa chạy được lệnh")).toBeInTheDocument();
});

test("the question sits below the heading row, and a 409 reads the status again", async () => {
  run = broken("morning");
  answer = { code: 409, body: { detail: "Đang có lệnh khác chạy. Mỗi lúc chỉ chạy một lệnh." } };
  await open();
  await click(rerun());
  const ask = screen.getByRole("group", { name: "Xác nhận chạy lệnh" });
  expect(ask.parentElement).toHaveClass("run-ask");
  const before = statusReads;
  await click(within(ask).getByRole("button", { name: "Xác nhận chạy" }));
  expect(statusReads).toBe(before + 1);
});

test("the rerun unlocks as soon as the watched run ends, not at the next status read", async () => {
  await open();
  run = broken("research");
  await wait(2000);
  await wait();
  expect(rerun()).toBeEnabled();
});

test("the run screen is one column at every width, its steps outside the old .steps rule", async () => {
  const css: string = readFileSync("src/styles.css", "utf8");
  expect(css).toMatch(/\.tasks\.run \{[^}]*grid-template-columns: minmax\(0, 1fr\)/);
  expect(css).not.toMatch(/\.ket\b/);
  expect(css).toMatch(/\.run \.btn\.back \{[^}]*justify-self: start/);
  run = runOf({ command: "evening", progress: stepsProgress("evening", Array(6).fill("waiting")) });
  await open();
  expect(screen.getByRole("heading", { name: "Các bước" }).nextElementSibling).not.toHaveClass("steps");
});

test("a collection that missed some listings names them and claims no more", async () => {
  run = runOf({ command: "collect", status: "done", ended: "2026-11-06T10:46:00",
    progress: { kind: "collect", symbol: "VNM", index: 28, done: 28, total: 28, stopped: null, missing: ["HPG", "VNM"] } });
  await open();
  expect(screen.getByText("Đã duyệt 28 mã, chưa lưu được đủ 2 mã: HPG, VNM. Chạy lại trong hôm nay.")).toBeInTheDocument();
  expect(screen.queryByText("Đã xong tất cả")).toBeNull();
  expect(document.body).not.toHaveTextContent("đủ 28 mã");
});

test("a collection from an older server, which names none, is all done", async () => {
  run = runOf({ command: "collect", status: "done", ended: "2026-11-06T10:46:00",
    progress: { kind: "collect", symbol: "VNM", index: 28, done: 28, total: 28, stopped: null } });
  await open();
  expect(screen.getByText("Đã xong tất cả")).toBeInTheDocument();
});

test("a run of an earlier day shows its date everywhere", async () => {
  status = { ...server, day: "2026-11-07" };
  run = { ...broken("research"), progress: agentsProgress(["done", "stopped"], { failed: { room: 0, agent: null } }) };
  await open();
  expect(screen.getByText(/^Bắt đầu 06\/11 10:31, dừng lúc 06\/11 10:44/)).toBeInTheDocument();
  expect(screen.getByText(/^Phòng Phân tích báo lỗi lúc 06\/11 10:44/)).toBeInTheDocument();
  expect(screen.getByText("Xong lúc 06/11 10:35")).toBeInTheDocument();
});

test("only the title is announced, not the minutes that pass", async () => {
  await open();
  const live = document.querySelector("[aria-live=polite]")!;
  expect(live).toHaveTextContent(/^HPG: 4 agent đang phân tích cùng lúc$/);
});

const KEPT = "Không có kế hoạch mới. Kế hoạch cũ, nếu có, vẫn đang được dùng.";
const RANK_ERROR = "Không đọc được quyết định của CIO.";
const NINE_DONE = Array<StepState>(9).fill("done");
const ranking = (states: StepState[], more: Partial<RunStatus> = {}) =>
  runOf({ command: "rank", progress: stepsProgress("rank", states), ...more });
const failedRanking = (states: StepState[] = [...NINE_DONE.slice(0, 4), "error", ...Array<StepState>(4).fill("not_run")]) =>
  ranking(states, { status: "error", error: RANK_ERROR, ended: "2026-11-06T10:44:00" });
const stepRows = () =>
  within(screen.getByRole("heading", { name: "Các bước" }).closest("section")!).getAllByRole("listitem");

test("a running ranking lists its nine steps and says nothing of the plan", async () => {
  run = ranking(["done", "done", "done", "done", "running", "waiting", "waiting", "waiting", "waiting"]);
  await open();
  expect(h1()).toHaveTextContent("Đang xếp hạng lại");
  expect(stepRows()).toHaveLength(9);
  expect(stepRows()[0]).toHaveTextContent("Đọc tài khoản và tổng kết xếp hạng cũ (gọi model AI)Xong lúc 10:35");
  expect(stepRows()[1]).toHaveTextContent(/^Lọc cổ phiếu trong rổXong lúc 10:35$/);
  expect(screen.queryByText(KEPT)).toBeNull();
  expect(screen.queryByRole("button", { name: "Chạy lại từ đầu" })).toBeNull();
});

test.each([["XH 1.md", true], [null, false]])("a finished ranking with report %s", async (report, linked) => {
  run = ranking(NINE_DONE, { status: "done", report, ended: "2026-11-06T10:44:00" });
  await open();
  expect(h1()).toHaveTextContent("Xếp hạng lại đã xong");
  const link = screen.queryByRole("link", { name: "Đọc báo cáo" });
  if (linked) expect(link).toHaveAttribute("href", "#/reports?report=XH%201.md");
  else expect(link).toBeNull();
  expect(screen.queryByText(KEPT)).toBeNull();
});

test.each<[string, StepState[]]>([
  ["a step", ["done", "done", "done", "done", "error", "not_run", "not_run", "not_run", "not_run"]],
  ["the CIO, with the report written", [...NINE_DONE.slice(0, 7), "error", "done"]],
])("a ranking failed at %s keeps the earlier plan", async (_, states) => {
  run = failedRanking(states);
  await open();
  expect(h1()).toHaveTextContent("Xếp hạng lại đã dừng vì lỗi");
  const code = screen.getByText(RANK_ERROR);
  expect(code.tagName).toBe("CODE");
  expect(code.nextElementSibling).toBe(screen.getByText(KEPT));
  expect(code.parentElement).toHaveClass("loi-o");
  expect(stepRows()[states.indexOf("error")]).toHaveTextContent("Lỗi lúc 10:35");
});

test.each(["research", "morning", "evening", "collect"])("a failed %s says nothing of the plan", async (command) => {
  run = broken(command);
  await open();
  expect(screen.queryByText(KEPT)).toBeNull();
});

test("a ranking reruns only after its own question, once, and 'Để sau' gives the focus back", async () => {
  run = failedRanking();
  await open();
  await click(rerun());
  let ask = screen.getByRole("group", { name: "Xác nhận chạy lệnh" });
  expect(ask.querySelector("p")!.textContent).toBe("Chạy bây giờ? Xếp hạng lại gọi model AI nên tốn tiền. "
    + "Chạy lại là gọi lại từ đầu. Đã chạy thì không hủy được. Kế hoạch hiện tại sẽ được thay khi chạy xong.");
  expect(ask.querySelector("b")).toHaveTextContent("Chạy bây giờ?");
  expect(ask).not.toHaveTextContent("Báo cáo");
  const later = within(ask).getByRole("button", { name: "Để sau" });
  expect(later).toHaveFocus();
  await click(later);
  expect(rerun()).toHaveFocus();
  expect(posts).toEqual([]);
  await click(rerun());
  ask = screen.getByRole("group", { name: "Xác nhận chạy lệnh" });
  const ok = within(ask).getByRole("button", { name: "Xác nhận chạy" });
  await act(async () => { fireEvent.click(ok); fireEvent.click(ok); });
  await wait();
  expect(posts.map((p) => p.url)).toEqual(["/api/run/rank"]);
});

test.each(["morning", "evening"])("the question of %s keeps its words", async (command) => {
  run = broken(command);
  await open();
  await click(rerun());
  expect(screen.getByRole("group", { name: "Xác nhận chạy lệnh" }).querySelector("p")!.textContent).toBe(
    "Chạy bây giờ? Báo cáo gọi model AI nên tốn tiền. Chạy lại là gọi lại từ đầu. Đã chạy thì không hủy được.");
});

test("no ranking rerun without TCBS", async () => {
  run = failedRanking();
  status = { ...server, tcbs: { ...server.tcbs, expired: true } };
  await open();
  expect(rerun()).toBeDisabled();
  expect(screen.getByText("Bị chặn, cần đăng nhập TCBS")).toHaveClass("warn-text");
});

test("no ranking rerun once the server is lost", async () => {
  run = failedRanking();
  await open();
  statusDown = true;
  await wait(20000);
  expect(rerun()).toBeDisabled();
  expect(screen.getByText("Mất kết nối, chưa chạy được lệnh")).toHaveClass("muted");
});

test("no ranking rerun while another command runs", async () => {
  run = failedRanking();
  // the run screen still shows the failed run; the status reader already knows of the next one
  vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(
    url === "/api/status" ? { ...status, run: runOf({ command: "collect" }) }
      : url === "/api/tasks" ? tasks : url === "/api/run" ? run : { lines: [], total: 0 }) } as Response)));
  await open();
  expect(rerun()).toBeDisabled();
  expect(screen.getByText("Chờ lệnh đang chạy xong. Mỗi lúc chỉ chạy một lệnh.")).toHaveClass("muted");
});

test("each of the nine steps has its name and, where a model is called, the mark", async () => {
  run = ranking(Array<StepState>(9).fill("waiting"));
  await open();
  const AI = " (gọi model AI)";
  expect(stepRows().map((li) => li.children[1].textContent)).toEqual([
    "Đọc tài khoản và tổng kết xếp hạng cũ" + AI, "Lọc cổ phiếu trong rổ", "Phân tích vĩ mô và ngành" + AI,
    "Quan điểm thị trường" + AI, "Viết thẻ từng mã" + AI, "Đọc lại phân tích cũ", "Hội đồng tranh luận" + AI,
    "Quyết định của CIO" + AI, "Viết báo cáo",
  ]);
});

test.each<[string, Partial<Status>, string]>([
  ["TCBS never signed in", { tcbs: { ...server.tcbs, signed_in: false } }, "Bị chặn, cần đăng nhập TCBS"],
  ["a ranking is running", { run: runOf({ id: 2, command: "rank" }) }, "Chờ lệnh đang chạy xong. Mỗi lúc chỉ chạy một lệnh."],
  ["TCBS expired while a command runs", { tcbs: { ...server.tcbs, expired: true }, run: runOf({ command: "collect" }) },
    "Bị chặn, cần đăng nhập TCBS"],
])("no ranking rerun when %s", async (_, over, line) => {
  run = failedRanking();
  // the run screen still holds the failed run while the status reader knows better
  const answers: Record<string, () => unknown> = {
    "/api/status": () => ({ ...status, run, ...over }), "/api/tasks": () => tasks, "/api/run": () => run,
  };
  vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve({ ok: true, status: 200,
    json: () => Promise.resolve(answers[url]?.() ?? { lines: [], total: 0 }) } as Response)));
  await open();
  expect(rerun()).toBeDisabled();
  expect(screen.getByText(line)).toBeInTheDocument();
});

test("the open session does not lock a ranking rerun", async () => {
  run = failedRanking();
  tasks = { ...TASKS, collect_allowed: false };
  await open();
  expect(rerun()).toBeEnabled();
});

test("a command the page does not know does not break the run screen", async () => {
  run = runOf({ command: "nosuch", status: "error", error: "lỗi lạ", ended: "2026-11-06T10:44:00" });
  await open();
  expect(h1()).toHaveTextContent("Lệnh");
  expect(screen.getByText("lỗi lạ")).toBeInTheDocument();
  expect(screen.queryByText(KEPT)).toBeNull();
});

test("the failure line stands apart from the error text", () => {
  const css: string = readFileSync("src/styles.css", "utf8");
  expect(css).toMatch(/\.loi-o code \+ p \{ margin-top: var\(--sp-2\); \}/);
  expect(css).toMatch(/\.loi-o code, \.log-full \{[^}]*overflow-wrap: anywhere/);
});
