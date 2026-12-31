import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { Alert, Overview, Status, Tile } from "./api";
import { overview, status, tile } from "./fixtures";
import CopyCommand from "./CopyCommand";
import Today, { TodayView } from "./TodayScreen";
import { NewsProvider, useNews } from "./news";
import { NewMark } from "./TodayScreen";

let lost = false;
const refresh = vi.fn();
vi.mock("./status", () => ({ useStatus: () => ({ status, lost, lastOk: null, refresh }) }));

let mockState: { data: Overview | null; error: string | null } = { data: null, error: null };
vi.mock("./api", async () => ({ ...(await vi.importActual<typeof import("./api")>("./api")), useOverview: () => mockState }));

const scroll = vi.fn();
const fetched = vi.fn();
const posts = () => fetched.mock.calls.filter((c) => c[1]?.method === "POST").map((c) => c[0]);
const answer = (code: number) => () =>
  Promise.resolve({ ok: code < 300, status: code, json: () => Promise.resolve({}) } as Response);

beforeEach(() => {
  lost = false;
  window.location.hash = "#/";
  Element.prototype.scrollIntoView = scroll;
  scroll.mockClear();
  refresh.mockClear();
  fetched.mockReset().mockImplementation(answer(200));
  vi.stubGlobal("fetch", fetched);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const held = (symbol: string, more: Partial<Tile> = {}) => tile({
  symbol, held: true, price: 60000, ref: 59000, stop: 55000, cost: 58000, weight: 0.1, shares: 300,
  day: 433000, unrealized: 866000, unrealized_pct: 0.034, ...more,
});
const TILES = [
  held("TCB", { weight: 0.6, day: -12345678, unrealized: -23456789 }),
  held("VCB", { todo: "sell" }),
  tile({ symbol: "ACB", todo: "buy" }),
  tile({ symbol: "MWG" }),
];
const ALERTS: Alert[] = [
  { at: "13:14", level: "action", symbol: "VCB", kind: "stop", message: "dưới cắt lỗ", active: true },
  { at: "11:00", level: "watch", symbol: "TCB", kind: "near_stop", message: "gần cắt lỗ", active: false },
  { at: "10:49", level: "info", symbol: "ACB", kind: "in_zone", message: "trong vùng mua", active: true },
  { at: "10:00", level: "action", symbol: "VNINDEX", kind: "fall", message: "giảm 3%", active: false },
];
const data = (over: Partial<Overview> = {}): Overview => ({ ...overview, tiles: TILES, alerts: ALERTS, ...over });
/** The session is over and no close is written yet. */
const after = (over: Partial<Overview> = {}) => data({ phase: "after", price: { kind: "last", at: "14:45" }, ...over });
const run = (command: string, state: "running" | "done" = "running", report: string | null = null) =>
  ({ status: state, command, started_at: null, finished_at: null, error: null, report });

const show = (o: Overview = data(), s: Status | null = status) => render(<TodayView overview={o} status={s} />);
const section = (name: string) => document.querySelector<HTMLElement>(`[data-section="${name}"]`)!;
const row = (symbol: string) => document.querySelector<HTMLElement>(`[data-symbol="${symbol}"]`)!;
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const NewsMarkHarness = ({ values }: { values: Overview[] }) => {
  const news = useNews();
  const [i, setI] = useState(0);
  return <><button onClick={() => { news.take(values[i]); setI(Math.min(i + 1, values.length - 1)); }}>nhận dữ liệu</button><NewMark symbol="VCB" alert={values[i].alerts[0] ?? null} /></>;
};

/** The exact string: it is also the start of the re-rank signals' link name. */
const RANK = "Mở Chạy lệnh để xếp hạng";
/** A plain link to the commands: not the primary button, no terminal command, and focus or a press sends nothing. */
const linksToRanking = (block: HTMLElement) => {
  const link = within(block).getByRole("link", { name: RANK });
  expect(link.tagName).toBe("A");
  expect(link).toHaveAttribute("href", "#/control?section=run");
  expect(link).toHaveClass("btn");
  expect(link).not.toHaveClass("primary");
  for (const name of ["role", "aria-label", "aria-disabled", "title"]) expect(link).not.toHaveAttribute(name);
  expect(block).not.toHaveTextContent("terminal");
  expect(block).not.toHaveTextContent("tradingagents rank");
  expect(block.querySelector(".command")).toBeNull();
  expect(within(block).queryByRole("button", { name: "Chép" })).toBeNull();
  link.focus();
  expect(link).toHaveFocus();
  fireEvent.click(link);
  expect(posts()).toEqual([]);
  expect(screen.queryByRole("button", { name: "Để sau" })).toBeNull();
  return link;
};

describe("layout", () => {
  test("the headline is the h1, the groups are h2s, and the sections are named", () => {
    show(data({ tiles: [...TILES, tile({ symbol: "GAS", todo: "buy" })] }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("VCB dưới cắt lỗ");
    const holdings = within(section("holdings"));
    expect(holdings.getAllByRole("heading", { level: 2 }).map((h) => h.textContent))
      .toEqual(["Cần xem bây giờ", "Kế hoạch còn mở", "Chỉ giữ", "Theo dõi"]);
    for (const s of ["alerts", "market", "plan"]) expect(section(s)).not.toBeNull();
    expect(screen.getByText("Mọi thước cùng tỷ lệ. Cắt lỗ tính theo giá đóng cửa.")).toBeInTheDocument();
    expect(screen.queryByText("Tổng kết")).toBeNull();
  });

  test("a row: the code is a link, then holding, alert, why, ruler, day and result", () => {
    show();
    const tcb = within(row("TCB"));
    expect(tcb.getByRole("link", { name: "TCB" })).toHaveAttribute("href", "#/chart/TCB");
    expect(row("TCB")).toHaveTextContent("300 cp · 60,0%");
    expect(tcb.getByRole("img")).toHaveAccessibleName(/^Giá 60\.000, cắt lỗ 55\.000/);
    expect(row("TCB")).toHaveTextContent("+1,69%");
    expect(row("TCB")).toHaveTextContent("−12.345.678");
    expect(row("TCB")).toHaveTextContent("−23.456.789");
    expect(row("VCB")).toHaveTextContent("Hành động 13:14");
    expect(row("VCB")).toHaveTextContent("Cần bán. Kế hoạch ghi giữ.");
    expect(row("MWG")).toHaveTextContent("Chưa nắm giữ");
  });

  test("fallback prices show their read time only while another listing or index is served", () => {
    const fallback = tile({ symbol: "OLD", as_of: "2026-11-06 12:41", served: false });
    const served = tile({ symbol: "NEW", served: true });
    show(data({ tiles: [fallback, served], scan: { ...data().scan, fast: {
      running: true, at: "13:14", listings: { served: 1, total: 2 }, indices: { served: 0, total: 2 },
    } } }));
    expect(row("OLD")).toHaveTextContent("giá lúc 12:41");
    expect(row("NEW")).not.toHaveTextContent("giá lúc");
  });

  test("a new row has the accessible new mark", () => {
    const before = data({ alerts: [] });
    const after = data({ alerts: [{ ...ALERTS[0], symbol: "VCB", kind: "stop", level: "action" }] });
    render(<NewsProvider><NewsMarkHarness values={[before, after]} /></NewsProvider>);
    fireEvent.click(screen.getByRole("button", { name: "nhận dữ liệu" }));
    fireEvent.click(screen.getByRole("button", { name: "nhận dữ liệu" }));
    expect(screen.getByText("Mới")).toBeInTheDocument();
  });

  const fast = (served: number) => ({
    running: true, at: "13:14", listings: { served, total: 2 }, indices: { served: 0, total: 2 },
  });

  test("with nothing served, no row and no index shows a read time", () => {
    const indices = { VN30: { ...overview.indices.VN30, served: false } };
    show(data({ tiles: [tile({ symbol: "OLD", as_of: "2026-11-06 12:41", served: false })], indices,
      scan: { ...data().scan, fast: fast(0) } }));
    expect(document.body).not.toHaveTextContent("giá lúc");
    expect(section("market")).not.toHaveTextContent("(lúc");
  });

  test("a fallback index shows its time after its name while something is served", () => {
    const indices = { VN30: { ...overview.indices.VN30, served: false, as_of: "2026-11-06 12:41" } };
    show(data({ indices, scan: { ...data().scan, fast: fast(1) } }));
    expect(section("market")).toHaveTextContent("VN30 (lúc 12:41)");
  });

  test("a push keeps the alert list open and its filter", () => {
    const view = show();
    fireEvent.click(button("Xem 4 cảnh báo hôm nay"));
    fireEvent.click(button(/^Hành động \(/));
    view.rerender(<TodayView overview={data({ tiles: TILES.map((t) => ({ ...t, price: 61000 })) })} status={status} />);
    expect(button("Ẩn cảnh báo")).toHaveAttribute("aria-expanded", "true");
    expect(button(/^Hành động \(/)).toHaveAttribute("aria-pressed", "true");
  });

  const order = () => Array.from(document.querySelectorAll<HTMLElement>("[data-symbol]"), (r) => r.dataset.symbol);
  const pair = (a: number, b: number) => data({ alerts: [], tiles: [held("AAA", { weight: a }), held("BBB", { weight: b })] });

  test("a price tick that changes the weights does not reorder the rows", () => {
    const view = show(pair(0.6, 0.4));
    view.rerender(<TodayView overview={pair(0.4, 0.6)} status={status} />);
    expect(order()).toEqual(["AAA", "BBB"]);
  });

  test("a price tick does not reorder the names in the headline", () => {
    const alerted = (a: number, b: number) => ({ ...pair(a, b), alerts: ["AAA", "BBB"].map((symbol) => ({ ...ALERTS[0], symbol })) });
    const view = show(alerted(0.6, 0.4));
    view.rerender(<TodayView overview={alerted(0.4, 0.6)} status={status} />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("AAA, BBB dưới cắt lỗ");
  });

  test("the focused listing link keeps the focus when its row changes group", () => {
    const view = show(data({ alerts: [] }));
    within(row("MWG")).getByRole("link", { name: "MWG" }).focus();
    view.rerender(<TodayView overview={data({ alerts: [{ ...ALERTS[0], symbol: "MWG" }] })} status={status} />);
    expect(within(row("MWG")).getByRole("link", { name: "MWG" })).toHaveFocus();
  });

  test("a push does not take the focus back to a row link the person has left", () => {
    const view = show();
    within(row("MWG")).getByRole("link", { name: "MWG" }).focus();
    view.rerender(<TodayView overview={data()} status={status} />);
    const toggle = button("Xem 4 cảnh báo hôm nay");
    toggle.focus();
    view.rerender(<TodayView overview={data({ tiles: TILES.map((t) => ({ ...t, price: 61000 })) })} status={status} />);
    expect(toggle).toHaveFocus();
  });

  test("pressing a control after a row link had the focus leaves the focus on the control", () => {
    const view = show();
    within(row("MWG")).getByRole("link", { name: "MWG" }).focus();
    view.rerender(<TodayView overview={data()} status={status} />);
    const toggle = button("Xem 4 cảnh báo hôm nay");
    toggle.focus();
    fireEvent.click(toggle);
    expect(toggle).toHaveFocus();
  });

  test("a group's button keeps the focus through later pushes after a link moved into its closed group", () => {
    const calm = [held("TCB"), held("VCB", { todo: "sell" })];
    const moved = () => data({ alerts: [], tiles: [held("TCB"), held("VCB")] });
    const view = show(data({ alerts: [], tiles: calm }));
    fireEvent.click(button("Thu gọn"));
    within(row("VCB")).getByRole("link", { name: "VCB" }).focus();
    view.rerender(<TodayView overview={moved()} status={status} />);
    fireEvent.click(button("Mở ra"));
    view.rerender(<TodayView overview={moved()} status={status} />);
    expect(button("Thu gọn")).toHaveFocus();
  });

  test("a new alert does not change which alert the focused link in the list belongs to", () => {
    const view = show(data({ alerts: [ALERTS[1]] }));
    fireEvent.click(button("Xem 1 cảnh báo hôm nay"));
    const link = within(section("alerts")).getByRole("link", { name: ALERTS[1].symbol });
    link.focus();
    view.rerender(<TodayView overview={data({ alerts: [ALERTS[0], ALERTS[1]] })} status={status} />);
    expect(link).toHaveFocus();
    expect(link).toHaveTextContent(ALERTS[1].symbol);
  });

  test("a row a deep link focused keeps the focus when it changes group", () => {
    const view = show(data({ alerts: [] }));
    row("MWG").tabIndex = -1;
    row("MWG").focus();
    view.rerender(<TodayView overview={data({ alerts: [{ ...ALERTS[0], symbol: "MWG" }] })} status={status} />);
    expect(row("MWG")).toHaveFocus();
  });

  test("the focus returns without scrolling", () => {
    const view = show(data({ alerts: [] }));
    within(row("MWG")).getByRole("link", { name: "MWG" }).focus();
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    view.rerender(<TodayView overview={data({ alerts: [{ ...ALERTS[0], symbol: "MWG" }] })} status={status} />);
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    focus.mockRestore();
  });

  test("a focused link moving into a closed group gives the focus to that group's button", () => {
    const calm = [held("TCB"), held("VCB", { todo: "sell" })];
    const view = show(data({ alerts: [], tiles: calm }));
    fireEvent.click(button("Thu gọn"));
    within(row("VCB")).getByRole("link", { name: "VCB" }).focus();
    view.rerender(<TodayView overview={data({ alerts: [], tiles: [held("TCB"), held("VCB")] })} status={status} />);
    expect(button("Mở ra")).toHaveFocus();
  });

  test("a row whose alert is new has the new style and the chip after the level; the old one does not", () => {
    mockState = { data: data({ alerts: [] }), error: null };
    const view = render(<NewsProvider><Today /></NewsProvider>);
    expect(screen.queryByText("Mới")).toBeNull();
    mockState = { data: data({ now: "2026-11-06T13:15:00+07:00", alerts: [ALERTS[0]] }), error: null };
    view.rerender(<NewsProvider><Today /></NewsProvider>);
    expect(row("VCB")).toHaveClass("new", "alerted");
    expect(within(row("VCB")).getByText("Mới")).toHaveClass("today-new");
    expect(row("TCB")).not.toHaveClass("new");
  });

  const later = (minute: number, alerts: Alert[]) =>
    data({ now: `2026-11-06T13:${minute}:00+07:00`, alerts });
  const page = () => <NewsProvider><Today /></NewsProvider>;
  const push = (view: ReturnType<typeof render>, o: Overview) => {
    mockState = { data: o, error: null };
    view.rerender(page());
  };

  test("the mark goes after 60 seconds without a push, and an alert that returns brings no mark", () => {
    vi.useFakeTimers();
    mockState = { data: data({ alerts: [] }), error: null };
    const view = render(page());
    push(view, later(14, [ALERTS[0]]));
    expect(row("VCB")).toHaveClass("new");
    act(() => { vi.advanceTimersByTime(61_000); });
    expect(row("VCB")).not.toHaveClass("new");
    expect(row("VCB")).toHaveClass("alerted");
    expect(screen.queryByText("Mới")).toBeNull();

    push(view, later(16, [{ ...ALERTS[0], active: false }]));
    push(view, later(17, [{ ...ALERTS[0], at: "13:17" }]));
    expect(row("VCB")).toHaveClass("alerted");
    expect(row("VCB")).not.toHaveClass("new");
  });

  test("a new alert hidden behind a more serious one does not mark the row", () => {
    mockState = { data: data({ alerts: [ALERTS[0]] }), error: null };
    const view = render(page());
    push(view, later(15, [{ ...ALERTS[0], at: "13:15", kind: "move", level: "watch" }, ALERTS[0]]));
    expect(row("VCB")).not.toHaveClass("new");
    expect(screen.queryByText("Mới")).toBeNull();
  });

  test("a slow scan computes the order of the rows again", () => {
    const scanned = (last_ok: string, a: number, b: number) =>
      ({ ...pair(a, b), scan: { ...data().scan, last_ok } });
    const view = show(scanned("2026-11-06T13:12:00+07:00", 0.6, 0.4));
    view.rerender(<TodayView overview={scanned("2026-11-06T13:14:00+07:00", 0.4, 0.6)} status={status} />);
    expect(order()).toEqual(["BBB", "AAA"]);
  });

  test("a pick back above the plan's stop waits in its group and says it needs 2 minutes", () => {
    show(data({ alerts: [], tiles: [tile({ symbol: "ACB", todo: "wait", waiting_for: { kind: "stop" },
      plan_stop: 55000, price: 56000 })] }));
    expect(screen.getByRole("heading", { level: 2, name: "Chờ điều kiện" })).toBeInTheDocument();
    expect(row("ACB")).toHaveTextContent("chờ đủ 2 phút");
  });

  test("KILL is said on a buy row", () => {
    show(data(), { ...status, kill: true });
    expect(row("ACB")).toHaveTextContent("KILL đang bật, không mua mới.");
  });

  test("KILL: the headline and the groups count no buy", () => {
    show(data({ phase: "before", tiles: [...TILES, tile({ symbol: "GAS", todo: "buy" })] }), { ...status, kill: true });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Kế hoạch hôm nay có 1 việc: VCB bán");
    const group = (name: string) => screen.getByRole("heading", { name }).closest("section")!;
    expect(group("Việc theo kế hoạch").querySelectorAll("li")).toHaveLength(1);
    expect(group("Chờ điều kiện")).toContainElement(row("GAS"));
    expect(row("GAS")).toHaveTextContent("KILL đang bật, không mua mới.");
  });

  test("an account last read before a past close says when, not that day's close", () => {
    const account = { ...overview.account, source: "last" as const, as_of: "2026-11-05T14:40", ref_as_of: "2026-11-04" };
    show(data({ phase: "before", price: { kind: "close", at: "2026-11-04" }, account,
      tiles: [held("TCB", { kind: "last", as_of: "2026-11-05 14:40" })] }));
    expect(row("TCB")).toHaveTextContent("giá quét 05/11");
    expect(section("plan").closest("aside")).toHaveTextContent("Số của 14:40 ngày 05/11");
    expect(screen.queryByText("Hôm nay")).toBeNull();
  });

  test("a figure of another day is titled with that day, on the rows, the phone and the column", () => {
    const account = { ...overview.account, source: "close" as const, as_of: "2026-11-05", ref_as_of: "2026-11-04" };
    show(data({ phase: "before", account }));
    expect(screen.getAllByText("Phiên 05/11").length).toBeGreaterThanOrEqual(3);
    expect(screen.queryByText("Hôm nay")).toBeNull();
    expect(section("plan").closest("aside")).toHaveTextContent("Số của 05/11");
  });

  test("Chỉ giữ collapses, and starts open", () => {
    show();
    const toggle = within(section("holdings")).getByRole("button", { name: "Thu gọn" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(toggle);
    expect(button("Mở ra")).toHaveAttribute("aria-expanded", "false");
    expect(row("TCB").closest("ul")).not.toBeVisible();
  });

  test("a server older than the page: one plain group, no sentence", () => {
    const { todo: _t, ...old } = held("TCB");
    show(data({ tiles: [old as Tile], alerts: [] }));
    expect(screen.getByRole("heading", { name: "Danh mục và kế hoạch" })).toBeInTheDocument();
    expect(row("TCB").querySelector(".row-why p")).toBeNull();
  });
});

describe("alerts", () => {
  test("folded; then filtered by level with counts, and passed ones say so", () => {
    show();
    const open = button("Xem 4 cảnh báo hôm nay");
    expect(open).toHaveAttribute("aria-expanded", "false");
    expect(section("alerts").querySelector("li")).toBeNull();
    fireEvent.click(open);
    expect(button("Ẩn cảnh báo")).toHaveAttribute("aria-expanded", "true");
    const list = () => Array.from(section("alerts").querySelectorAll("li"), (li) => li.textContent);
    expect(list()).toHaveLength(4);
    expect(list()[1]).toContain("đã qua");
    expect(list()[0]).not.toContain("đã qua");
    for (const name of ["Tất cả (4)", "Hành động (2)", "Theo dõi (1)", "Thông tin (1)"]) button(name);
    fireEvent.click(button("Theo dõi (1)"));
    expect(button("Theo dõi (1)")).toHaveAttribute("aria-pressed", "true");
    expect(list()).toEqual(["11:00Theo dõiTCB gần cắt lỗ · đã qua"]);
  });

  test("a listing's alert opens its chart; an index's opens nothing", () => {
    show();
    fireEvent.click(button("Xem 4 cảnh báo hôm nay"));
    const list = within(section("alerts"));
    expect(list.getByRole("link", { name: "VCB" })).toHaveAttribute("href", "#/chart/VCB");
    expect(list.queryByRole("link", { name: "VNINDEX" })).toBeNull();
    expect(section("alerts")).toHaveTextContent("VNINDEX giảm 3%");
  });

  test("an empty level and an empty day say so", () => {
    const r = show(data({ alerts: ALERTS.slice(0, 1) }));
    fireEvent.click(button("Xem 1 cảnh báo hôm nay"));
    fireEvent.click(button("Thông tin (0)"));
    expect(screen.getByText("Không có cảnh báo mức này.")).toBeInTheDocument();
    r.unmount();
    show(data({ alerts: [] }));
    expect(section("alerts")).toHaveTextContent("Chưa có cảnh báo hôm nay.");
  });

  test("outside the session nothing is marked as passed", () => {
    show(after());
    fireEvent.click(button("Xem 4 cảnh báo hôm nay"));
    expect(section("alerts")).not.toHaveTextContent("đã qua");
  });
});

describe("after the session", () => {
  test.each(["none", "before", "open"] as const)("%s shows no summary", (phase) => {
    show(data({ phase }));
    expect(screen.queryByRole("heading", { name: "Tổng kết" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Chạy báo cáo chiều" })).toBeNull();
  });

  test("the summary comes before the groups, with bars scaled to the largest result", () => {
    show(after());
    const summary = screen.getByRole("heading", { name: "Tổng kết" });
    expect(summary.compareDocumentPosition(section("holdings")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const bars = Array.from(document.querySelectorAll<HTMLElement>(".result-bar > i"));
    expect(bars.map((b) => b.className)).toEqual(["down", "up"]);
    expect(bars[0].style.width).toBe("50%");
    expect(parseFloat(bars[1].style.width)).toBeCloseTo((433000 / 12345678) * 50, 4);
    expect(screen.getByRole("heading", { name: "Có nên xếp hạng lại không?" })).toBeInTheDocument();
    expect(screen.getByText("Chưa có tín hiệu nên xếp hạng lại.")).toBeInTheDocument();
  });

  test("the evening report: nothing is posted before the confirmation, and a double click posts once", async () => {
    show(after());
    fireEvent.click(button("Chạy báo cáo chiều"));
    expect(posts()).toHaveLength(0);
    expect(screen.getByText("Báo cáo gọi model AI nên tốn tiền. Đã chạy thì không hủy được.")).toBeInTheDocument();
    const yes = button("Xác nhận chạy");
    fireEvent.click(yes);
    fireEvent.click(yes);
    expect(posts()).toEqual(["/api/run/evening"]);
    await act(async () => {});
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Đang chạy báo cáo chiều.")).toBeInTheDocument();
  });

  const confirm = async () => {
    fireEvent.click(button("Chạy báo cáo chiều"));
    fireEvent.click(button("Xác nhận chạy"));
    await act(async () => {});
  };

  /** The answer to the status request that was sent after the post returned. */
  const answered = () => act(async () => refresh.mock.calls.at(-1)![0]());

  test("the confirmed run holds until a status asked after the post answers, and takes the focus", async () => {
    const r = show(after());
    await confirm();
    const said = screen.getByText("Đang chạy báo cáo chiều.");
    expect(said).toHaveAttribute("role", "status");
    expect(said).toHaveAttribute("tabindex", "-1");
    expect(said).toHaveFocus();
    // an answer sent before the post may say anything about an evening run: it releases nothing
    r.rerender(<TodayView overview={after()} status={{ ...status, run: run("evening", "done") }} />);
    screen.getByText("Đang chạy báo cáo chiều.");
    r.rerender(<TodayView overview={after()} status={{ ...status, run: run("evening") }} />);
    await answered();
    r.rerender(<TodayView overview={after()} status={{ ...status, run: { ...run("evening", "done"), finished_at: "17:04" } }} />);
    button("Chạy báo cáo chiều");
  });

  test("two identical failures in one minute do not stick", async () => {
    const failed = { ...status, run: { ...run("evening", "done"), status: "error" as const, finished_at: "17:00" } };
    show(after(), failed);
    for (let i = 0; i < 2; i++) {
      await confirm();
      screen.getByText("Đang chạy báo cáo chiều.");
      await answered();
      button("Chạy báo cáo chiều");
    }
  });

  test.each(["opens", "is dismissed"])("an old error goes when the confirmation %s", async (when) => {
    fetched.mockImplementation(answer(500));
    show(after());
    await confirm();
    screen.getByText("Không chạy được: run/evening: 500");
    fireEvent.click(button("Chạy báo cáo chiều"));
    if (when === "is dismissed") fireEvent.click(button("Để sau"));
    expect(screen.queryByText("Không chạy được: run/evening: 500")).toBeNull();
  });

  test("Để sau posts nothing", () => {
    show(after());
    fireEvent.click(button("Chạy báo cáo chiều"));
    fireEvent.click(button("Để sau"));
    button("Chạy báo cáo chiều");
    expect(posts()).toHaveLength(0);
  });

  test.each([[409, "Đang có lệnh khác chạy."], [500, "Không chạy được: run/evening: 500"]])(
    "a refusal %s is said", async (code, text) => {
      fetched.mockImplementation(answer(code));
      show(after());
      fireEvent.click(button("Chạy báo cáo chiều"));
      fireEvent.click(button("Xác nhận chạy"));
      await act(async () => {});
      expect(screen.getByText(text)).toBeInTheDocument();
      expect(refresh).toHaveBeenCalledTimes(code === 409 ? 1 : 0);
      button("Chạy báo cáo chiều");
    });

  const signedOut = { ...status.tcbs, signed_in: false };
  const closed = after({ price: { kind: "close", at: "2026-11-06" } });
  test.each<[string, boolean, Partial<Status>, Overview, string]>([
    ["lost comes first", true, { run: run("evening") }, closed, "Mất kết nối, chưa chạy được."],
    ["the report is running", false, { run: run("evening") }, closed, "Đang chạy báo cáo chiều."],
    ["another command is running", false, { run: run("collect"), tcbs: signedOut }, closed,
      "Đang có lệnh khác chạy. Chờ xong rồi chạy báo cáo chiều."],
    ["signed out", false, { tcbs: signedOut }, after(), "Cần đăng nhập TCBS trước."],
    ["expired", false, { tcbs: { ...status.tcbs, expired: true } }, after(), "Cần đăng nhập TCBS trước."],
  ])("no button: %s", (_n, isLost, s, o, text) => {
    lost = isLost;
    show(o, { ...status, ...s });
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Chạy báo cáo chiều" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Đọc báo cáo" })).toBeNull();
  });

  test("signed out links to the sign-in", () => {
    show(after(), { ...status, tcbs: signedOut });
    expect(screen.getByRole("link", { name: "Đăng nhập TCBS" })).toHaveAttribute("href", "#/control?section=login");
  });

  test.each<[string, Status["run"], string]>([
    ["the run's report", run("evening", "done", "DAILY-VN30-evening_20261106_170423"), "#/reports?report=DAILY-VN30-evening_20261106_170423"],
    ["today's, under its ISO day", run("research", "done", "DAILY-VN30-evening_2026-11-06_17-04-23"),
      "#/reports?report=DAILY-VN30-evening_2026-11-06_17-04-23"],
    ["yesterday's report is not it", run("evening", "done", "DAILY-VN30-evening_20261105_170423"), "#/reports?filter=evening"],
    ["today's morning report is not it", run("evening", "done", "DAILY-VN30-morning_20261106_080000"), "#/reports?filter=evening"],
    ["another command's report is not it", run("morning", "done", "a.md"), "#/reports?filter=evening"],
    ["no run", null, "#/reports?filter=evening"],
  ])("done: %s, read even when signed out", (_n, r, href) => {
    show(closed, { ...status, run: r, tcbs: signedOut });
    expect(screen.getByRole("link", { name: "Đọc báo cáo" })).toHaveAttribute("href", href);
  });

  test("the closing overview turns the button and an open confirmation into the report", async () => {
    const r = show(data());
    expect(screen.queryByRole("heading", { name: "Tổng kết" })).toBeNull();
    r.rerender(<TodayView overview={after()} status={status} />);           // 15:00, pushed without a scan
    fireEvent.click(button("Chạy báo cáo chiều"));
    const yes = button("Xác nhận chạy");
    r.rerender(<TodayView overview={closed} status={status} />);            // the evening was written elsewhere
    fireEvent.click(yes);
    await act(async () => {});
    expect(posts()).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /Chạy báo cáo chiều|Xác nhận chạy/ })).toBeNull();
    screen.getByRole("link", { name: "Đọc báo cáo" });
  });

  test("the status can say the close first: no second run is offered", () => {
    const r = show(after());
    fireEvent.click(button("Chạy báo cáo chiều"));
    r.rerender(<TodayView overview={after()} status={{ ...status, phase: "after", price: { kind: "close", at: "2026-11-06" } }} />);
    expect(screen.queryByRole("button", { name: "Xác nhận chạy" })).toBeNull();
    screen.getByRole("link", { name: "Đọc báo cáo" });
  });

  test("yesterday's close is not today's report", () => {
    show(after({ price: { kind: "close", at: "2026-11-05" } }));
    button("Chạy báo cáo chiều");
  });
});

describe("the side column", () => {
  const side = () => section("plan").closest("aside")!;

  test("the account", () => {
    show(data({ account: { ...overview.account, capital: 11065919, stocks: 10661950, cash: 403969, if_sold: -550000 } }));
    for (const text of ["Tổng tài sản11.065.919", "Cổ phiếu10.661.950", "Tiền mặt403.969",
      "Lãi/lỗ chưa chốt−532.809 (−4,76%)", "Nếu bán hết−550.000", "Hôm nay−134.850"])
      expect(side()).toHaveTextContent(text);
  });

  test("an unreadable account links to the sign-in", () => {
    show(data({ scan: { running: true, book_error: "403" } }));
    expect(side()).toHaveTextContent("Không đọc được tài khoản (403).");
    expect(within(side()).getByRole("link", { name: "Đăng nhập lại" })).toHaveAttribute("href", "#/control?section=login");
  });

  test("an account never read is said, and the rows still show", () => {
    show(data({ account: { source: null, as_of: null } }));
    expect(side()).toHaveTextContent("Chưa đọc được tài khoản.");
    expect(within(side()).getByRole("link", { name: "Đăng nhập" })).toHaveAttribute("href", "#/control?section=login");
    expect(row("TCB")).not.toBeNull();
  });

  test.each([["defensive", "phòng thủ"], ["neutral", "trung lập"], ["aggressive", "tích cực"], ["cash", "giữ tiền mặt"],
    ["risk-on", "risk-on"]])("stance %s reads %s", (stance, words) => {
    show(data({ plan: { ...overview.plan!, stance } }));
    expect(within(side()).getByRole("heading", { name: `Kế hoạch: ${words}` })).toBeInTheDocument();
  });

  test("the exposure bar: real is stocks over capital", () => {
    show();
    expect(within(section("plan")).getByRole("img"))
      .toHaveAccessibleName("Thực tế 96,3%, kế hoạch lúc này 30%, tối đa 90%");
    expect(section("plan")).toHaveTextContent("Xếp hạng ngày 03/11");
  });

  const RERANK = "Mở Chạy lệnh để xếp hạng lại";
  const noCommand = (block: HTMLElement) => {
    expect(block).not.toHaveTextContent("Xếp hạng lại chạy trong terminal");
    expect(block).not.toHaveTextContent("tradingagents rank");
    expect(within(block).queryByRole("button", { name: "Chép" })).toBeNull();
  };
  /** The link follows the reasons, is not the primary button, and neither focus nor a press sends anything. */
  const onlyNavigates = (block: HTMLElement) => {
    const link = within(block).getByRole("link", { name: RERANK });
    expect(link).toHaveAttribute("href", "#/control?section=run");
    expect(link).toHaveClass("btn");
    expect(link).not.toHaveClass("primary");
    expect(link.previousElementSibling).toHaveClass("reasons");
    link.focus();
    expect(link).toHaveFocus();
    fireEvent.click(link);
    expect(posts()).toEqual([]);
  };

  test.each(["open", "before"] as const)("re-rank signals in the plan block (%s): reasons, then the link", (phase) => {
    show(data({ phase, rerank: ["Kế hoạch đã qua 11 phiên"] }));
    expect(section("plan")).toHaveTextContent("Có một tín hiệu nên xếp hạng lại");
    expect(screen.queryByRole("link", { name: RERANK })).toBeNull();
    fireEvent.click(button("Xem lý do"));
    expect(button("Ẩn lý do")).toHaveAttribute("aria-expanded", "true");
    expect(section("plan")).toHaveTextContent("Kế hoạch đã qua 11 phiên");
    noCommand(section("plan"));
    onlyNavigates(section("plan"));
    fireEvent.click(button("Ẩn lý do"));
    expect(screen.queryByRole("link", { name: RERANK })).toBeNull();
  });

  test("re-rank signals after the session are in the summary, with the same link", () => {
    show(after({ rerank: ["a", "b"] }));
    expect(section("plan")).not.toHaveTextContent("tín hiệu");
    expect(screen.getByText("Có 2 tín hiệu nên xếp hạng lại")).toBeInTheDocument();
    fireEvent.click(button("Xem lý do"));
    const summary = screen.getByRole("heading", { name: "Tổng kết" }).closest("section")!;
    noCommand(summary);
    onlyNavigates(summary);
  });

  test.each(["open", "before"] as const)("without signals (%s) the plan block says and links nothing of it", (phase) => {
    show(data({ phase, rerank: [] }));
    expect(section("plan")).not.toHaveTextContent("tín hiệu");
    expect(screen.queryByRole("button", { name: "Xem lý do" })).toBeNull();
    expect(screen.queryByRole("link", { name: RERANK })).toBeNull();
  });

  test.each(["before", "open", "after", "none"] as const)("no plan (%s): the sentence, then the link to the ranking", (phase) => {
    show(data({ plan: null, phase }));
    const [heading, sentence, link, ...rest] = Array.from(section("plan").children);
    expect(rest).toEqual([]);
    expect(heading).toBe(within(section("plan")).getByRole("heading", { level: 2, name: "Chưa có kế hoạch" }));
    expect(sentence.tagName).toBe("P");
    expect(sentence.textContent).toBe("Xếp hạng rổ VN30 để có vùng mua, cắt lỗ và tỷ trọng.");
    expect(screen.getAllByRole("link", { name: RANK })).toEqual([link]);
    linksToRanking(section("plan"));
  });

  test.each([
    ["signed out", { ...status, tcbs: { ...status.tcbs, signed_in: false, expired: true, seconds_left: 0 } }],
    ["another command running", { ...status, run: run("collect") }],
  ])("no plan, ranking cannot run now (%s): the same link, with no reason or cost beside it", (_, s) => {
    show(data({ plan: null }), s as Status);
    expect(section("plan").children).toHaveLength(3);
    linksToRanking(section("plan"));
  });

  test.each([[[]], [["Kế hoạch đã qua 11 phiên"]]])("with a plan there is no link to a first ranking (signals %j)", (rerank) => {
    show(data({ rerank }));
    expect(screen.queryByRole("link", { name: RANK })).toBeNull();
    if (rerank.length) fireEvent.click(button("Xem lý do"));
    expect(screen.queryByRole("link", { name: RANK })).toBeNull();
  });

  const WIDTH = { ...overview.width!, listings: 28 };
  const market = () => section("market");

  test("the market: indices, counts of rises and falls, breadth, foreign, then the world", () => {
    show(data({ width: WIDTH, breadth_on: "2026-11-06" }));
    for (const text of ["VNINDEX1.725,36 −0,88%", "VN301.846,39 −1,01%", "Số mã tăng / giảm9 / 18", "Trên MA5033% số mã",
      "Trên MA20023% số mã", "Khối ngoại ròng−2,6% khối lượng", "Thế giới, số ngày 05/11", "S&P 500−4,36%"])
      expect(market()).toHaveTextContent(text);
    // everything domestic is today's: no dates beside it
    expect(market()).not.toHaveTextContent("Theo báo cáo chiều");
    expect(market()).not.toHaveTextContent("06/11");
  });

  test("without the number of listings the counts are not known", () => {
    show();
    expect(market()).toHaveTextContent("Số mã tăng / giảm—");
  });

  test("breadth of another day carries its date", () => {
    show(data({ width: WIDTH, breadth_on: "2026-11-05" }));
    expect(market()).toHaveTextContent("Trên MA20023% số mãTheo báo cáo chiều 05/11Khối ngoại ròng−2,6%");
  });

  test("a foreign figure from the evening is dated with it, under today's indices", () => {
    show(data({ width: null, breadth_on: "2026-11-05" }));
    expect(market()).toHaveTextContent("Khối ngoại ròng−5,7% khối lượngTheo báo cáo chiều 05/11");
    expect(market()).not.toHaveTextContent("Số mã tăng / giảm");
  });

  test("the session's foreign flow wins over the evening's even at zero", () => {
    show(data({ width: { ...WIDTH, foreign_net: 0 }, breadth_on: "2026-11-06" }));
    expect(market()).toHaveTextContent("Khối ngoại ròng0,0% khối lượng");
  });

  test("an index of another day carries its own date", () => {
    const indices = { ...overview.indices, VN30: { ...overview.indices.VN30, as_of: "2026-11-05" } };
    show(data({ indices, width: WIDTH, breadth_on: "2026-11-06" }));
    expect(market()).toHaveTextContent("VN30 (05/11)1.846,39");
    expect(market()).not.toHaveTextContent("VNINDEX (");
  });

  test("the world in Vietnamese, dated once, and per row only where the day differs", () => {
    const row = (name: string, symbol: string, date = "2026-11-05") => ({ ...overview.world[0], name, symbol, date });
    show(data({ world: [row("Brent oil", "BZ=F"), row("Gold", "GC=F"), row("US dollar index", "DX-Y.NYB"),
      row("US 10-year yield", "^TNX"), row("Bitcoin", "BTC-USD", "2026-11-06")] }));
    for (const text of ["Thế giới, số ngày 05/11", "Dầu Brent−4,36%", "Vàng−4,36%", "Chỉ số USD−4,36%", "Lợi suất Mỹ 10 năm",
      "Bitcoin (06/11)"])
      expect(market()).toHaveTextContent(text);
    expect(market()).not.toHaveTextContent("Vàng (");
  });

  test("a legend names the ruler's marks and the exposure bar's", () => {
    show();
    const legend = document.querySelector(".legend")!;
    expect(legend).toHaveTextContent("Cắt lỗVùng muaGiá vốnGiáMọi thước cùng tỷ lệ. Cắt lỗ tính theo giá đóng cửa.");
    expect(legend.querySelectorAll("i")).toHaveLength(4);
    expect(section("plan").querySelectorAll(".kv i")).toHaveLength(3);
  });
});

describe("a price of another day", () => {
  const price = (as_of: string, at: string) => {
    show(data({ tiles: [held("TCB", { kind: "close", as_of })], price: { kind: "close", at }, alerts: [] }));
    return row("TCB");
  };
  test("is dated on its row", () => {
    expect(price("2026-11-02", "2026-11-05")).toHaveTextContent("giá 02/11");
  });
  test.each([["2026-11-05", "2026-11-05"], ["2026-11-06 13:14", "13:14"]])("%s is not, under %s", (asOf, at) => {
    expect(price(asOf, at)).not.toHaveTextContent(/giá \d/);
  });
});

describe("loading and empty", () => {
  test("grey boxes while loading", () => {
    mockState = { data: null, error: null };
    render(<Today />);
    expect(document.querySelector("[aria-busy='true'] .skeleton")).not.toBeNull();
  });

  test("a first load that fails says why; later errors keep the numbers", () => {
    mockState = { data: null, error: "/api/overview: 500" };
    const r = render(<Today />);
    expect(screen.getByText("Không đọc được dữ liệu: /api/overview: 500")).toBeInTheDocument();
    mockState = { data: data(), error: "/api/overview: 500" };
    r.rerender(<Today />);
    expect(screen.getByText("/api/overview: 500")).toBeInTheDocument();
    mockState = { data: data(), error: "Mất kết nối, đang kết nối lại…" };
    r.rerender(<Today />);
    expect(screen.queryByText(/Mất kết nối/)).toBeNull();
  });

  test("new numbers read the status line again", () => {
    mockState = { data: null, error: null };
    const r = render(<Today />);
    expect(refresh).not.toHaveBeenCalled();
    mockState = { data: data(), error: null };
    r.rerender(<Today />);
    r.rerender(<Today />);
    expect(refresh).toHaveBeenCalledTimes(1);
    mockState = { data: data({ now: "later" }), error: null };
    r.rerender(<Today />);
    expect(refresh).toHaveBeenCalledTimes(2);
  });

  test("no data yet: three steps", () => {
    show(data({ account: { source: null, as_of: null }, plan: null, indices: {}, price: null,
      scan: { running: false }, tiles: [] }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Chưa có dữ liệu");
    const steps = screen.getAllByRole("listitem");
    expect(steps.map((li) => within(li).getByRole("heading", { level: 2 }).textContent))
      .toEqual(["Đăng nhập TCBS", "Thu thập dữ liệu", "Xếp hạng rổ VN30"]);
    const login = screen.getByRole("link", { name: "Đăng nhập" });
    const tasks = screen.getByRole("link", { name: "Mở Tác vụ" });
    expect(login).toHaveAttribute("href", "#/control?section=login");
    expect(tasks).toHaveAttribute("href", "#/control?section=run");
    expect(Array.from(document.querySelectorAll(".primary"))).toEqual([login]);
    expect(within(steps[2]).getByText("Để có kế hoạch, vùng mua và cắt lỗ.").tagName).toBe("P");
    expect(steps[2].children).toHaveLength(3);
    const list = steps[0].parentElement!;
    const rank = linksToRanking(list);
    expect(rank.parentElement).toBe(steps[2]);
    // page order is the keyboard order
    expect(screen.getAllByRole("link")).toEqual([login, tasks, rank]);
  });
});

describe("copying the command", () => {
  test("copies, says so for two seconds", async () => {
    vi.useFakeTimers();
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<CopyCommand command="tradingagents status" />);
    fireEvent.click(button("Chép"));
    await act(async () => {});
    expect(writeText).toHaveBeenCalledWith("tradingagents status");
    button("Đã chép");
    act(() => { vi.advanceTimersByTime(2000); });
    button("Chép");
  });

  test.each([["no clipboard", {}], ["a refused one", { clipboard: { writeText: () => Promise.reject(new Error("no")) } }]])(
    "with %s the words are selected", async (_n, nav) => {
      vi.stubGlobal("navigator", nav);
      render(<CopyCommand command="tradingagents status" />);
      fireEvent.click(button("Chép"));
      await act(async () => {});
      expect(window.getSelection()!.toString()).toBe("tradingagents status");
      expect(screen.queryByRole("button", { name: "Đã chép" })).toBeNull();
    });
});

describe("deep links", () => {
  const marked = () => Array.from(document.querySelectorAll(".deep-target"));
  const go = async (hash: string) => {
    await act(async () => {
      window.location.hash = hash;
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
  };
  const open = (hash: string, o = data()) => {
    window.location.hash = hash;
    return show(o);
  };
  beforeEach(() => { vi.useFakeTimers(); });

  test("no default tabindex", () => {
    open("#/");
    expect(document.querySelector("[data-section][tabindex], [data-symbol][tabindex]")).toBeNull();
  });

  test.each(["holdings", "alerts", "market", "plan"])("section=%s is highlighted and focused", (s) => {
    open(`#/?section=${s}`);
    expect(marked()).toEqual([section(s)]);
    expect(section(s)).toHaveFocus();
    expect(scroll).toHaveBeenCalledTimes(1);
    act(() => { vi.advanceTimersByTime(2500); });
    expect(marked()).toHaveLength(0);
  });

  test("section=alerts opens the list", () => {
    open("#/?section=alerts");
    button("Ẩn cảnh báo");
  });

  test("symbol matches in any case, and opens Chỉ giữ when it is in there", async () => {
    open("#/");
    fireEvent.click(button("Thu gọn"));
    await go("#/?symbol=tcb");
    expect(marked()).toEqual([row("TCB")]);
    expect(row("TCB")).toHaveFocus();
    expect(row("TCB")).toBeVisible();
    button("Thu gọn");
  });

  test("another code leaves Chỉ giữ as it was", async () => {
    open("#/");
    fireEvent.click(button("Thu gọn"));
    await go("#/?symbol=VCB");
    button("Mở ra");
  });

  test("valid symbol wins over a section; an unknown one falls back to it", () => {
    const r = open("#/?symbol=VCB&section=alerts");
    expect(marked()).toEqual([row("VCB")]);
    r.unmount();
    open("#/?symbol=ZZZ&section=alerts");
    expect(marked()).toEqual([section("alerts")]);
  });

  test.each(["#/", "#/?foo=bar", "#/?symbol=ZZZ", "#/?symbol=", "#/?section=foo", "#/?section=HOLDINGS",
    "#/?section=%E0%A4%A"])("%s highlights nothing", (h) => {
    open(h);
    expect(marked()).toHaveLength(0);
    expect(scroll).not.toHaveBeenCalled();
  });

  test("applies once the overview is there; a refresh does not mark again", () => {
    window.location.hash = "#/?section=alerts";
    mockState = { data: null, error: null };
    const r = render(<Today />);
    expect(scroll).not.toHaveBeenCalled();
    mockState = { data: data(), error: null };
    r.rerender(<Today />);
    expect(scroll).toHaveBeenCalledTimes(1);
    act(() => { vi.advanceTimersByTime(2500); });
    mockState = { data: data({ now: "later" }), error: null };
    r.rerender(<Today />);
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(marked()).toHaveLength(0);
  });

  test("a new address moves the mark, and unmounting removes it", async () => {
    const r = open("#/?section=alerts");
    const alerts = section("alerts");
    await go("#/?section=market");
    expect(marked()).toEqual([section("market")]);
    const market = section("market");
    expect(alerts).not.toHaveClass("deep-target");
    r.unmount();
    expect(market).not.toHaveClass("deep-target");
  });
});
