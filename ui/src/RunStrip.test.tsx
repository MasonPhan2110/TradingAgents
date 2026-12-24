import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { RunStatus } from "./api";
import { status } from "./fixtures";
import { agentsProgress, stepsProgress } from "./runFixtures";
import RunStrip from "./RunStrip";
import type { StatusState } from "./status";

let state: StatusState;
vi.mock("./status", () => ({ useStatus: () => state }));

const read = (run?: RunStatus | null): StatusState =>
  ({ status: { ...status, run }, lost: false, lastOk: "10:44", refresh: () => {} });
const run = (s: RunStatus["status"], over: Partial<RunStatus> = {}): RunStatus =>
  ({ status: s, command: "research", ticker: "HPG", started_at: "10:31", finished_at: null, error: null, report: null, ...over });

/** Each call is one more answer from the server, at the given address. */
function open(first?: RunStatus | null, route = "#/") {
  state = read(first);
  const view = render(<RunStrip route={route} />);
  return (next: RunStatus | null | undefined, at = route) => {
    route = at;
    state = read(next);
    view.rerender(<RunStrip route={at} />);
  };
}

beforeEach(() => { window.location.hash = "#/"; });
afterEach(cleanup);

test.each([["done", run("done")], ["error", run("error")], ["idle", run("idle")], ["null", null], ["absent", undefined]])(
  "nothing for a run that is %s when the page opens", (_, first) => {
    open(first);
    expect(screen.queryByRole("link")).toBeNull();
  });

test("seen running, then done; a click drops it and follows the link", async () => {
  const next = open(run("running"));
  expect(screen.getByRole("link", { name: "Đang phân tích HPG" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toContainElement(screen.getByRole("link"));
  expect(document.body).toHaveFocus();
  next(run("done", { report: "HPG 1.md" }));
  fireEvent.click(screen.getByRole("link", { name: "Đã phân tích xong HPG" }));
  expect(screen.queryByRole("link")).toBeNull();
  await waitFor(() => expect(window.location.hash).toBe("#/run"));
});

test("hidden on #/run, and a run that ended there stays gone", () => {
  const next = open(run("running"), "#/run");
  expect(screen.queryByRole("link")).toBeNull();
  next(run("done"));
  next(run("done"), "#/");
  expect(screen.queryByRole("link")).toBeNull();
});

test("shown on the other screens", () => {
  open(run("running"), "#/reports");
  expect(screen.getByRole("link", { name: "Đang phân tích HPG" })).toBeInTheDocument();
});

test("still running after leaving #/run: the strip is back", () => {
  const next = open(run("running"), "#/run");
  next(run("running"), "#/");
  expect(screen.getByRole("link", { name: "Đang phân tích HPG" })).toBeInTheDocument();
});

test("a second run within the same minute shows again after the first strip was closed", () => {
  const next = open(run("running"));
  next(run("done"));
  fireEvent.click(screen.getByRole("link"));
  next(run("done"));
  expect(screen.queryByRole("link")).toBeNull();
  next(run("running"));
  next(run("error"));
  expect(screen.getByRole("link", { name: "Phân tích HPG đã dừng vì lỗi" })).toHaveClass("run-strip", "error");
});

test("a running strip closed by a click is armed again by the next answer", () => {
  const next = open(run("running"));
  fireEvent.click(screen.getByRole("link"));
  next(run("running"));
  next(run("done"));
  expect(screen.getByRole("link", { name: "Đã phân tích xong HPG" })).toBeInTheDocument();
});

test.each<[string, RunStatus]>([
  ["Đang phân tích HPG, phòng Tranh luận, lượt 1/2",
    run("running", { ticker: "HPG.VN", progress: agentsProgress(["done", "done", "done", "done", "running"], { room: 1, rounds: 2 }) })],
  ["Đang phân tích HPG, phòng Rủi ro", run("running", { progress: agentsProgress([], { room: 3 }) })],
  ["Đang chạy báo cáo sáng, bước 3/6: Đọc tin qua đêm",
    run("running", { command: "morning", progress: stepsProgress("morning", ["done", "done", "running", "waiting", "waiting", "waiting"]) })],
  ["Đang thu thập dữ liệu, VNM (3/28)",
    run("running", { command: "collect", progress: { kind: "collect", symbol: "VNM", index: 3, done: 2, total: 28, stopped: null } })],
  ["Đang xếp hạng lại, bước 5/9: Viết thẻ từng mã", run("running", { command: "rank",
    progress: stepsProgress("rank", ["done", "done", "done", "done", "running", "waiting", "waiting", "waiting", "waiting"]) })],
])("says where the run is: %s", (text, running) => {
  open(running);
  expect(screen.getByRole("link", { name: text })).toHaveAttribute("href", "#/run");
});

test("done with a conclusion names it", () => {
  const next = open(run("running"));
  next(run("done", { progress: agentsProgress([], { room: 4, rating: "Hold" }) }));
  expect(screen.getByRole("link", { name: "Đã phân tích xong HPG, kết luận Hold" })).toBeInTheDocument();
});

test.each<[RunStatus["status"], string]>([
  ["done", "Xếp hạng lại đã xong"], ["error", "Xếp hạng lại đã dừng vì lỗi"],
])("a watched ranking that ends %s says so and leads to the run", (end, text) => {
  const next = open(run("running", { command: "rank" }));
  expect(screen.getByRole("link", { name: "Đang xếp hạng lại" })).toBeInTheDocument();
  next(run(end, { command: "rank" }));
  expect(screen.getByRole("link", { name: text })).toHaveAttribute("href", "#/run");
});

test("no strip for a command the page does not know", () => {
  open(run("running", { command: "nosuch" }));
  expect(screen.queryByRole("link")).toBeNull();
});
