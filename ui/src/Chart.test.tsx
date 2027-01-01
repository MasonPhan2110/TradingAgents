import { readFileSync } from "node:fs";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { ChartData, Overview } from "./api";
import Chart, { gapNote, levelRows, toCandles, toMarkers } from "./Chart";
import { chartData, overview, tile } from "./fixtures";
import { NewsProvider } from "./news";

const { mockSeries, mockVolume, mockChart, timeScale, priceScale, markers } = vi.hoisted(() => {
  const series = () => ({ setData: vi.fn(), createPriceLine: vi.fn((o: unknown) => o), removePriceLine: vi.fn(),
    update: vi.fn(), priceScale: () => priceScale, applyOptions: vi.fn() });
  const priceScale = { applyOptions: vi.fn() };
  const mockSeries = series(), mockVolume = series();
  const timeScale = { setVisibleLogicalRange: vi.fn(), getVisibleLogicalRange: vi.fn((): unknown => null) };
  const markers = { setMarkers: vi.fn() };
  const mockChart = {
    addSeries: vi.fn((kind: string) => (kind === "Histogram" ? mockVolume : mockSeries)), remove: vi.fn(),
    timeScale: () => timeScale, applyOptions: vi.fn(), subscribeCrosshairMove: vi.fn(), setCrosshairPosition: vi.fn(),
  };
  return { mockSeries, mockVolume, mockChart, timeScale, priceScale, markers };
});
vi.mock("lightweight-charts", () => ({
  createChart: vi.fn(() => mockChart),
  createSeriesMarkers: vi.fn(() => markers),
  TickMarkType: { Year: 0, Month: 1, DayOfMonth: 2 },
  CandlestickSeries: "Candlestick",
  HistogramSeries: "Histogram",
  LineStyle: { Dashed: 2, Dotted: 1 },
}));
vi.mock("./api", async () => {
  const actual = await vi.importActual<typeof import("./api")>("./api");
  return { ...actual, getChart: vi.fn(), getJSON: vi.fn() };
});

class FakeES {
  static CLOSED = 2;
  static all: FakeES[] = [];
  readyState = 1;
  on: Record<string, (e: unknown) => void> = {};
  addEventListener = vi.fn((name: string, f: (e: unknown) => void) => { this.on[name] = f; });
  close = vi.fn();
  constructor() { FakeES.all.push(this); }
}
const send = (name: string, payload: object) => act(async () => FakeES.all.at(-1)!.on[name]({ data: JSON.stringify(payload) }));
const push = (payload: object) => send("chart", payload);

const TILE = tile({
  symbol: "TCB", held: true, price: 21650, ref: 21950, kind: "live", as_of: "2026-11-06 13:14", stop: 20350,
  plan_stop: 20350, take_profit: 24000, cost: 22909, zone: [21600, 22000], action: "hold", target: 0.043, weight: 0.847,
  shares: 433, available: 400, settling: 33, unrealized: -545147, unrealized_pct: -0.055, day: -129900, at_stop: -1108047,
});
const DATA: ChartData = { ...chartData, day: "2026-11-06", now: "2026-11-06T13:14:00+07:00", tile: TILE, plan_reason: "Ngân hàng tốt", alerts: [
  { at: "13:14", level: "watch", symbol: "TCB", kind: "near_stop", message: "gần cắt lỗ", active: true },
  { at: "10:00", level: "info", symbol: "TCB", kind: "move", message: "biến động", active: false },
] };
const OVERVIEW: Overview = { ...overview, day: "2026-11-06",
  tiles: [tile({ symbol: "TCB", held: true }), tile({ symbol: "HDB", held: true })] };
const BACK = { href: "#/account", label: "Tài khoản" };

async function mocks(data: ChartData = DATA, o: Overview | Error = OVERVIEW) {
  const api = await import("./api");
  vi.mocked(api.getChart).mockReset().mockResolvedValue(data);
  vi.mocked(api.getJSON).mockReset().mockImplementation(() =>
    (o instanceof Error ? Promise.reject(o) : Promise.resolve(o)) as Promise<never>);
}
async function open(data: ChartData = DATA, o: Overview | Error = OVERVIEW) {
  await mocks(data, o);
  const view = render(<Chart symbol="TCB" back={BACK} />);
  await screen.findByRole("heading", { name: "Lệnh" });
  await act(async () => {});
  return view;
}
const box = (name: string) => screen.getByRole("heading", { name }).closest("section")!;
const kv = (section: string, name: string) =>
  within(box(section)).getByText(name, { selector: "span" }).closest(".kv")!.lastElementChild!.textContent;
const readout = () => document.querySelector<HTMLElement>(".readout")!;
const button = (name: string) => screen.getByRole("button", { name });
const lines = () => mockSeries.createPriceLine.mock.calls.map((c) => c[0] as { title: string; price: number });

beforeEach(() => {
  FakeES.all = [];
  vi.stubGlobal("EventSource", FakeES);
  vi.clearAllMocks();
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("gapNote", () => {
  const days = (...list: string[]) => list.map((t) => ({ t, o: 1, h: 1, l: 1, c: 1, v: 1 }));
  const month = (last: number) => days(...Array.from({ length: 20 }, (_, i) =>
    `2026-12-${String(last - 19 + i).padStart(2, "0")}`));
  test("an old last candle is dated", () => {
    expect(gapNote(days(...Array<string>(20).fill("2026-12-02")), "2026-12-22")).toBe("Dữ liệu đến 02/12.");
  });
  test("Friday's candle is current on Monday", () => {
    expect(gapNote(month(20).slice(0, 19).concat(days("2026-12-18")), "2026-12-21")).toBeNull();
  });
  test("today's live candle does not hide the hole before it", () => {
    const list = days(...Array<string>(20).fill("2026-12-02"), "2026-12-22");
    expect(gapNote(list, "2026-12-22")).toBe("Dữ liệu đến 02/12.");
  });
  test("few sessions, alone and with the old date", () => {
    expect(gapNote(month(22).slice(11), "2026-12-23")).toBe("Chỉ có 9 phiên dữ liệu.");
    expect(gapNote(month(20).slice(11), "2026-12-23")).toBe("Dữ liệu đến 20/12. Chỉ có 9 phiên dữ liệu.");
    expect(gapNote([], "2026-12-23")).toBeNull();
  });
});

describe("levelRows", () => {
  test("high to low, the zone as two rows, each with its distance from the price", () => {
    const rows = levelRows(DATA);
    expect(rows.map((r) => [r.label, r.price])).toEqual([
      ["Chốt lời", 24000], ["Giá vốn", 22909], ["Vùng mua, cao", 22000], ["Giá", 21650], ["Vùng mua, thấp", 21600],
      ["Cắt lỗ", 20350]]);
    expect(rows.find((r) => r.label === "Giá")!.gap).toBeNull();
    expect(rows.at(-1)!.gap).toBeCloseTo(20350 / 21650 - 1);
  });
  test("a missing level is left out", () => {
    const bare = { ...DATA, tile: undefined, levels: { entry_zone: null, stop: 20350, take_profit: null, cost: null } };
    expect(levelRows(bare).map((r) => r.label)).toEqual(["Giá", "Cắt lỗ"]);
  });
});

test("toCandles replaces the last candle with today's on the same day", () => {
  const out = toCandles(chartData.candles, chartData.today!.candle);
  expect(out.length).toBe(2);
  expect(out[1].time).toBe("2026-11-06");
});

test("toMarkers builds real and paper markers", () => {
  const m = toMarkers(chartData.real_trades, chartData.paper_trades);
  expect(m.length).toBe(2);
  // the legend and the grey say which is paper: no words over the candles
  expect(m.map((x) => x.text).filter(Boolean)).toEqual([]);
  expect(m[0].shape).toBe("arrowUp");
});

test("toMarkers: odd lots are smaller and sells point down", () => {
  const m = toMarkers([
    { day: "2026-11-05", time: "09:30", side: "sell", price: 22000, shares: 100 },
    { day: "2026-11-05", time: "10:00", side: "buy", price: 21900, shares: 10, odd: true },
  ], []);
  expect(m[0].shape).toBe("arrowDown");
  expect(m[0].position).toBe("aboveBar");
  expect(m[1].size).toBe(0.6);
});

test("the head: back, code strip, price with its kind, change, holding and the same sentence as Hôm nay", async () => {
  await open();
  expect(screen.getByRole("link", { name: "← Tài khoản" })).toHaveAttribute("href", "#/account");
  const strip = screen.getByRole("navigation", { name: "Chọn mã" });
  expect(within(strip).getByRole("link", { name: "TCB" })).toHaveAttribute("aria-current", "page");
  expect(within(strip).getByRole("link", { name: "HDB" })).toHaveAttribute("href", "#/chart/HDB");
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("TCB");
  const head = document.querySelector(".detail-head")!;
  expect(head).toHaveTextContent("21.650");
  expect(head).toHaveTextContent("giá đang khớp");
  expect(head).not.toHaveTextContent("06/11");
  expect(head).toHaveTextContent("−300 (−1,37%)");
  expect(head).toHaveTextContent("433 cp đang giữ");
  expect(head).toHaveTextContent("Theo dõi 13:14");
  expect(head).toHaveTextContent("Cách mức cắt lỗ 1.300 đồng (6,0%). Nếu đóng cửa ở mức đó, lỗ 1.108.047.");
});

test.each([["last", "giá quét cuối phiên"], ["close", "giá đóng cửa"]] as const)(
  "a %s price of another day is named and dated", async (kind, label) => {
    await open({ ...DATA, today: null, tile: { ...TILE, kind, as_of: "2026-11-05" } });
    expect(document.querySelector(".detail-head")).toHaveTextContent(`${label} 05/11`);
  });

test("the code strip is hidden when the overview cannot be read", async () => {
  await open(DATA, new Error("/api/overview: 500"));
  expect(screen.queryByRole("navigation", { name: "Chọn mã" })).toBeNull();
});

test("one and three months only move the view; no minute frame", async () => {
  const candles = Array.from({ length: 80 }, (_, i) => ({
    t: new Date(Date.UTC(2026, 7, 1 + i)).toISOString().slice(0, 10), o: 1, h: 2, l: 1, c: 2, v: 10 }));
  await open({ ...DATA, candles, today: null });
  expect(screen.queryByText("1 phút")).toBeNull();
  const last = () => timeScale.setVisibleLogicalRange.mock.calls.at(-1)![0];
  expect(button("3 tháng")).toHaveAttribute("aria-pressed", "true");
  expect(last()).toEqual({ from: 19.5, to: 79.5 });
  fireEvent.click(button("1 tháng"));
  expect(last()).toEqual({ from: 57.5, to: 79.5 });
  const calls = timeScale.setVisibleLogicalRange.mock.calls.length;
  await push({ today: chartData.today, alerts: [], tile: { ...TILE, stop: 20000 } });
  expect(timeScale.setVisibleLogicalRange.mock.calls.length).toBe(calls);
  expect(mockChart.remove).not.toHaveBeenCalled();
});

test("volume is its own histogram in the lowest fifth; today's missing volume draws nothing", async () => {
  await open({ ...DATA, today: { ...chartData.today!, candle: { ...chartData.today!.candle!, v: 0 } } });
  expect(mockChart.addSeries).toHaveBeenCalledWith("Histogram", expect.objectContaining({ priceScaleId: "volume" }));
  expect(priceScale.applyOptions).toHaveBeenCalledWith({ scaleMargins: { top: 0.8, bottom: 0 } });
  expect(mockVolume.setData.mock.calls[0][0].map((b: { time: string }) => b.time)).toEqual(["2026-11-05"]);
});

test("the readout steps through the sessions and follows the crosshair", async () => {
  await open();
  expect(readout()).toHaveTextContent("06/11");
  expect(readout()).toHaveTextContent("Mở 21.950 Cao 22.000 Thấp 21.600 Giá 21.650 −1,37% KL 18.500.000");
  expect(button("Phiên sau")).toBeDisabled();
  fireEvent.click(button("Phiên trước"));
  expect(readout()).toHaveTextContent("05/11 Mở 21.900 Cao 22.050 Thấp 21.800 Đóng 21.950 — KL 15.000.000");
  expect(button("Phiên trước")).toBeDisabled();
  expect(mockChart.setCrosshairPosition).toHaveBeenCalledWith(21950, "2026-11-05", mockSeries);
  const moved = mockChart.subscribeCrosshairMove.mock.calls[0][0];
  act(() => moved({ time: "2026-11-06", sourceEvent: {} }));
  expect(readout()).toHaveTextContent("06/11");
});

test("today's candle is a close only when the tile says so; no volume yet is a dash", async () => {
  await open({ ...DATA, tile: { ...TILE, kind: "close", as_of: "2026-11-06" },
    today: { ...chartData.today!, candle: { ...chartData.today!.candle!, v: 0 } } });
  expect(readout()).toHaveTextContent("Đóng 21.650 −1,37% KL —");
});

test("an old database says so, with the way to collect", async () => {
  await open({ ...DATA, day: "2026-11-20", today: null });
  expect(screen.getByText("Dữ liệu đến 06/11. Chỉ có 2 phiên dữ liệu.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Tới Thu thập dữ liệu" })).toHaveAttribute("href", "#/control?section=run");
});

test("the price lines are the levels, and follow the tile without rebuilding the chart", async () => {
  await open();
  expect(lines().map((l) => [l.title, l.price])).toEqual(
    [["Cắt lỗ", 20350], ["Chốt lời", 24000], ["Giá vốn", 22909], ["Vùng mua", 21600], ["Vùng mua", 22000]]);
  mockSeries.createPriceLine.mockClear();
  await push({ today: chartData.today, alerts: DATA.alerts, tile: { ...TILE, stop: 21000 } });
  expect(mockSeries.removePriceLine).toHaveBeenCalledTimes(5);
  expect(lines()[0]).toMatchObject({ title: "Cắt lỗ", price: 21000 });
  expect(mockChart.remove).not.toHaveBeenCalled();
});

test("the right column: levels, holding, plan and today's alerts", async () => {
  await open();
  expect(kv("Các mức giá", "Cắt lỗ")).toBe("20.350 −6,00%");
  expect(kv("Đang giữ", "Số lượng")).toBe("433");
  expect(kv("Đang giữ", "Bán được")).toBe("400");
  expect(kv("Đang giữ", "Đang về")).toBe("33");
  expect(kv("Đang giữ", "Giá vốn")).toBe("22.909");
  expect(kv("Đang giữ", "Lãi/lỗ")).toBe("−545.147 (−5,50%)");
  expect(kv("Đang giữ", "Hôm nay")).toBe("−129.900");
  expect(kv("Đang giữ", "Tỷ trọng")).toBe("84,7%");
  expect(kv("Đang giữ", "Nếu đóng cửa ở cắt lỗ")).toBe("−1.108.047");
  expect(kv("Kế hoạch", "Hành động")).toBe("giữ");
  expect(kv("Kế hoạch", "Vùng mua")).toBe("21.600–22.000");
  expect(kv("Kế hoạch", "Tỷ trọng mục tiêu")).toBe("4,3%");
  expect(kv("Kế hoạch", "Cắt lỗ")).toBe("20.350");
  expect(box("Kế hoạch")).toHaveTextContent("Ngân hàng tốt");
  expect(box("Cảnh báo hôm nay")).toHaveTextContent("gần cắt lỗ");
  expect(box("Cảnh báo hôm nay")).toHaveTextContent("biến động · đã qua");
});

test("figures of an older account record say so", async () => {
  await open(DATA, { ...OVERVIEW,
    account: { ...overview.account, source: "close", as_of: "2026-11-05", ref_as_of: "2026-11-04" } });
  expect(box("Đang giữ")).toHaveTextContent("Số của 05/11");
  expect(kv("Đang giữ", "Phiên 05/11")).toBe("−129.900");
});

test("the orders: real and paper apart, newest first, with the notes", async () => {
  await open();
  const rows = () => within(box("Lệnh")).queryAllByRole("row").slice(1).map((r) => r.textContent);
  expect(rows()).toEqual(["06/1111:00Giả lậpMua5021.750", "06/1110:30Khớp thậtMua10021.800"]);
  fireEvent.click(button("Khớp thật"));
  expect(rows()).toEqual(["06/1110:30Khớp thậtMua10021.800"]);
  fireEvent.click(button("Giả lập"));
  expect(rows()).toEqual(["06/1111:00Giả lậpMua5021.750"]);
  expect(screen.getByText("Lệnh thật chỉ gồm lệnh hệ thống đã ghi lại.")).toBeInTheDocument();
  expect(screen.getByText("Mũi tên màu: khớp thật. Mũi tên xám: giả lập.")).toBeInTheDocument();
});

test("each header of the orders is aligned as its cells", async () => {
  await open();
  const [head, first] = within(box("Lệnh")).getAllByRole("row");
  const right = (row: HTMLElement) => [...row.children].map((c) => c.classList.contains("num"));
  expect(right(head)).toEqual(right(first));
  expect(right(head)).toEqual([false, true, false, false, true, true]);
  const css: string = readFileSync(`${__dirname}/styles.css`, "utf8");
  expect(css).toMatch(/\.detail th \{[^}]*text-align: left/);
  expect(css).toMatch(/\.detail th\.num \{[^}]*text-align: right/);
});

const closeAccount = { ...overview.account, source: "close" as const, as_of: "2026-11-05", ref_as_of: "2026-11-04" };

test("the account's day follows the overview events, not the first read", async () => {
  await open(DATA, { ...OVERVIEW, account: closeAccount });
  expect(kv("Đang giữ", "Phiên 05/11")).toBe("−129.900");
  await send("overview", { ...OVERVIEW, account: { ...overview.account, source: "live", as_of: "2026-11-06T13:14" } });
  expect(kv("Đang giữ", "Hôm nay")).toBe("−129.900");
  expect(box("Đang giữ")).not.toHaveTextContent("Số của");
});

test("without an overview the account's day is never called today", async () => {
  await open(DATA, new Error("/api/overview: 500"));
  expect(box("Đang giữ")).not.toHaveTextContent("Hôm nay");
  expect(kv("Đang giữ", "Lãi/lỗ ngày")).toBe("−129.900");
  expect(box("Đang giữ")).toHaveTextContent("Không đọc được ngày của số tài khoản.");
});

test("a listing not held shows one change in the head and under the chart", async () => {
  await open({ ...DATA, held: false, tile: { ...TILE, held: false, ref: null } });
  expect(document.querySelector(".detail-head")).toHaveTextContent("−300 (−1,37%)");
  expect(readout()).toHaveTextContent("−1,37%");
});

test("with no reference the head shows no change at all", async () => {
  await open({ ...DATA, today: null, candles: [DATA.candles[1]], tile: { ...TILE, ref: null } });
  expect(document.querySelector(".detail-price")).not.toHaveTextContent("—");
  expect(document.querySelector(".detail-price")).not.toHaveTextContent("%");
});

test("a session after a hole in the history has no percentage", async () => {
  const bar = (t: string, c: number) => ({ t, o: c, h: c, l: c, c, v: 10 });
  await open({ ...DATA, today: null, candles: [bar("2026-10-01", 100), bar("2026-11-04", 110), bar("2026-11-05", 121)],
    tile: { ...TILE, ref: null, as_of: "2026-11-05" } });
  expect(readout()).toHaveTextContent("+10,00%");
  fireEvent.click(button("Phiên trước"));
  expect(readout()).toHaveTextContent("Đóng 110 — KL 10");
});

test("a new day in an event reads the chart again, and again until it is read", async () => {
  await open();
  const { getChart } = await import("./api");
  vi.mocked(getChart).mockRejectedValueOnce(new Error("/api/chart/TCB?tf=day: 500"))
    .mockResolvedValue({ ...DATA, day: "2026-11-09", candles: [...DATA.candles] });
  const event = { day: "2026-11-09", now: "2026-11-09T09:00:00+07:00", today: null, alerts: [], tile: TILE };
  await push(event);
  expect(getChart).toHaveBeenCalledTimes(2);
  await push(event);
  expect(getChart).toHaveBeenCalledTimes(3);
  await push(event);
  expect(getChart).toHaveBeenCalledTimes(3);
});

test("stepping out of the visible range scrolls to the session", async () => {
  await open();
  timeScale.getVisibleLogicalRange.mockReturnValue({ from: 0.5, to: 1.5 });
  timeScale.setVisibleLogicalRange.mockClear();
  fireEvent.click(button("Phiên trước"));
  expect(timeScale.setVisibleLogicalRange).toHaveBeenCalledWith({ from: -0.5, to: 0.5 });
  timeScale.getVisibleLogicalRange.mockReturnValue({ from: -0.5, to: 0.5 });
  fireEvent.click(button("Phiên sau"));
  expect(timeScale.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: 0.5, to: 1.5 });
  timeScale.getVisibleLogicalRange.mockReturnValue({ from: -0.5, to: 1.5 });
  timeScale.setVisibleLogicalRange.mockClear();
  fireEvent.click(button("Phiên trước"));
  expect(timeScale.setVisibleLogicalRange).not.toHaveBeenCalled();
  timeScale.getVisibleLogicalRange.mockReturnValue(null);
});

test("a step past the edge moves exactly one session, whatever the scroll makes the library report", async () => {
  const day = (n: number) => `2026-11-0${n}`;
  await open({ ...DATA, today: null, candles: [2, 3, 4, 5, 6].map((n) => ({ t: day(n), o: n, h: n, l: n, c: n, v: 1 })) });
  const moved = mockChart.subscribeCrosshairMove.mock.calls[0][0];
  const frames: FrameRequestCallback[] = [];
  vi.stubGlobal("requestAnimationFrame", (f: FrameRequestCallback) => frames.push(f));
  timeScale.getVisibleLogicalRange.mockReturnValue({ from: 3.5, to: 4.5 });   // only the last session is in view
  fireEvent.click(button("Phiên trước"));
  // the crosshair must wait for the frame that applies the new range: before it, a time has the old place
  expect(mockChart.setCrosshairPosition).not.toHaveBeenCalled();
  act(() => moved({ time: day(4) }));     // the library's own event, with no pointer behind it
  act(() => frames.forEach((f) => f(0)));
  expect(mockChart.setCrosshairPosition).toHaveBeenCalledWith(5, day(5), mockSeries);
  expect(readout()).toHaveTextContent("05/11");
  timeScale.getVisibleLogicalRange.mockReturnValue(null);
});

test("grid and scales are drawn in --line, and a theme switch repaints without moving the view", async () => {
  const root = document.documentElement;
  root.style.setProperty("--line", "#111111");
  root.style.setProperty("--muted", "#222222");
  await open();
  const painted = () => Object.assign({}, ...mockChart.applyOptions.mock.calls.map((c) => c[0]));
  expect(painted().grid).toEqual({ vertLines: { color: "#111111" }, horzLines: { color: "#111111" } });
  expect(painted().rightPriceScale).toEqual({ borderColor: "#111111" });
  expect(painted().timeScale).toEqual({ borderColor: "#111111" });
  root.style.setProperty("--line", "#eeeeee");
  root.style.setProperty("--muted", "#dddddd");
  const moves = timeScale.setVisibleLogicalRange.mock.calls.length;
  markers.setMarkers.mockClear();
  mockSeries.createPriceLine.mockClear();
  await act(async () => root.setAttribute("data-theme", "light"));
  expect(painted().grid.horzLines).toEqual({ color: "#eeeeee" });
  expect(markers.setMarkers.mock.calls.at(-1)![0].map((m: { color: string }) => m.color)).toContain("#dddddd");
  expect(lines()).toHaveLength(5);
  expect(timeScale.setVisibleLogicalRange.mock.calls.length).toBe(moves);
  expect(mockChart.remove).not.toHaveBeenCalled();
  root.removeAttribute("data-theme");
  root.removeAttribute("style");
});

test("the axes speak Vietnamese: whole prices and day/month, never an English month", async () => {
  await open();
  const { createChart } = await import("lightweight-charts");
  const options = vi.mocked(createChart).mock.calls.at(-1)![1] as any;
  expect(options.localization.priceFormatter(76000)).toBe("76.000");
  expect(options.localization.timeFormatter("2026-12-01")).toBe("01/12/2026");
  const tick = options.timeScale.tickMarkFormatter;
  expect(tick("2026-12-01", 2)).toBe("01/12");
  expect(tick({ year: 2026, month: 12, day: 1 }, 1)).toBe("Th12");
  expect(tick("2027-01-04", 0)).toBe("2027");
});

test("the time in the sentence is the server's, not this computer's", async () => {
  const stopped = { ...TILE, price: 20300 };
  const alerts = [{ at: "14:30", level: "action" as const, symbol: "TCB", kind: "stop", message: "dưới cắt lỗ", active: true }];
  await open({ ...DATA, now: "2026-11-06T14:33:00+07:00", tile: stopped, alerts });
  expect(document.querySelector(".why")).toHaveTextContent("Đang là phiên ATC, tới 14:45.");
  await push({ now: "2026-11-06T14:50:00+07:00", today: chartData.today, alerts, tile: stopped });
  expect(document.querySelector(".why")).toHaveTextContent("Chờ giá đóng cửa.");
});

test("a chart event updates the price, the sentence and the alerts together", async () => {
  await open();
  await push({ today: chartData.today, alerts: [], tile: { ...TILE, price: 20300 } });
  const head = document.querySelector(".detail-head")!;
  expect(head).toHaveTextContent("20.300");
  expect(head).toHaveTextContent("Đang dưới mức cắt lỗ 50 đồng (0,2%).");
  expect(box("Cảnh báo hôm nay")).toHaveTextContent("Không có.");
});

test("a server older than the page: price from the last candle, no sentence, holding or plan", async () => {
  const { tile: _t, day: _d, plan_reason: _r, ...old } = DATA;
  await open(old);
  const head = document.querySelector(".detail-head")!;
  expect(head).toHaveTextContent("21.650");
  expect(head.querySelector(".why")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Đang giữ" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Kế hoạch" })).toBeNull();
});

test("a listing neither held nor in the plan says so, and has no stop or buying zone", async () => {
  await open({ ...DATA, held: false, plan_reason: null, alerts: [], real_trades: [], paper_trades: [],
    levels: { entry_zone: null, stop: null, take_profit: null, cost: null },
    tile: tile({ symbol: "TCB", price: 21650, ref: 21950, action: null, plan_stop: null }) });
  expect(document.querySelector(".detail-head")).toHaveTextContent("Không có trong kế hoạch và chưa nắm giữ.");
  expect(box("Kế hoạch")).toHaveTextContent(/^Kế hoạchKhông có trong kế hoạch\.$/);
  expect(screen.queryByRole("heading", { name: "Đang giữ" })).toBeNull();
  expect([...box("Các mức giá").querySelectorAll(".kv")].map((k) => k.firstElementChild!.textContent)).toEqual(["Giá"]);
  expect(screen.queryByText(/Cắt lỗ|Vùng mua/, { selector: ".kv *" })).toBeNull();
});

test("an unknown listing says which ones can be viewed", async () => {
  const { getChart } = await import("./api");
  await mocks();
  vi.mocked(getChart).mockRejectedValue(new Error("/api/chart/XYZ?tf=day: 404"));
  render(<Chart symbol="XYZ" back={BACK} />);
  expect(await screen.findByText("Chưa có dữ liệu cho mã XYZ. Chỉ xem được mã trong kế hoạch, đang giữ hoặc đã thu thập giá.")).toBeInTheDocument();
  expect(screen.queryByText(/Lỗi tải biểu đồ/)).toBeNull();
});

test("without numbers the heading keeps the gap the price line has", async () => {
  const { getChart } = await import("./api");
  await mocks();
  vi.mocked(getChart).mockRejectedValue(new Error("/api/chart/XYZ?tf=day: 404"));
  const sheet = document.head.appendChild(document.createElement("style"));
  sheet.textContent = readFileSync(`${__dirname}/styles.css`, "utf8").replaceAll("var(--sp-4)", "16px");
  render(<Chart symbol="XYZ" back={BACK} />);
  await screen.findByText(/Chưa có dữ liệu cho mã XYZ/);
  expect(getComputedStyle(screen.getByRole("heading", { level: 1 })).marginTop).toBe("16px");
  sheet.remove();
});

test("another failure keeps the error text", async () => {
  const { getChart } = await import("./api");
  await mocks();
  vi.mocked(getChart).mockRejectedValue(new Error("/api/chart/TCB?tf=day: 500"));
  render(<Chart symbol="TCB" back={BACK} />);
  expect(await screen.findByText("Lỗi tải biểu đồ: /api/chart/TCB?tf=day: 500")).toBeInTheDocument();
});

test("no prices: it says so", async () => {
  await mocks({ ...DATA, candles: [], today: null });
  render(<Chart symbol="TCB" back={BACK} />);
  expect(await screen.findByText("Chưa có dữ liệu giá.")).toBeInTheDocument();
});

describe("t425: the chart under the fast beat", () => {
  const spoken = () => document.querySelector<HTMLElement>(".sr-only[aria-live=polite]")!;
  const moved = (price: number) => ({
    today: { ...chartData.today!, candle: { ...chartData.today!.candle!, c: price } }, tile: { ...TILE, price },
  });
  const fast = (served: number): Overview => ({ ...OVERVIEW, scan: { ...OVERVIEW.scan,
    fast: { running: true, at: "13:14", listings: { served, total: 2 }, indices: { served: 0, total: 2 } } } });
  const head = () => document.querySelector(".detail-head")!;
  const fallback = { ...TILE, served: false, as_of: "2026-11-06 13:12" };

  test("AC-47: a price push is not announced", async () => {
    await open();
    const before = spoken().textContent;
    await push(moved(21700));
    expect(spoken().textContent).toBe(before);
  });

  test("AC-47: moving to another session is announced", async () => {
    await open();
    fireEvent.click(button("Phiên trước"));
    expect(spoken()).toHaveTextContent("05/11");
  });

  test("AC-47: pointing at today after a price push announces the price on screen", async () => {
    await open();
    await push(moved(21700));
    act(() => mockChart.subscribeCrosshairMove.mock.calls[0][0]({ time: "2026-11-06", sourceEvent: {} }));
    expect(readout()).toHaveTextContent("Giá 21.700");
    expect(spoken()).toHaveTextContent("Giá 21.700");
  });

  test("AC-47: pointing at a today candle that arrived by push announces it", async () => {
    await open({ ...DATA, today: null });
    await push(moved(21700));
    act(() => mockChart.subscribeCrosshairMove.mock.calls[0][0]({ time: "2026-11-06", sourceEvent: {} }));
    expect(spoken()).toHaveTextContent("Giá 21.700");
  });

  test("AC-47: the pointer moving within one session does not announce a pushed price", async () => {
    await open();
    const point = () => act(() => mockChart.subscribeCrosshairMove.mock.calls[0][0]({ time: "2026-11-06", sourceEvent: {} }));
    point();
    const before = spoken().textContent;
    await push(moved(21700));
    point();
    expect(spoken().textContent).toBe(before);
  });

  test("UX-18: the code strip takes the new order when a row's alert changes", async () => {
    await open();
    const codes = () => within(screen.getByRole("navigation", { name: "Chọn mã" })).getAllByRole("link").map((a) => a.textContent);
    const alert = { at: "13:15", level: "action" as const, symbol: "HDB", kind: "stop", message: "dưới cắt lỗ", active: true };
    await send("overview", { ...OVERVIEW, tiles: [...OVERVIEW.tiles].reverse(), alerts: [alert] });
    expect(codes()).toEqual(["HDB", "TCB"]);
  });

  test("AC-46: a push keeps the order filter, the focus, the zoom and the picked session", async () => {
    await open();
    fireEvent.click(button("1 tháng"));
    fireEvent.click(button("Phiên trước"));
    fireEvent.click(button("Giả lập"));
    button("Giả lập").focus();
    const zooms = timeScale.setVisibleLogicalRange.mock.calls.length;
    await push(moved(21700));
    expect(button("Giả lập")).toHaveAttribute("aria-pressed", "true");
    expect(button("1 tháng")).toHaveAttribute("aria-pressed", "true");
    expect(button("Giả lập")).toHaveFocus();
    expect(document.querySelector(".readout")).toHaveTextContent("05/11");
    expect(timeScale.setVisibleLogicalRange.mock.calls.length).toBe(zooms);
    expect(mockChart.remove).not.toHaveBeenCalled();
  });

  test("AC-50: a fallback head shows its time while another listing is served", async () => {
    await open({ ...DATA, tile: fallback }, fast(1));
    expect(head()).toHaveTextContent("giá lúc 13:12");
  });

  test("AC-50: no time in the head when none is served, or this one is", async () => {
    await open({ ...DATA, tile: fallback }, fast(0));
    expect(head()).not.toHaveTextContent("giá lúc");
    cleanup();
    await open({ ...DATA, tile: { ...TILE, served: true } }, fast(1));
    expect(head()).not.toHaveTextContent("giá lúc");
  });

  test("AC-50: a head priced on an earlier day keeps that day's words, without a time", async () => {
    await open({ ...DATA, tile: { ...fallback, as_of: "2026-11-05 14:59" } }, fast(1));
    expect(head()).not.toHaveTextContent("giá lúc");
    expect(head()).toHaveTextContent("05/11");
  });

  test("AC-53: the line under the chart follows whether the listing is served", async () => {
    await open({ ...DATA, tile: { ...TILE, served: true } });
    expect(screen.getByText("giá cập nhật mỗi 5 giây")).toBeInTheDocument();
    await push({ tile: fallback });
    expect(screen.getByText("giá quét mỗi 2 phút")).toBeInTheDocument();
    expect(screen.queryByText("giá cập nhật mỗi 5 giây")).toBeNull();
  });

  test("AC-53: a listing not said to be served is not claimed to update every 5 seconds", async () => {
    await open();
    expect(screen.queryByText("giá cập nhật mỗi 5 giây")).toBeNull();
  });

  test("AC-53: a server that sends no \"served\" keeps the old words for a scanned candle, in session", async () => {
    await open({ ...DATA, today: { ...chartData.today!, source: "scan" } });
    expect(screen.getByText("giá quét mỗi 2 phút")).toBeInTheDocument();
  });

  test("UX-28: outside the session a record's candle gets no line about the beats", async () => {
    const saturday = "2026-11-07T09:00:00+07:00";
    await open({ ...DATA, now: saturday, tile: { ...TILE, kind: "close", served: false },
      today: { ...chartData.today!, source: "bars" } }, { ...OVERVIEW, now: saturday, phase: "none" });
    expect(screen.queryByText(/giá quét mỗi 2 phút|giá cập nhật mỗi 5 giây/)).toBeNull();
  });

  test("AC-53: at lunch a listing not served still says 2 minutes, whatever the candle's source", async () => {
    const lunch = "2026-11-06T12:00:00+07:00";
    await open({ ...DATA, now: lunch, tile: { ...TILE, served: false }, today: { ...chartData.today!, source: "bars" } },
      { ...OVERVIEW, now: lunch, phase: "open" });
    expect(screen.getByText("giá quét mỗi 2 phút")).toBeInTheDocument();
  });

  test("UX-28: on a day without a session there is no line about the beats", async () => {
    const holiday = "2026-11-06T10:00:00+07:00";
    await open({ ...DATA, now: holiday, tile: { ...TILE, kind: "close", served: false }, today: null },
      { ...OVERVIEW, now: holiday, phase: "none" });
    expect(screen.queryByText(/giá quét mỗi 2 phút|giá cập nhật mỗi 5 giây/)).toBeNull();
  });

  test("UX-15: a new alert's chip in the head is followed by \"Mới\"", async () => {
    await mocks({ ...DATA, alerts: [] }, { ...OVERVIEW, now: "2026-11-06T13:14:00+07:00", alerts: [] });
    render(<NewsProvider><Chart symbol="TCB" back={BACK} /></NewsProvider>);
    await screen.findByRole("heading", { name: "Lệnh" });
    await act(async () => {});
    const alert = { at: "13:14", level: "watch" as const, symbol: "TCB", kind: "near_stop", message: "gần cắt lỗ", active: true };
    await send("overview", { ...OVERVIEW, now: "2026-11-06T13:14:00+07:00", alerts: [alert] });
    await push({ alerts: [alert], tile: TILE });
    expect(head().querySelector(".why")).toHaveTextContent("Mới");
  });

  test("UX-17: a push without a new slow scan keeps the order of the code strip", async () => {
    await open();
    const codes = () => within(screen.getByRole("navigation", { name: "Chọn mã" })).getAllByRole("link").map((a) => a.textContent);
    const before = codes();
    await send("overview", { ...OVERVIEW, tiles: [...OVERVIEW.tiles].reverse() });
    expect(codes()).toEqual(before);
  });
});

test("another listing drops the old chart and its events", async () => {
  const view = await open();
  const first = FakeES.all[0];
  view.rerender(<Chart symbol="HDB" back={BACK} />);
  await waitFor(() => expect(mockChart.remove).toHaveBeenCalled());
  expect(first.close).toHaveBeenCalled();
  view.unmount();
  expect(FakeES.all.every((e) => e.close.mock.calls.length > 0)).toBe(true);
});
