import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import Account from "./Account";
import type { Account as Data, Overview, Status } from "./api";
import { held, overview, status } from "./fixtures";
import { TodayView } from "./TodayScreen";

const refresh = vi.fn();
let mockStatus: Status | null;
vi.mock("./status", () => ({ useStatus: () => ({ status: mockStatus, lost: false, lastOk: null, refresh }) }));

let mockState: { data: Overview | null; error: string | null };
vi.mock("./api", async (orig) => ({ ...(await orig<typeof import("./api")>()), useOverview: () => mockState }));

const reply = (body: unknown, code = 200) => ({ ok: code < 300, status: code, json: async () => body });
const assume = (all: number): Data => ({
  ...held, capital: held.capital! + all * 1000, change: all * 1000,
  rows: held.rows.map((r) => ({ ...r, price: r.price! * (1 + all / 100) })),
});

let real: Data;
let whatif: (url: string) => Promise<unknown>;
const fetched = vi.fn();
const urls = () => fetched.mock.calls.map((c) => String(c[0]));

beforeEach(() => {
  vi.useFakeTimers();
  mockState = { data: { ...overview, account: held }, error: null };
  real = held;
  mockStatus = status;
  whatif = async (url) => reply(assume(Number(new URL(url, "http://x").searchParams.get("all"))));
  fetched.mockReset().mockImplementation((url: string) => (url === "/api/account" ? Promise.resolve(reply(real)) : whatif(url)));
  vi.stubGlobal("fetch", fetched);
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

const wait = (ms = 250) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const open = async () => {
  const view = render(<Account />);
  await wait(0);
  return view;
};
const push = async (view: ReturnType<typeof render>) => {
  mockState = { data: { ...mockState.data! }, error: null };
  view.rerender(<Account />);
  await wait(0);
};
const title = () => screen.getByRole("heading", { level: 1 });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const slide = (name: string, value: number) => fireEvent.change(screen.getByRole("slider", { name }), { target: { value: String(value) } });
const sliderValues = () => screen.getAllByRole("slider").map((s) => (s as HTMLInputElement).value);
const BANNER = "Đang giả định giá. Các số bên dưới không phải số thật.";
const table = () => screen.getByRole("table", { name: "Chi tiết từng mã đang giữ" });
const cells = (symbol: string) =>
  within(within(table()).getByRole("rowheader", { name: symbol }).closest("tr")!).getAllByRole("cell").map((c) => c.textContent);
const totalCells = () => cells(within(table()).getAllByRole("rowheader").at(-1)!.textContent!);

test("the real screen", async () => {
  await open();
  expect(title()).toHaveTextContent("Tổng tài sản 312.465.000, hôm nay +265.000");
  for (const name of ["Lãi/lỗ chưa chốt", "Nếu bán hết", "Tổng tài sản", "Cổ phiếu", "Tiền mặt"])
    expect(within(screen.getByTestId("account-figures")).getByText(name)).toBeInTheDocument();
  expect(screen.getByTestId("account-figures").children).toHaveLength(6);
  expect(screen.getByRole("heading", { name: "Khoảng cách tới các mức giá" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Chi tiết từng mã đang giữ" })).toBeInTheDocument();
  expect(screen.queryByRole("slider")).toBeNull();
  expect(screen.queryByText(BANNER)).toBeNull();
  expect(screen.getByText("Bán được là phần đã về tài khoản. Lãi/lỗ chưa trừ lãi vay margin; giá vốn là số TCBS báo. Mã đã bán hết trong ngày không có trong bảng.")).toBeInTheDocument();
  expect(refresh).toHaveBeenCalled();
});

test("the detail table", async () => {
  real = { ...held, rows: held.rows.map((r) => (r.symbol === "HPG" ? { ...r, settling: 0 } : r)) };
  await open();
  expect(within(table()).getAllByRole("columnheader").map((h) => h.textContent))
    .toEqual(["Mã", "Số lượng", "Giá vốn", "Giá", "Hôm nay", "Lãi/lỗ", "Giá trị", "Tỷ trọng"]);
  expect(cells("HPG")[0]).toContain("bán được 2.000, đang về 0");
  expect(cells("HPG")[2]).toContain("tham chiếu 27.250");
  expect(totalCells()).toEqual(["", "", "", "+265.000", "+4.115.000", "216.065.000", "69,1%"]);
  expect(within(table()).getByRole("rowheader", { name: "5 mã" })).toBeInTheDocument();
});

test("the totals say what they leave out", async () => {
  real = { ...held, rows: held.rows.map((r) =>
    r.symbol === "FPT" ? { ...r, ref: null, day: null } : r.symbol === "HPG" ? { ...r, cost: null, unrealized: null } : r) };
  await open();
  expect(totalCells()[3]).toBe("+265.000chưa gồm FPT");
  expect(totalCells()[4]).toBe("+4.115.000chưa gồm HPG");
});

test("with no gain known the total row writes none", async () => {
  real = { ...held, unrealized: 0, rows: held.rows.map((r) => ({ ...r, cost: null, unrealized: null })) };
  await open();
  expect(totalCells()[4]).toBe("—chưa gồm HPG, FPT, TCB và 2 mã khác");
});

test("a missing price leaves every weight out and locks the assumption", async () => {
  real = { ...held, rows: held.rows.map((r) => (r.symbol === "FPT" ? { ...r, price: null, value: null } : r)) };
  await open();
  for (const symbol of ["HPG", "FPT", "TCB", "MWG", "VCB"]) expect(cells(symbol).at(-1)).toBe("—");
  expect(totalCells().at(-1)).toBe("—");
  expect(within(table()).getByRole("rowheader", { name: "4/5 mã" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Giả định giá" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Giả định giá" })).toHaveAccessibleDescription("Thiếu giá FPT nên chưa giả định được.");
});

test("the same day label as Today", async () => {
  const account: Data = { ...held, source: "close", as_of: "2026-11-05", ref_as_of: "2026-11-04" };
  const shared = { ...overview, account };
  const today = render(<TodayView overview={shared} status={status} />);
  const label = today.container.querySelector(".today-compact > div > div")!.textContent!;
  today.unmount();
  mockState = { data: shared, error: null };
  real = account;
  await open();
  expect(label).toBe("Phiên 05/11");
  expect(within(screen.getByTestId("account-figures")).getByText(label)).toBeInTheDocument();
  expect(within(table()).getByRole("columnheader", { name: label })).toBeInTheDocument();
});

test.each([
  ["a status of a later day", status],
  ["no status either", null],
])("without the overview, with %s, a past record is dated and never today's", async (_, got) => {
  mockState = { data: null, error: "/api/overview: 500" };
  mockStatus = got;
  real = { ...held, source: "close", as_of: "2026-11-05", ref_as_of: "2026-11-04" };
  await open();
  expect(title()).toHaveTextContent("Tổng tài sản 312.465.000, phiên 05/11 +265.000");
  expect(screen.getByText(/^Số của 05\/11\. Cổ phiếu chiếm 69,1% vốn\.$/)).toBeInTheDocument();
  expect(within(screen.getByTestId("account-figures")).getByText("Phiên 05/11")).toBeInTheDocument();
  expect(within(table()).getByRole("columnheader", { name: "Phiên 05/11" })).toBeInTheDocument();
  expect(screen.queryByText(/Hôm nay|Kế hoạch lúc này/)).toBeNull();
});

test.each([
  ["a failed book", { book_error: "401" }, /Không đọc được tài khoản \(401\)/],
  ["never read", { source: null, rows: [] }, /Đăng nhập TCBS để đọc/],
])("%s links to the sign-in", async (_, more, text) => {
  real = { ...held, ...more };
  await open();
  expect(screen.getByText(text)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Đăng nhập/ })).toHaveAttribute("href", "#/control?section=login");
});

test("starting", async () => {
  await open();
  press("Giả định giá");
  expect(screen.getByText(BANNER)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Về số thật" })).toHaveFocus();
  const sliders = screen.getAllByRole("slider");
  expect(sliders).toHaveLength(6);
  for (const s of sliders) {
    expect(s).toHaveAttribute("min", "-10");
    expect(s).toHaveAttribute("max", "10");
    expect(s).toHaveAttribute("step", "0.5");
  }
  await wait();
  expect(title()).toHaveTextContent("Kéo để giả định giá");
});

test("moving all", async () => {
  await open();
  press("Giả định giá");
  slide("Cả danh mục", -5);
  await wait();
  expect(urls().at(-1)).toBe("/api/account/whatif?all=-5");
  expect(title()).toHaveTextContent("Nếu cả danh mục giảm 5%");
  expect(cells("HPG")[3]).toBe("—");
  expect(within(table()).getByRole("columnheader", { name: "Giá giả định" })).toBeInTheDocument();
  expect(cells("HPG")[2]).toContain("thật 27.650");
  expect(cells("HPG")[4]).toContain("thật +2.500.000");
  expect(cells("HPG")[5]).toContain("thật 55.300.000");
  expect(cells("HPG")[6]).toContain("thật 17,7%");
  expect(totalCells()[4]).toContain("thật +4.115.000");
  expect(totalCells()[5]).toContain("thật 216.065.000");
  expect(totalCells()[6]).toContain("thật 69,1%");

  slide("HPG", 0);
  await wait();
  expect(urls().at(-1)).toBe("/api/account/whatif?all=-5&pct.HPG=0");
  expect(screen.getByText("khác nhau")).toBeInTheDocument();
  slide("Cả danh mục", -3);
  await wait();
  expect(urls().at(-1)).toBe("/api/account/whatif?all=-3");

  press("Về 0%");
  expect(sliderValues()).toEqual(["0", "0", "0", "0", "0", "0"]);
  expect(screen.getByText(BANNER)).toBeInTheDocument();
});

test("back to real, and a late answer is not shown", async () => {
  await open();
  press("Giả định giá");
  let late!: (v: unknown) => void;
  whatif = () => new Promise((resolve) => { late = resolve; });
  slide("Cả danh mục", -5);
  await wait();
  press("Về số thật");
  expect(screen.queryByText(BANNER)).toBeNull();
  expect(title()).toHaveTextContent("Tổng tài sản 312.465.000");
  expect(screen.getByRole("button", { name: "Giả định giá" })).toHaveFocus();
  await act(async () => { late(reply(assume(-5))); await vi.advanceTimersByTimeAsync(0); });
  expect(title()).toHaveTextContent("Tổng tài sản 312.465.000");
  expect(screen.queryByText("Giá giả định")).toBeNull();
});

test("back to real drops a move still waiting to be sent", async () => {
  await open();
  press("Giả định giá");
  slide("Cả danh mục", -5);
  press("Về số thật");
  await wait();
  expect(urls().filter((url) => url.includes("whatif"))).toHaveLength(0);
});

test("an older answer does not replace a newer one", async () => {
  await open();
  press("Giả định giá");
  const answers: ((v: unknown) => void)[] = [];
  whatif = () => new Promise((resolve) => { answers.push(resolve); });
  slide("Cả danh mục", -1);
  await wait();
  slide("Cả danh mục", -2);
  await wait();
  await act(async () => { answers[1](reply(assume(-2))); await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { answers[0](reply(assume(-1))); await vi.advanceTimersByTimeAsync(0); });
  expect(title()).toHaveTextContent("giảm 2%");
});

test("a failed what-if keeps the banner and the last assumed numbers", async () => {
  await open();
  press("Giả định giá");
  slide("Cả danh mục", -5);
  await wait();
  whatif = async () => reply({ detail: "all: phải lớn hơn -100%" }, 400);
  slide("Cả danh mục", -8);
  await wait();
  expect(screen.getByText(BANNER)).toBeInTheDocument();
  expect(title()).toHaveTextContent("giảm 5%");
  expect(cells("HPG")[2]).toContain("thật 27.650");
  expect(screen.getByText("Không tính được giả định: all: phải lớn hơn -100%")).toBeInTheDocument();
});

test("new figures while assuming are read again, with the sliders where they were", async () => {
  const view = await open();
  press("Giả định giá");
  slide("HPG", -2);
  slide("FPT", 3);
  await wait();
  fetched.mockClear();
  await push(view);
  expect(urls()).toEqual(["/api/account", "/api/account/whatif?all=0&pct.HPG=-2&pct.FPT=3"]);
  expect((screen.getByRole("slider", { name: "HPG" }) as HTMLInputElement).value).toBe("-2");

  real = { ...held, rows: held.rows.filter((r) => r.symbol !== "HPG") };
  await push(view);
  fetched.mockClear();
  await push(view);
  expect(urls()[1]).toBe("/api/account/whatif?all=0&pct.FPT=3");

  real = { ...held, rows: held.rows.map((r) => (r.symbol === "FPT" ? { ...r, price: null } : r)) };
  await push(view);
  expect(screen.queryByText(BANNER)).toBeNull();
  expect(screen.queryByRole("slider")).toBeNull();
  expect(screen.getByText("Đã về số thật: thiếu giá FPT.")).toBeInTheDocument();
  expect(title()).toHaveFocus();
  expect(title()).toHaveAttribute("tabindex", "-1");
});

test("selling everything ends the assumption", async () => {
  const view = await open();
  press("Giả định giá");
  await wait();
  real = { ...held, rows: [], stocks: 0, capital: held.cash };
  await push(view);
  expect(screen.queryByText(BANNER)).toBeNull();
  expect(screen.queryByRole("slider")).toBeNull();
  expect(title()).toHaveTextContent("chưa giữ mã nào");
  expect(title()).toHaveFocus();
});

test("a new overview during the wait sends the pending move once", async () => {
  const view = await open();
  press("Giả định giá");
  await wait();
  slide("HPG", -2);
  fetched.mockClear();
  await push(view);
  await wait();
  expect(urls()).toEqual(["/api/account", "/api/account/whatif?all=0&pct.HPG=-2"]);
  expect((screen.getByRole("slider", { name: "HPG" }) as HTMLInputElement).value).toBe("-2");
});

test("a new overview with a what-if in flight: the older answer never shows", async () => {
  const view = await open();
  press("Giả định giá");
  const answers: ((v: unknown) => void)[] = [];
  whatif = () => new Promise((resolve) => { answers.push(resolve); });
  slide("HPG", -2);
  await wait();
  await push(view);
  const answer = (i: number, change: number) =>
    act(async () => { answers[i](reply({ ...assume(0), change })); await vi.advanceTimersByTimeAsync(0); });
  await answer(1, 222000);
  await answer(0, 111000);
  expect(screen.getByText("+222.000")).toBeInTheDocument();
  expect(screen.queryByText("+111.000")).toBeNull();
  expect((screen.getByRole("slider", { name: "HPG" }) as HTMLInputElement).value).toBe("-2");
});

test("not loaded, then a first read that fails", async () => {
  fetched.mockImplementationOnce(() => Promise.reject(new TypeError("Failed to fetch")));
  render(<Account />);
  expect(screen.getByText("Đang tải…")).toBeInTheDocument();
  await wait(0);
  expect(screen.getByRole("alert")).toHaveTextContent("Không đọc được tài khoản: Failed to fetch");
  press("Thử lại");
  await wait(0);
  expect(title()).toHaveTextContent("Tổng tài sản 312.465.000");
});
