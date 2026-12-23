import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { MeasuredGroup, PicksRow, Report, Results } from "./api";
import App from "./App";
import { status } from "./fixtures";
import { results, view, waitingLot } from "./resultsFixtures";

vi.mock("./Chart", () => ({ default: ({ symbol, back }: { symbol: string; back: { href: string; label: string } }) =>
  <><h1>{symbol}</h1><a href={back.href}>← {back.label}</a></> }));

const MEASURED = "VN30_2026-01-05_200000", UNCHECKED = "VN30_2026-01-06_200000", HALF = "VN30_2026-01-19_200000", WAITING = "VN30_2026-02-02_200000";
const REPORT = "VN30_2026-01-05_19-59-57";
const report = (name: string, more: Partial<Report> = {}): Report =>
  ({ name, type: "ranking", date: "2026-01-05", time: "19:59", ticker: null, basket: "VN30", is_dir: true, ...more });

let result: Results, reports: Report[] | null;
beforeEach(() => {
  result = results;
  reports = [report(REPORT)];
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    const body = url === "/api/status" ? { ...status, day: "2026-02-10" } : url === "/api/results" ? view({ result })
      : url === "/api/reports" ? reports
      : url.endsWith("/files") ? [{ path: "a.md", title: "CIO", group: "" }, { path: "b.md", title: "All listings", group: "" }]
      : { content: "[next](b.md)" };
    return Promise.resolve({ ok: body !== null, status: body ? 200 : 500, json: () => Promise.resolve(body) } as Response);
  }));
});
afterEach(() => {
  delete (Element.prototype as Partial<Element>).scrollIntoView;
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const open = async (query: string) => {
  window.location.hash = `#/results${query}`;
  render(<App />);
  await settle();
};
const go = async (hash: string) => {
  await act(async () => { window.location.hash = hash; window.dispatchEvent(new HashChangeEvent("hashchange")); });
  await settle();
};
const link = (name: string | RegExp) => screen.getByRole("link", { name });
/** A press as a browser does it: the link has the focus, then its address is opened. */
const press = async (el: HTMLElement) => {
  el.focus();
  fireEvent.click(el);
  await go(el.getAttribute("href")!);
};
const title = () => screen.getByRole("heading", { level: 1 }).textContent;
const back = () => within(screen.getByRole("main")).getByRole("link", { name: /^(← )?(Kết quả|Danh sách báo cáo)$/ });
const rows = () => within(screen.getByRole("table")).getAllByRole("row").slice(1);
const cells = (row: HTMLElement) => within(row).getAllByRole("cell").map((c) => c.textContent);
const heads = () => screen.getAllByRole("columnheader").map((c) => c.textContent);
const figure = (name: string) => screen.getByText(name, { selector: ".account-figures .second" }).parentElement!.textContent;
const withRanking = (id: string, change: Partial<PicksRow>): Results =>
  ({ ...results, picks: { ...results.picks, rows: results.picks.rows.map((r) => (r.id === id ? { ...r, ...change } : r)) } });
const withGroup = (key: string, change: Partial<MeasuredGroup>): Results =>
  ({ ...results, advice: { ...results.advice, groups: results.advice.groups.map((g) => (g.key === key ? { ...g, ...change } : g)) } });

test("a measured ranking: its result, the four figures and each listing against the basket's mean", async () => {
  result = withRanking(MEASURED, { lesson: "Bớt dồn vào một ngành.", rows: [
    { rank: 1, symbol: "AAA", weight: 60, r5: -0.02, r20: -0.03 }, { rank: 2, symbol: "BBB", weight: 32.5, r5: 0.01, r20: 0.004 },
    { rank: 3, symbol: "CCC", weight: 7.5, r5: 0, r20: -0.012 }] });
  await open(`?ranking=${MEASURED}`);
  expect(title()).toBe("Bản xếp hạng 05/01");
  expect(screen.getByText("Sau 20 phiên: −2,4%, kém ETF VN30 0,8 điểm %.")).toBeInTheDocument();
  expect(screen.getByText("Đo từ giá đóng cửa 05/01, phiên đầu tiên sau ngày xếp hạng. Chưa trừ phí và thuế.")).toBeInTheDocument();
  expect(figure("Mã được chọn")).toBe("Mã được chọn−2,4%theo tỷ trọng");
  expect(figure("Trung bình rổ")).toBe("Trung bình rổ−1,2%các mã VN30");
  expect(figure("ETF VN30")).toBe("ETF VN30−1,6%");
  expect(figure("Theo kế hoạch")).toBe("Theo kế hoạch−1,0%lúc đầu 40% cổ phiếu");
  expect(screen.getByRole("heading", { name: "Bài học, do AI viết" }).parentElement).toHaveTextContent("Bớt dồn vào một ngành.");
  expect(heads().at(-1)).toBe("So với trung bình rổ (−1,2%)");
  expect(rows().map(cells)).toEqual([
    ["1", "AAA", "60%", "−2,0%", "−3,0%", "kém"], ["2", "BBB", "32,5%", "+1,0%", "+0,4%", "hơn"], ["3", "CCC", "7,5%", "0,0%", "−1,2%", "ngang"]]);
  expect(within(rows()[0]).getByText("−3,0%")).toHaveClass("down");
  expect(within(rows()[0]).getByText("kém")).not.toHaveClass("down");
  expect(screen.getByText(/Một bản riêng lẻ chưa nói lên AI đúng hay sai/)).toBeInTheDocument();
  expect(screen.queryByText(/kiểm tra được/)).toBeNull();
});

test("the conditions that could not be checked are named", async () => {
  result = { ...results, tranches: { ...results.tranches, rows: results.tranches.rows.map((r) => ({ ...r, unchecked: ["2", "cut"] })) } };
  await open(`?ranking=${UNCHECKED}`);
  expect(screen.getByText(/Đợt 2, Điều kiện giảm tỷ trọng/)).toHaveTextContent(
    "Đợt 2, Điều kiện giảm tỷ trọng: chưa kiểm tra được đầy đủ trên bản ghi, nên có thể đã đạt sớm hơn, hoặc đã đạt mà không thấy.");
  expect(screen.queryByRole("heading", { name: /Bài học/ })).toBeNull();
});

test.each([
  [HALF, {}, "Sau 5 phiên: −2,0%, kém ETF VN30 1,0 điểm %. Kết quả 20 phiên đang chờ, 14/20 phiên."],
  [WAITING, {}, "Chưa có kết quả. Đang chờ, 4/5 phiên và chờ, 4/20 phiên."],
  [WAITING, { h5: { ...results.picks.rows[0].h5, done: 5 }, h20: { ...results.picks.rows[0].h20, done: 5 } },
    "Chưa có kết quả. Kết quả 5 phiên không đo được. Kết quả 20 phiên đang chờ, 5/20 phiên."],
  [WAITING, { rows: [{ rank: 1, symbol: "GONE", weight: 100, r5: null, r20: null }] }, "Không đo được vì thiếu giá của GONE."],
  [WAITING, { rows: [] }, "Không đo được vì bản này không chọn mã nào."],
])("ranking %s without its 20 sessions %j", async (id, change, text) => {
  result = { ...withRanking(id, change), missing: ["GONE"] };
  await open(`?ranking=${id}`);
  expect(screen.getByText(text)).toBeInTheDocument();
  expect(figure("Mã được chọn")).toBe("Mã được chọn—theo tỷ trọng");
  expect(figure("Theo kế hoạch")).toBe(id === HALF ? "Theo kế hoạch—không có kế hoạch theo đợt" : "Theo kế hoạch—giữ tiền mặt, mua theo đợt");
  expect(screen.queryByText(/Một bản riêng lẻ/)).toBeNull();
  if (!("rows" in change)) expect(cells(rows()[0]).slice(-2)).toEqual(["—", "—"]);
});

test("a group: what makes it right, its figures, and every lot", async () => {
  await open("?advice=trim");
  expect(title()).toBe("Bán bớt: 3 lượt đã đo");
  expect(screen.getByText("Lời khuyên bán là đúng khi mã kém VN30. Đúng 2/3 lượt, chênh trung bình −0,3 điểm %.")).toBeInTheDocument();
  expect(screen.getByText("Chưa đủ để kết luận")).toBeInTheDocument();
  expect(rows().map(cells)).toEqual([["20/01", "AAA", "+6,1%", "+1,0%", "+5,1", "sai"],
    ["19/01", "BBB", "−2,0%", "+1,0%", "−3,0", "đúng"], ["18/01", "CCC", "−2,0%", "+1,0%", "−3,0", "đúng"]]);
  expect(screen.getByText("Đo sau 5 phiên. Chưa trừ phí và thuế.")).toBeInTheDocument();
  await go("#/results?rating=Buy");
  expect(title()).toBe("Buy: 2 lượt đã đo");
  expect(screen.getByText(/^Kết luận mua là đúng khi mã hơn VN30\. Đúng 1\/2 lượt/)).toBeInTheDocument();
});

test("an unscored group has no right or wrong; the waiting lots come first and are counted apart", async () => {
  await open("?advice=hold");
  expect(screen.getByText("Giữ không chấm đúng hay sai. 2/3 lượt hơn VN30, chênh trung bình +0,4 điểm %.")).toBeInTheDocument();
  expect(document.querySelector("main")).not.toHaveTextContent("Chưa đủ để kết luận");  // nothing is graded here
  expect(heads()).toEqual(["Ngày", "Mã", "Lợi nhuận", "ETF VN30", "Chênh, điểm %"]);
  expect(rows()).toHaveLength(4);
  expect(cells(rows()[0])).toEqual(["06/02", "EEE", "—", "—", "chờ, 1/5 phiên"]);
  expect(screen.getByText(/^Đo sau 5 phiên/)).toHaveTextContent("1 lượt đang chờ, chưa tính vào trung bình.");
  await go("#/results?rating=Hold");
  expect(heads()).toHaveLength(5);
});

test("a group with waiting lots only opens; a lot without prices is not said to be waiting", async () => {
  result = { ...withGroup("sell", { count: 0, beat: 0, mean: null, right: null,
    lots: [waitingLot("2026-02-06", "GONE", 0), waitingLot("2026-02-05", "EEE", 2)] }), missing: ["GONE"] };
  await open("");
  await press(link("Bán hết, 0 lượt, xem từng lượt"));
  expect(title()).toBe("Bán hết: 0 lượt đã đo");
  expect(screen.getByText("Lời khuyên bán là đúng khi mã kém VN30. Chưa có lượt nào tới hạn.")).toBeInTheDocument();
  expect(rows().map(cells)).toEqual([["05/02", "EEE", "—", "—", "chờ, 2/5 phiên", "chờ"], ["06/02", "GONE", "—", "—", "không đo được", "—"]]);
  expect(screen.getByText(/^Đo sau 5 phiên/)).toHaveTextContent("1 lượt đang chờ, chưa tính vào trung bình. 1 lượt không đo được vì thiếu giá.");
});

test("a long group shows 12 lots and a button for all, still open after a visit to a chart", async () => {
  const lots = Array.from({ length: 16 }, (_, i) => ({ ...results.advice.groups[2].lots[0], symbol: `S${10 + i}` }));
  result = withGroup("trim", { count: 16, lots });
  await open("?advice=trim");
  expect(rows()).toHaveLength(12);
  fireEvent.click(screen.getByRole("button", { name: "Xem cả 16 lượt" }));
  expect(rows()).toHaveLength(16);
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  await press(link(/^S25/));
  await press(back());
  expect(rows()).toHaveLength(16);
  expect(link(/^S25/)).toHaveFocus();
});

test.each(["?ranking=VN30_2020-01-01_200000", "?advice=buy", "?rating=Sell", "?rating=%E0", "?advice="])("%s is not there: the main screen", async (query) => {
  await open(query);
  expect(title()).toBe(results.title);
});

test("from the main screen to a ranking and back: the title, then the pressed row, has the focus", async () => {
  await open("");
  fireEvent.click(screen.getByRole("button", { name: "5 phiên sau" }));
  const pressed = () => within(screen.getByRole("table", { name: "Theo kế hoạch so với mua hết ngay" })).getByRole("link", { name: /05\/01/ });
  await press(pressed());
  expect(title()).toBe("Bản xếp hạng 05/01");
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  expect(back()).toHaveTextContent("Kết quả");
  await press(back());
  expect(title()).toBe(results.title);
  expect(pressed()).toHaveFocus();
  expect(screen.getByRole("button", { name: "5 phiên sau" })).toHaveAttribute("aria-pressed", "true");
});

test("the row pressed on the main screen is found again after a chart opened in between", async () => {
  await open("");
  await press(link(/^Bán bớt/));
  await press(link("BBB, mở chi tiết mã"));
  await press(back());
  await press(back());
  expect(link(/^Bán bớt/)).toHaveFocus();
});

test("a detail opened from its address goes back to the main screen's title", async () => {
  await open(`?ranking=${MEASURED}`);
  expect(document.body).toHaveFocus();
  await press(back());
  expect(screen.getByRole("heading", { level: 1, name: results.title })).toHaveFocus();
});

test("the menu keeps its own focus", async () => {
  await open("");
  await press(link(/^Mua thêm/));
  const menu = within(screen.getByRole("navigation", { name: "Các màn" })).getByRole("link", { name: "Kết quả" });
  await press(menu);
  expect(title()).toBe(results.title);
  expect(menu).toHaveFocus();
  // that was the first return: the row is not remembered for the next one
  await go("#/results?advice=trim");
  menu.blur();
  await go("#/results");
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
});

test("a row that is gone at the first return is forgotten too", async () => {
  await open("");
  await press(link(/^Mua thêm/));
  const before = result;
  result = withGroup("add", { count: 0, lots: [] });
  await press(link("AAA, mở chi tiết mã"));
  await go("#/results");
  result = before;
  await go("#/chart/AAA");
  await go("#/results");
  expect(link(/^Mua thêm/)).toBeInTheDocument();
  expect(document.body).toHaveFocus();
});

test("a chart opened from a detail or a stop goes back there, through other charts too", async () => {
  await open(`?ranking=${MEASURED}`);
  await press(link("BBB, mở chi tiết mã"));
  expect(title()).toBe("BBB");
  await go("#/chart/AAA");
  expect(back()).toHaveTextContent("← Kết quả");
  await press(back());
  expect(window.location.hash).toBe(`#/results?ranking=${MEASURED}`);
  expect(link("BBB, mở chi tiết mã")).toHaveFocus();
  await go("#/results");
  await press(link("CCC, mở chi tiết mã"));
  await press(back());
  expect(window.location.hash).toBe("#/results");
  expect(link("CCC, mở chi tiết mã")).toHaveFocus();
});

test("the original report opens and leads back to its ranking, from any of its files", async () => {
  await open(`?ranking=${MEASURED}`);
  await press(link("Mở báo cáo gốc"));
  expect(window.location.hash).toBe(`#/reports?report=${REPORT}&from=results&ranking=${MEASURED}`);
  expect(title()).toBe("Xếp hạng VN30");
  expect(back()).toHaveTextContent("Kết quả");
  expect(link("next")).toHaveAttribute("href", `#/reports?report=${REPORT}&file=b.md&from=results&ranking=${MEASURED}`);
  await press(link(/^Tiếp: /));
  await press(back());
  expect(window.location.hash).toBe(`#/results?ranking=${MEASURED}`);
  expect(link("Mở báo cáo gốc")).toHaveFocus();
});

test("without its report, or a list of reports, a ranking has no button for it", async () => {
  await open(`?ranking=${UNCHECKED}`);
  expect(title()).toBe("Bản xếp hạng 06/01");
  expect(screen.queryByText("Mở báo cáo gốc")).toBeNull();
  reports = null;
  await go(`#/results?ranking=${MEASURED}`);
  expect(title()).toBe("Bản xếp hạng 05/01");
  expect(screen.queryByText("Mở báo cáo gốc")).toBeNull();
});

test("a report's address written by hand: back to the results as far as it says", async () => {
  await open("");
  await go(`#/reports?report=${REPORT}&from=results`);
  expect(back()).toHaveAttribute("href", "#/results");
  await go(`#/reports?report=${REPORT}&from=results&ranking=//evil.example/%26x`);
  expect(back()).toHaveAttribute("href", "#/results?ranking=%2F%2Fevil.example%2F%26x");
  await go("#/reports?report=gone.md&from=results");
  expect(screen.getByText("Không tìm thấy báo cáo này.").querySelector("a")).toHaveAttribute("href", "#/results");
  await go(`#/reports?report=${REPORT}&from=elsewhere&ranking=${MEASURED}`);
  expect(back()).toHaveTextContent("Danh sách báo cáo");
  expect(back()).toHaveAttribute("href", "#/reports");
});
