import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { Activity, Alert, ChartData, Overview, Tile } from "./api";
import Chart from "./Chart";
import { chartData, overview, status, tile } from "./fixtures";
import { activityText } from "./tasksModel";
import { TodayView } from "./TodayScreen";
import { groups, headline, reason, rowAlert } from "./today";

vi.mock("lightweight-charts", () => {
  const series = () => ({ setData: vi.fn(), createPriceLine: vi.fn(), removePriceLine: vi.fn(), update: vi.fn(),
    priceScale: () => ({ applyOptions: vi.fn() }), applyOptions: vi.fn() });
  return {
    createChart: () => ({ addSeries: series, remove: vi.fn(), applyOptions: vi.fn(), subscribeCrosshairMove: vi.fn(),
      setCrosshairPosition: vi.fn(), timeScale: () => ({ setVisibleLogicalRange: vi.fn(), getVisibleLogicalRange: () => null }) }),
    createSeriesMarkers: () => ({ setMarkers: vi.fn() }),
    TickMarkType: { Year: 0, Month: 1, DayOfMonth: 2 },
    CandlestickSeries: "Candlestick", HistogramSeries: "Histogram", LineStyle: { Dashed: 2, Dotted: 1 },
  };
});
vi.mock("./api", async (orig) => ({ ...(await orig<typeof import("./api")>()), getChart: vi.fn(), getJSON: vi.fn() }));

afterEach(cleanup);

const a = (kind: string, level: Alert["level"] = "watch", more: Partial<Alert> = {}): Alert =>
  ({ at: "13:14", level, symbol: "TCB", kind, message: `tin ${kind}`, active: true, ...more });
const held = (more: Partial<Tile> = {}) =>
  tile({ symbol: "TCB", held: true, price: 60000, ref: 60000, stop: 55000, shares: 300, ...more });
const data = (alerts: Alert[], more: Partial<Overview> = {}): Overview => ({ ...overview, tiles: [held()], alerts, ...more });
const why = (alerts: Alert[], t: Tile = held(), time = "13:14") => reason(t, rowAlert(t, alerts), false, time, alerts);
const row = () => document.querySelector<HTMLElement>('[data-symbol="TCB"]')!;
const section = () => document.querySelector<HTMLElement>('[data-section="alerts"]')!;

const SELL = "Bên bán đang áp đảo trong 30 phút qua.";
const BID = "Bên mua đang cạn khi giá gần sàn.";
const DISTANCE = "Cách mức cắt lỗ 5.000 đồng (8,3%).";

describe("AC-40: a flow alert alone puts the listing in the top group", () => {
  test.each([["sell_pressure", "bị bán mạnh gần cắt lỗ"], ["bid_dry", "bên mua cạn gần sàn"]])("%s", (kind, words) => {
    const o = data([a(kind)]);
    expect(groups(o)[0]).toMatchObject({ id: "urgent", tiles: [{ symbol: "TCB" }] });
    expect(headline(o).title).toBe(`Cần xem 1 mã: TCB ${words}`);
    render(<TodayView overview={o} status={status} />);
    expect(row()).toHaveClass("alerted");
    expect(row().querySelectorAll(".today-level")).toHaveLength(1);
    expect(row().querySelector(".today-level")).toHaveTextContent("Theo dõi 13:14");
  });

  test("not outside the session", () => {
    const o = data([a("bid_dry")], { phase: "after" });
    expect(groups(o).map((g) => g.id)).not.toContain("urgent");
  });
});

describe("AC-41: foreign selling stays in the list", () => {
  test("usual group, no chip, not counted, listed under Theo dõi with its message", () => {
    const o = data([a("foreign_sell")]);
    expect(groups(o).map((g) => g.id)).not.toContain("urgent");
    expect(headline(o).title).toBe("Chưa có gì cần xem ngay");
    render(<TodayView overview={o} status={status} />);
    expect(row()).not.toHaveClass("alerted");
    expect(row().querySelector(".today-level")).toBeNull();
    expect(row()).not.toHaveTextContent(/khối ngoại|tin foreign_sell/i);
    fireEvent.click(screen.getByRole("button", { name: "Xem 1 cảnh báo hôm nay" }));
    fireEvent.click(screen.getByRole("button", { name: "Theo dõi (1)" }));
    expect(within(section()).getByRole("listitem")).toHaveTextContent("tin foreign_sell");
    expect(section()).not.toHaveTextContent(/foreign_sell(?<!tin foreign_sell)/);
  });
});

describe("AC-42: the stronger alert keeps the row and the headline", () => {
  const stronger = ["stop", "near_stop", "floor", "take_profit", "ceiling", "buy_under_stop"];
  const cases = stronger.flatMap((s) => ["sell_pressure", "bid_dry"].map((f) => [s, f]));
  test.each(cases)("%s before %s, whatever the order or time", (kind, flow) => {
    const t = held({ todo: "buy" });     // buy_under_stop only counts where a buy is due
    const alerts = [a(flow, "watch", { at: "14:00" }), a(kind, "watch", { at: "09:30" })];
    expect(rowAlert(t, alerts)?.kind).toBe(kind);
    expect(rowAlert(t, [...alerts].reverse())?.kind).toBe(kind);
    expect(headline(data(alerts, { tiles: [t] })).title).not.toMatch(/bị bán mạnh|bên mua cạn/);
  });

  test.each(["move", "stop", "near_stop"])("an action %s comes first", (kind) => {
    expect(rowAlert(held(), [a("bid_dry"), a("sell_pressure"), a(kind, "action")])?.kind).toBe(kind);
  });

  test.each(["sell_pressure", "bid_dry"])("%s before a watch move", (flow) => {
    expect(rowAlert(held(), [a("move", "watch", { at: "14:00" }), a(flow, "watch", { at: "09:30" })])?.kind).toBe(flow);
  });

  test.each(["in_zone", "no_quote"])("%s does not tie with the flow alerts", (kind) => {
    const t = held({ todo: "buy" });
    expect(rowAlert(t, [a(kind, "watch", { at: "14:00" }), a("sell_pressure", "watch", { at: "09:30" })])?.kind)
      .toBe("sell_pressure");
  });
});

describe("AC-43: the row's sentences (design 2.2)", () => {
  const once = (text: string) => expect(text.match(/mức cắt lỗ \d/g)).toHaveLength(1);

  test("selling alone", () => {
    expect(why([a("sell_pressure")])).toBe(`${SELL} ${DISTANCE}`);
  });
  test("dried-up buying alone, with the plan's own distance", () => {
    expect(why([a("bid_dry")])).toBe(`${BID} ${DISTANCE}`);
  });
  test("near_stop and selling", () => {
    const t = held({ price: 55300, at_stop: -1200000 });
    expect(why([a("sell_pressure"), a("near_stop")], t))
      .toBe(`Cách mức cắt lỗ 300 đồng (0,5%). Nếu đóng cửa ở mức đó, lỗ 1.200.000. ${SELL}`);
  });
  test("stop and selling", () => {
    const text = why([a("stop"), a("sell_pressure")], held({ price: 54800 }));
    expect(text).toMatch(/^Đang dưới mức cắt lỗ 200 đồng \(0,4%\)\. Chưa phải tín hiệu bán.*14:15\. Bên bán đang áp đảo trong 30 phút qua\.$/);
    once(text);
  });
  test("a pick waiting for tranche 2 with dried-up buying", () => {
    const pick = tile({ symbol: "TCB", held: false, price: 60000, todo: "wait",
      waiting_for: { kind: "tranche", tranche: 2, price: { index: "VNINDEX", level: 1760, direction: "above" } } });
    expect(why([a("bid_dry")], pick)).toBe(`${BID} Chờ đợt 2: VNINDEX đóng cửa từ 1.760 trở lên.`);
    expect(headline(data([a("bid_dry")], { tiles: [pick] })).title).toBe("Cần xem 1 mã: TCB bên mua cạn gần sàn");
  });
  test("floor says the price is at the floor, so buying drying up is shorter", () => {
    expect(why([a("floor"), a("bid_dry")])).toBe(`Giá sát sàn, có thể không bán được. Bên mua đang cạn. ${DISTANCE}`);
  });
  test.each(["move", "floor"])("%s holding the row still gives the distance once, whatever the work is", (kind) => {
    for (const todo of [null, "sell", "trim", "buy", "wait"] as const) {
      const text = why([a(kind, "action"), a("sell_pressure")], held({ todo, action: "hold" }));
      expect(text).toContain(`${SELL} ${DISTANCE}`);
      once(text);
    }
  });
  test("an action move with both flow alerts", () => {
    expect(why([a("move", "action"), a("sell_pressure"), a("bid_dry")], held({ price: 60000, ref: 64000 })))
      .toBe(`Biến động −6,2% trong ngày. Cần tìm nguyên nhân. ${BID} ${SELL} ${DISTANCE}`);
  });
  test("without a price or a stop the selling sentence stands without a distance", () => {
    expect(why([a("sell_pressure")], held({ stop: null }))).toBe(`${SELL} Chưa có mức cắt lỗ.`);
  });
  test("foreign selling adds nothing to the row", () => {
    expect(why([a("foreign_sell")])).toBe(why([]));
  });
  test("an alert no longer raised or of another listing adds nothing", () => {
    expect(why([a("sell_pressure", "watch", { active: false }), a("bid_dry", "watch", { symbol: "ACB" })]))
      .toBe(why([]));
  });
});

describe("AC-44: the missing-data line", () => {
  const LINE = "Thiếu số liệu: chưa xét được bên mua gần sàn của SSI.";
  const line = () => within(section()).queryByText(LINE);

  test("without any alert it follows the empty sentence", () => {
    render(<TodayView overview={data([], { flow_missing: LINE })} status={status} />);
    expect(within(section()).getByText("Chưa có cảnh báo hôm nay.").nextElementSibling).toBe(line());
    expect(line()).toHaveClass("muted");
    expect(line()!.tagName).toBe("P");
  });
  test("stays in place when the list opens and changes no count", () => {
    render(<TodayView overview={data([a("sell_pressure")], { flow_missing: LINE })} status={status} />);
    const button = screen.getByRole("button", { name: "Xem 1 cảnh báo hôm nay" });
    expect(button.nextElementSibling).toBe(line());
    fireEvent.click(button);
    expect(button.nextElementSibling).toBe(line());
    expect(screen.getByRole("button", { name: "Theo dõi (1)" })).toBeInTheDocument();
    expect(line()!.querySelector("*")).toBeNull();
  });
  test.each(["before", "after", "none"] as const)("not %s the session", (phase) => {
    render(<TodayView overview={data([], { phase, flow_missing: LINE })} status={status} />);
    expect(line()).toBeNull();
  });
  test.each([undefined, null, ""])("%o leaves no empty paragraph", (flow_missing) => {
    render(<TodayView overview={data([], { flow_missing })} status={status} />);
    expect(section().querySelectorAll("p")).toHaveLength(1);
  });
});

describe("AC-45: messages, never kind names", () => {
  const MESSAGES = {
    sell_pressure: "bán chủ động chiếm 71.2% trong 30 phút giao dịch gần nhất (khớp 8.4 tỷ đồng); giá 59,900, mức cắt lỗ 58,900.",
    bid_dry: "không còn lệnh mua ở ba giá tốt nhất, bên bán đang chờ 11.0 tỷ đồng; giá 79,500, giá sàn 78,400.",
    foreign_sell: "khối ngoại bán ròng 42.5 tỷ đồng từ đầu phiên, bằng 18.3% khối lượng khớp.",
  };
  const ALERTS = Object.entries(MESSAGES).map(([kind, message]) => a(kind, "watch", { message }));
  const RAW = /sell_pressure|bid_dry|foreign_sell/;

  test("the alert list", () => {
    render(<TodayView overview={data(ALERTS)} status={status} />);
    fireEvent.click(screen.getByRole("button", { name: "Xem 3 cảnh báo hôm nay" }));
    for (const message of Object.values(MESSAGES)) expect(section()).toHaveTextContent(message);
    expect(document.body.textContent).not.toMatch(RAW);
  });

  test("the chart screen, with the row's chip and sentence", async () => {
    const api = await import("./api");
    // the chart's alerts come without a symbol, as the server sends them
    const chart = { ...chartData, day: "2026-11-06", now: "2026-11-06T13:14:00+07:00", tile: held(),
      alerts: ALERTS.map(({ symbol: _, ...rest }) => rest) } as unknown as ChartData;
    vi.mocked(api.getChart).mockResolvedValue(chart);
    vi.mocked(api.getJSON).mockResolvedValue(data(ALERTS) as never);
    render(<Chart symbol="TCB" back={{ href: "#/", label: "Hôm nay" }} />);
    await screen.findByRole("heading", { name: "Lệnh" });
    await act(async () => {});
    const box = document.querySelector<HTMLElement>(".why")!;
    expect(box.querySelector("p")).toHaveTextContent(`${BID} ${SELL} ${DISTANCE}`);
    expect(box.querySelectorAll(".today-level")).toHaveLength(1);
    const today = screen.getByRole("heading", { name: "Cảnh báo hôm nay" }).closest("section")!;
    for (const message of Object.values(MESSAGES)) expect(today).toHaveTextContent(message);
    expect(document.body.textContent).not.toMatch(RAW);
  });

  test.each(Object.entries(MESSAGES))("the system screen's activity: %s", (kind, message) => {
    const item = { kind: "alert", at: "13:14", alert: a(kind, "watch", { message }) } as unknown as Activity;
    expect(activityText(item)).toBe(`Cảnh báo TCB: ${message}`);
  });
});
