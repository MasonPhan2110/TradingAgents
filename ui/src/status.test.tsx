import { act, cleanup, render, screen } from "@testing-library/react";
import { status } from "./fixtures";
import { StatusProvider, useStatus, type StatusState } from "./status";
import StatusLine from "./StatusLine";

let visible: DocumentVisibilityState, state: StatusState;
let answer: () => Promise<unknown>;
const fetchMock = vi.fn(() => answer());
const ok = (body: unknown = status) => () => Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
const down = () => () => Promise.reject(new Error("down"));
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const show = (v: DocumentVisibilityState) => {
  visible = v;
  return act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
};

function Probe() {
  state = useStatus();
  return null;
}
const open = async () => {
  const view = render(<StatusProvider><Probe /><StatusLine /></StatusProvider>);
  await wait(0);
  return view;
};

beforeEach(() => {
  vi.useFakeTimers({ now: new Date("2026-12-22T03:44:00Z") });
  visible = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visible);
  answer = ok();
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("reads at once, every 10 s while visible, and on becoming visible", async () => {
  await open();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(state.status).toEqual(status);
  await wait(10_000);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  await show("hidden");
  await wait(30_000);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  await show("visible");
  expect(fetchMock).toHaveBeenCalledTimes(3);
});

test("lost after two failures in a row, keeping the last answer and its Hanoi time", async () => {
  vi.setSystemTime(new Date("2026-12-22T03:43:55Z"));
  await open();
  answer = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
  await wait(10_000);
  expect(state.lost).toBe(false);
  answer = down();
  await wait(10_000);
  expect(state).toMatchObject({ lost: true, lastOk: "10:43", status });
  answer = ok();
  await act(async () => state.refresh());
  expect(state).toMatchObject({ lost: false, lastOk: "10:44" });
});

test("failing from the start", async () => {
  answer = down();
  await open();
  await wait(10_000);
  expect(state).toMatchObject({ lost: true, status: null, lastOk: null });
});

test("a request that never answers counts as a failure", async () => {
  answer = () => new Promise(() => {});
  await open();
  await wait(20_000);
  expect(state.lost).toBe(true);
});

test("an older answer does not overwrite a newer one", async () => {
  let release!: (v: unknown) => void;
  answer = () => new Promise((r) => { release = r; });
  await open();
  answer = ok({ ...status, kill: true });
  await act(async () => state.refresh());
  await act(async () => release({ ok: true, json: () => Promise.resolve(status) }));
  expect(state.status?.kill).toBe(true);
});

test("refresh tells its caller of the first good answer to a request no older than its own", async () => {
  await open();
  const done = vi.fn();
  let release!: (v: unknown) => void;
  answer = () => new Promise((r) => { release = r; });
  await act(async () => state.refresh());       // a request already on its way
  const early = release;
  answer = down();
  await act(async () => state.refresh(done));
  await act(async () => early({ ok: true, json: () => Promise.resolve(status) }));
  expect(done).not.toHaveBeenCalled();
  answer = ok();
  await wait(10_000);
  expect(done).toHaveBeenCalledTimes(1);
  await wait(10_000);
  expect(done).toHaveBeenCalledTimes(1);
});

test("no timer left after unmount", async () => {
  answer = () => new Promise(() => {});
  const view = await open();
  view.unmount();
  expect(vi.getTimerCount()).toBe(0);
});

test("the line: loading, then day, price and TCBS with its link", async () => {
  answer = () => new Promise(() => {});
  await open();
  expect(screen.getByText("Đang tải số liệu")).toBeInTheDocument();
  answer = ok({ ...status, tcbs: { ...status.tcbs, seconds_left: 600 } });
  await act(async () => state.refresh());
  expect(screen.getByText("Thứ Sáu 06/11/2026, trong phiên")).toBeInTheDocument();
  expect(screen.getByText("Giá đang khớp, quét lúc 13:14")).not.toHaveClass("warn");
  expect(screen.getByText("TCBS còn 10 phút")).toHaveClass("warn");
  expect(screen.getByRole("link", { name: "Đăng nhập lại" })).toHaveAttribute("href", "#/control?section=login");
});
