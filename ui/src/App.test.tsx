import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, beforeEach, test, expect, vi } from "vitest";
import App from "./App";
import { status } from "./fixtures";
import { NAV, redirectOf } from "./nav";

vi.mock("./TodayScreen", () => ({ default: () => <div>Today screen</div> }));
vi.mock("./TasksScreen", () => ({ default: () => <div>Control screen</div> }));
vi.mock("./ReportsScreen", () => ({ default: () => <div>Reports screen</div> }));
vi.mock("./ResultsScreen", () => ({ default: () => <div>Results screen</div> }));
vi.mock("./BacktestScreen", () => ({ default: () => <div>Backtest screen</div> }));
vi.mock("./Account", () => ({ default: () => <div>Account screen</div> }));
const mounted = vi.fn();
vi.mock("./Chart", () => ({ default: ({ symbol, back }: { symbol: string; back: { href: string; label: string } }) => {
  useEffect(() => { mounted(); }, []);
  if (symbol === "BOOM") throw new Error("boom");
  return <><h1>{symbol}</h1><a href={back.href}>← {back.label}</a></>;
} }));
vi.mock("./Settings", () => ({ default: () => <div>Settings screen</div> }));

const answer = () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(status) } as Response);

beforeEach(() => {
  window.location.hash = "#/";
  vi.stubGlobal("fetch", vi.fn(answer));
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => { vi.unstubAllGlobals(); });

const nav = () => screen.getByRole("navigation", { name: "Các màn" });
const go = (hash: string) => act(() => {
  window.location.hash = hash;
  window.dispatchEvent(new HashChangeEvent("hashchange"));
});

test("menu: the items in order, with a short label for the phone menu", () => {
  expect(NAV.map((i) => [i.href, i.label, i.short])).toEqual([
    ["#/", "Hôm nay", "Hôm nay"], ["#/account", "Tài khoản", "Tài khoản"],
    ["#/reports", "Báo cáo", "Báo cáo"], ["#/results", "Kết quả", "Kết quả"], ["#/replay", "Backtest", "Backtest"],
    ["#/control", "Tác vụ và hệ thống", "Tác vụ"], ["#/settings", "Cài đặt", "Cài đặt"]]);
  render(<App />);
  const links = within(nav()).getAllByRole("link");
  expect(links.map((l) => l.getAttribute("href"))).toEqual(NAV.map((i) => i.href));
  expect(links.map((l) => l.getAttribute("aria-label"))).toEqual(NAV.map((i) => i.label));
  expect(links.map((l) => l.querySelector(".nav-short")?.textContent ?? null)).toEqual(NAV.map((i) => i.short));
});

test("the phone menu keeps six items: only the settings leave it", () => {
  render(<App />);
  expect(within(nav()).getAllByRole("link").filter((l) => l.classList.contains("off-phone")).map((l) => l.getAttribute("href")))
    .toEqual(["#/settings"]);
});

const current = () => within(nav()).getAllByRole("link").filter((l) => l.hasAttribute("aria-current"));

test.each([
  ["", "Today screen", "Hôm nay"], ["#/xyz", "Today screen", "Hôm nay"],
  ["#/?section=alerts", "Today screen", "Hôm nay"], ["#/?symbol=FPT", "Today screen", "Hôm nay"],
  ["#/account", "Account screen", "Tài khoản"],
  ["#/replay", "Backtest screen", "Backtest"],
  ["#/results", "Results screen", "Kết quả"], ["#/results?rating=Buy", "Results screen", "Kết quả"],
  ["#/control", "Control screen", "Tác vụ và hệ thống"], ["#/control?section=run", "Control screen", "Tác vụ và hệ thống"],
  ["#/control?section=login", "Control screen", "Tác vụ và hệ thống"],
  ["#/reports", "Reports screen", "Báo cáo"], ["#/reports?report=a.md", "Reports screen", "Báo cáo"],
  ["#/reports?report=%E0", "Reports screen", "Báo cáo"], ["#/reports?filter=research", "Reports screen", "Báo cáo"],
  ["#/settings", "Settings screen", "Cài đặt"], ["#/settings?x=1", "Settings screen", "Cài đặt"],
  ["#/settingsx", "Today screen", "Hôm nay"], ["#/settings/x", "Today screen", "Hôm nay"],
])("hash %j shows %s and marks only %s", (hash, text, label) => {
  window.location.hash = hash;
  render(<App />);
  expect(screen.getByText(text)).toBeInTheDocument();
  expect(current().map((l) => l.getAttribute("aria-label"))).toEqual([label]);
  expect(current()[0]).toHaveAttribute("aria-current", "page");
});

test("the current item follows the hash", () => {
  render(<App />);
  go("#/replay");
  expect(screen.getByText("Backtest screen")).toBeInTheDocument();
  expect(current().map((l) => l.getAttribute("aria-label"))).toEqual(["Backtest"]);
});

const REDIRECTED: [string, string][] = [
  ["#/status", "#/control"], ["#/alerts", "#/"], ["#/control?section=reports", "#/reports"], ["#/control?report=a.md", "#/reports?report=a.md"],
  ["#/control?filter=morning", "#/reports?filter=morning"],
  ["#/control?section=reports&filter=ranking", "#/reports?filter=ranking"],
  ["#/control?report=VN30%20%26%2F%3F%23+a.md&section=run", "#/reports?report=VN30%20%26%2F%3F%23+a.md"],
  ["#/office", "#/"], ["#/office?room=market", "#/?section=market"], ["#/office?room=strategy", "#/?section=plan"],
  ["#/office?room=trading", "#/?section=holdings"], ["#/office?room=risk", "#/?section=alerts"],
  ["#/office?room=account", "#/account"], ["#/office?room=analysts", "#/reports?filter=research"],
  ["#/office?room=news", "#/reports?filter=research"], ["#/office?room=debate", "#/reports?filter=research"],
  ["#/office?room=x", "#/"], ["#/office?room=constructor", "#/"], ["#/office?room=%E0%A4%A", "#/"],
  ["#/office?room=risk&room=market", "#/?section=alerts"],
];

test.each(REDIRECTED)("old address %s redirects to %s, and Back does not return to it", (from, to) => {
  window.location.hash = from;
  const length = window.history.length;
  render(<App />);
  expect(window.location.hash).toBe(to);
  expect(window.history.length).toBe(length);
});

test.each(["", "#/", "#/control", "#/control?section=login", "#/reports", "#/chart/TCB", "#/officex", "#/?room=market"])("%j is not redirected", (hash) => {
  expect(redirectOf(hash)).toBeNull();
});

test.each(["TCB", "E1VFVN30"])("chart route %s renders Chart under Hôm nay", (code) => {
  window.location.hash = `#/chart/${code}`;
  render(<App />);
  expect(screen.getByRole("heading", { name: code })).toBeInTheDocument();
  expect(current().map((l) => l.getAttribute("aria-label"))).toEqual(["Hôm nay"]);
});

test("a chart goes back to whichever of Hôm nay, Tài khoản and Kết quả was open last, with the detail shown there", () => {
  window.location.hash = "#/chart/TCB";
  render(<App />);
  const back = () => screen.getByRole("link", { name: /^← / });
  expect(back()).toHaveAttribute("href", "#/");
  go("#/account");
  go("#/control");
  go("#/chart/TCB");
  expect(back()).toHaveTextContent("← Tài khoản");
  expect(back()).toHaveAttribute("href", "#/account");
  go("#/?symbol=TCB");
  go("#/chart/HDB");
  expect(back()).toHaveTextContent("← Hôm nay");
  go("#/results?advice=trim");
  go("#/reports");
  go("#/chart/HDB");
  go("#/chart/TCB");
  expect(back()).toHaveTextContent("← Kết quả");
  expect(back()).toHaveAttribute("href", "#/results?advice=trim");
});

test("switching the listing keeps the chart screen mounted, and an error clears with the next one", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.spyOn(console, "warn").mockImplementation(() => {});
  mounted.mockClear();
  window.location.hash = "#/chart/TCB";
  render(<App />);
  go("#/chart/HDB");
  expect(screen.getByRole("heading", { name: "HDB" })).toBeInTheDocument();
  expect(mounted).toHaveBeenCalledTimes(1);
  go("#/chart/BOOM");
  expect(screen.getByText(/Có lỗi khi hiển thị trang này/)).toBeInTheDocument();
  go("#/chart/TCB");
  expect(screen.getByRole("heading", { name: "TCB" })).toBeInTheDocument();
  vi.restoreAllMocks();
});

test.each(NAV.map((i) => [i.label, i.href]))("picking %s goes to the top unless %s names a part", (label, href) => {
  window.location.hash = "#/replay";
  render(<App />);
  fireEvent.click(within(nav()).getByRole("link", { name: label }));
  expect(vi.mocked(window.scrollTo).mock.calls).toEqual(href.includes("?") ? [] : [[0, 0]]);
});

test("skip link focuses the content without changing the route", () => {
  window.location.hash = "#/control";
  render(<App />);
  fireEvent.click(screen.getByRole("link", { name: "Bỏ qua tới nội dung" }));
  expect(screen.getByRole("main")).toHaveFocus();
  expect(window.location.hash).toBe("#/control");
});

test("the status line opens the content, and only the status is read", async () => {
  render(<App />);
  expect(await screen.findByText(/^Thứ Sáu 06\/11\/2026/)).toBeInTheDocument();
  expect(screen.getByRole("main").firstElementChild).toHaveClass("status-line");
  expect(vi.mocked(fetch).mock.calls.map((c) => c[0])).toEqual(["/api/status"]);
});
