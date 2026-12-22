import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { RunStatus } from "./api";
import { status } from "./fixtures";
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
  await waitFor(() => expect(window.location.hash).toBe("#/control?report=HPG%201.md"));
});

test("hidden on #/control, and a run that ended there stays gone", () => {
  const next = open(run("running"), "#/control");
  expect(screen.queryByRole("link")).toBeNull();
  next(run("done"));
  next(run("done"), "#/");
  expect(screen.queryByRole("link")).toBeNull();
});

test("still running after leaving #/control: the strip is back", () => {
  const next = open(run("running"), "#/control");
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
