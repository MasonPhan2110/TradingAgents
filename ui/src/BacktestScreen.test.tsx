import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Backtest } from "./api";
import BacktestScreen, { forgetBacktest } from "./BacktestScreen";

const N = 21;
const day = (i: number) => `2026-11-${String(i + 3).padStart(2, "0")}`;
const RESULT: Backtest = {
  reason: null, capital: 300_000_000, vn30: true, unchecked: [],
  days: Array.from({ length: N }, (_, i) => ({
    day: day(i), equity: 300_000_000 + i * 1_000_000, vn30: 300_000_000 + i * 500_000,
    positions: i < 5 ? [] : [{ symbol: "AAA", shares: 1000, cost: 20000, price: 21000 }],
  })),
  trades: Array.from({ length: 10 }, (_, i) => ({ day: day(i + 5), time: "09:16", symbol: "AAA", side: "buy", shares: 100, price: 20000 })),
};

const reply = (body: unknown, status = 200) => ({ ok: status < 400, status, json: async () => body }) as Response;
const fetchMock = vi.fn();
beforeEach(() => {
  forgetBacktest();
  vi.useFakeTimers();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => reply(RESULT));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const button = (name: string | RegExp) => screen.getByRole("button", { name });
const click = async (name: string | RegExp) => { await act(async () => { fireEvent.click(button(name)); }); };
const tick = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });
const title = () => screen.getByRole("heading", { level: 1 }).textContent;
const figure = (name: string) => within(screen.getByTestId("account-figures")).getByText(name).parentElement!.textContent;
const slide = (to: number) => act(() => { fireEvent.change(screen.getByRole("slider"), { target: { value: String(to) } }); });
const capital = () => screen.getByLabelText("Vốn (VND)") as HTMLInputElement;

test("idle: default capital and speed, no result", () => {
  render(<BacktestScreen />);
  expect(title()).toBe("Backtest trên dữ liệu quá khứ");
  expect(capital().value).toBe("300.000.000");
  expect(button("×10")).toHaveAttribute("aria-pressed", "true");
  expect(figure("Tài sản")).toBe("Tài sản—");
  expect(screen.queryByRole("slider")).toBeNull();
  expect(document.querySelector(".bt-bieu, .legend")).toBeNull();
});

test("a capital under 10 million locks the button and says why", () => {
  render(<BacktestScreen />);
  fireEvent.change(capital(), { target: { value: "9.999.999" } });
  expect(button("Bắt đầu")).toBeDisabled();
  expect(screen.getByRole("alert")).toHaveTextContent("Vốn tối thiểu 10.000.000 để mua được một lô.");
});

test("run, pause, resume and stop, which keeps the figures of that session", async () => {
  render(<BacktestScreen />);
  await click("Bắt đầu");
  expect(fetchMock.mock.calls[0]).toEqual(["/api/backtest", expect.objectContaining({ method: "POST", body: '{"capital":300000000}' })]);
  expect(title()).toBe("Đang chạy, phiên 1/21");
  expect(capital()).toBeDisabled();
  tick(400);
  expect(title()).toBe("Đang chạy, phiên 5/21");
  await click("Tạm dừng");
  tick(1000);
  expect(title()).toBe("Tạm dừng ở phiên 5/21");
  expect(button("Tiếp tục")).toHaveFocus();
  await click("Tiếp tục");
  tick(200);
  expect(title()).toBe("Đang chạy, phiên 7/21");
  await click("Dừng hẳn");
  tick(1000);
  expect(title()).toBe("Đã dừng hẳn ở phiên 7/21");
  expect(figure("Tài sản")).toBe("Tài sản306.000.000");
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  expect(button("Chạy lại từ đầu")).toBeEnabled();
});

test("a new speed applies while running, and the run ends at the last session", async () => {
  render(<BacktestScreen />);
  await click("Bắt đầu");
  await click("×100");
  tick(200);
  expect(title()).toBe("Đã chạy xong 21 phiên");
  expect(screen.getByText("Ngày 23/11/2026. Mua bán giả lập, không đụng tới tài khoản thật. Dữ liệu 03/11 đến 23/11/2026.")).toBeInTheDocument();
});

test("seeking changes the figures, the positions and the trades", async () => {
  render(<BacktestScreen />);
  await click("Bắt đầu");
  await click("Dừng hẳn");
  expect(screen.getByText("Chưa giữ mã nào ở phiên này.")).toBeInTheDocument();
  slide(20);
  expect(title()).toBe("Đã chạy xong 21 phiên");
  expect(figure("Lãi/lỗ")).toBe("Lãi/lỗ+6,67%+20.000.000");
  expect(screen.getByRole("heading", { name: "Lệnh khớp giả lập, 10 lệnh" })).toBeInTheDocument();
  const trades = () => screen.getAllByRole("row").filter((r) => r.textContent!.includes("Mua AAA"));
  expect(trades()).toHaveLength(8);
  expect(trades()[0]).toHaveTextContent("17/11/2026");
  await click("Xem tất cả 10 lệnh");
  expect(trades()).toHaveLength(10);
  slide(6);
  expect(title()).toBe("Tạm dừng ở phiên 7/21");
  expect(trades()).toHaveLength(2);
  expect(screen.getByRole("cell", { name: /\+1\.000\.000/ })).toHaveTextContent("+5,00%");
});

test("leaving while playing keeps the result, paused", async () => {
  const first = render(<BacktestScreen />);
  await click("Bắt đầu");
  await click("×1");
  tick(1000);
  first.unmount();
  render(<BacktestScreen />);
  tick(2000);
  expect(title()).toBe("Tạm dừng ở phiên 2/21");
  expect(button("×1")).toHaveAttribute("aria-pressed", "true");
});

const pending = () => {
  let answer!: (r: Response) => void;
  fetchMock.mockImplementationOnce(() => new Promise<Response>((done) => { answer = done; }));
  return (body: unknown, status?: number) => act(async () => { answer(reply(body, status)); });
};

test("leaving while computing keeps the result, which waits paused at session 1", async () => {
  const answer = pending();
  const first = render(<BacktestScreen />);
  await click("Bắt đầu");
  first.unmount();
  await answer(RESULT);
  render(<BacktestScreen />);
  tick(1000);
  expect(title()).toBe("Tạm dừng ở phiên 1/21");
});

test("coming back while it computes shows so, and the reply then plays", async () => {
  const answer = pending();
  const first = render(<BacktestScreen />);
  await click("Bắt đầu");
  first.unmount();
  render(<BacktestScreen />);
  expect(button("Đang tính…")).toBeDisabled();
  await answer(RESULT);
  expect(title()).toBe("Đang chạy, phiên 1/21");
  expect(button("Tạm dừng")).toHaveFocus();
});

test("an error that arrived while away is shown on return", async () => {
  const answer = pending();
  const first = render(<BacktestScreen />);
  await click("Bắt đầu");
  first.unmount();
  await answer({ detail: "Vốn không hợp lệ" }, 400);
  render(<BacktestScreen />);
  expect(screen.getByRole("alert")).toHaveTextContent("Vốn không hợp lệ");
  expect(button("Bắt đầu")).toBeEnabled();
});

test("the slider is locked while computing", async () => {
  render(<BacktestScreen />);
  await click("Bắt đầu");
  await click("Dừng hẳn");
  const answer = pending();
  await click("Chạy lại từ đầu");
  expect(screen.getByRole("slider")).toBeDisabled();
  await answer(RESULT);
  expect(screen.getByRole("slider")).toBeEnabled();
});

test("the reply does not take the focus from where the user put it", async () => {
  const answer = pending();
  render(<BacktestScreen />);
  await click("Bắt đầu");
  button("×50").focus();
  await answer(RESULT);
  expect(button("×50")).toHaveFocus();
});

test.each([
  ["no_data", { ...RESULT, reason: "no_data", days: [], trades: [] }, 200],
  ["no_plan", { ...RESULT, reason: "no_plan", days: [], trades: [] }, 200],
  ["an error", { detail: "Lỗi" }, 500],
])("after %s the focus goes back to the run button", async (_, body, status) => {
  const answer = pending();
  render(<BacktestScreen />);
  button("Bắt đầu").focus();
  await click("Bắt đầu");
  (document.activeElement as HTMLElement).blur();   // a browser drops the focus of a disabled button
  await answer(body, status);
  expect(button("Bắt đầu")).toHaveFocus();
});

test("the trades start at 8 rows again on a new run", async () => {
  render(<BacktestScreen />);
  await click("Bắt đầu");
  await click("Dừng hẳn");
  slide(20);
  await click("Xem tất cả 10 lệnh");
  await click("Chạy lại từ đầu");
  await click("Dừng hẳn");
  slide(20);
  expect(button("Xem tất cả 10 lệnh")).toBeInTheDocument();
});

test("a server error is shown and the old result stays", async () => {
  render(<BacktestScreen />);
  await click("Bắt đầu");
  await click("Dừng hẳn");
  fetchMock.mockImplementationOnce(async () => reply({ detail: "Vốn không hợp lệ" }, 400));
  await click("Chạy lại từ đầu");
  expect(screen.getByRole("alert")).toHaveTextContent("Vốn không hợp lệ");
  expect(title()).toBe("Đã dừng hẳn ở phiên 1/21");
  fetchMock.mockImplementationOnce(async () => { throw new TypeError("Failed to fetch"); });
  await click("Chạy lại từ đầu");
  expect(screen.getByRole("alert")).toHaveTextContent("Không gửi được yêu cầu");
});

test("no one-minute data: says so and leads to the collection", async () => {
  fetchMock.mockImplementationOnce(async () => reply({ ...RESULT, reason: "no_data", vn30: false, days: [], trades: [] }));
  render(<BacktestScreen />);
  await click("Bắt đầu");
  expect(screen.getByText("Chưa có dữ liệu 1 phút để chạy backtest.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Thu thập dữ liệu" })).toHaveAttribute("href", "#/control?section=run");
  expect(screen.queryByRole("slider")).toBeNull();
});

test("no plan in the data: says so and draws no line", async () => {
  fetchMock.mockImplementationOnce(async () => reply({ ...RESULT, reason: "no_plan", vn30: false, days: [], trades: [] }));
  const { container } = render(<BacktestScreen />);
  await click("Bắt đầu");
  expect(screen.getByText("Chưa có kế hoạch nào trong khoảng dữ liệu, nên chưa chạy được backtest.")).toBeInTheDocument();
  expect(container.querySelector(".bt-bieu")).toBeNull();
  expect(container.querySelector(".legend")).toBeNull();
});

test("without the VN30 its two figures say why and its line is not drawn", async () => {
  fetchMock.mockImplementationOnce(async () => reply({ ...RESULT, vn30: false, days: RESULT.days.map((d) => ({ ...d, vn30: null })) }));
  const { container } = render(<BacktestScreen />);
  await click("Bắt đầu");
  expect(figure("VN30")).toBe("VN30—không có dữ liệu VN30");
  expect(figure("Alpha")).toBe("Alpha—không có dữ liệu VN30");
  expect(container.querySelector(".bt-vn30")).toBeNull();
  expect(container.querySelectorAll(".bt-the")).toHaveLength(1);
});

test("indices the plan's rules could not read are named", async () => {
  fetchMock.mockImplementationOnce(async () => reply({ ...RESULT, unchecked: ["VNINDEX", "VNMID"] }));
  render(<BacktestScreen />);
  await click("Bắt đầu");
  expect(screen.getByRole("status")).toHaveTextContent(
    "Không lấy được VNINDEX, VNMID: các điều kiện mua thêm và giảm tỷ trọng theo chỉ số này không được kiểm tra.");
});

test("no note when every index was read", async () => {
  render(<BacktestScreen />);
  await click("Bắt đầu");
  expect(screen.queryByText(/Không lấy được/)).toBeNull();
});
