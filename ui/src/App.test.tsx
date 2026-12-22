import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, test, expect, vi } from "vitest";
import App from "./App";
import { office, status } from "./fixtures";
import { NAV } from "./nav";

vi.mock("./Office", () => ({ default: () => <div>Office screen</div> }));
vi.mock("./Dashboard", () => ({ default: () => <div>Dashboard screen</div> }));
vi.mock("./Control", () => ({ default: () => <div>Control screen</div> }));
vi.mock("./Replay", () => ({ default: () => <div>Backtest screen</div> }));
vi.mock("./Account", () => ({ default: () => <div>Account screen</div> }));
vi.mock("./Chart", () => ({ default: ({ symbol }: { symbol: string }) => <h1>{symbol}</h1> }));

const answer = (url: unknown) => Promise.resolve(
  { ok: true, status: 200, json: () => Promise.resolve(url === "/api/status" ? status : office) } as Response);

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
    ["#/control?section=reports", "Báo cáo", "Báo cáo"], ["#/replay", "Backtest", "Backtest"],
    ["#/control", "Tác vụ và hệ thống", "Tác vụ"], ["#/office", "Văn phòng AI", null]]);
  render(<App />);
  const links = within(nav()).getAllByRole("link");
  expect(links.map((l) => l.getAttribute("href"))).toEqual(NAV.map((i) => i.href));
  expect(links.map((l) => l.getAttribute("aria-label"))).toEqual(NAV.map((i) => i.label));
  expect(links.map((l) => l.querySelector(".nav-short")?.textContent ?? null)).toEqual(NAV.map((i) => i.short));
  expect(links.map((l) => l.classList.contains("wide-only"))).toEqual(NAV.map((i) => i.short === null));
});

const current = () => within(nav()).getAllByRole("link").filter((l) => l.hasAttribute("aria-current"));

test.each([
  ["", "Dashboard screen", "Hôm nay"], ["#/xyz", "Dashboard screen", "Hôm nay"],
  ["#/?section=alerts", "Dashboard screen", "Hôm nay"], ["#/?symbol=FPT", "Dashboard screen", "Hôm nay"],
  ["#/account", "Account screen", "Tài khoản"],
  ["#/replay", "Backtest screen", "Backtest"], ["#/office?room=risk", "Office screen", "Văn phòng AI"],
  ["#/control", "Control screen", "Tác vụ và hệ thống"], ["#/control?section=run", "Control screen", "Tác vụ và hệ thống"],
  ["#/control?section=login", "Control screen", "Tác vụ và hệ thống"],
  ["#/control?section=reports", "Control screen", "Báo cáo"], ["#/control?report=a.md", "Control screen", "Báo cáo"],
  ["#/control?report=%E0", "Control screen", "Báo cáo"], ["#/control?filter=research", "Control screen", "Báo cáo"],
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

test.each([["#/status", "#/control"], ["#/alerts", "#/"], ["#/reports", "#/control?section=reports"]])(
  "old hash %s redirects to %s", (from, to) => {
    window.location.hash = from;
    render(<App />);
    expect(window.location.hash).toBe(to);
  });

test.each(["TCB", "E1VFVN30"])("chart route %s renders Chart under Hôm nay", (code) => {
  window.location.hash = `#/chart/${code}`;
  render(<App />);
  expect(screen.getByRole("heading", { name: code })).toBeInTheDocument();
  expect(current().map((l) => l.getAttribute("aria-label"))).toEqual(["Hôm nay"]);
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

test("the status line opens the content, and nothing reads /api/office", async () => {
  render(<App />);
  expect(await screen.findByText(/^Thứ Sáu 06\/11\/2026/)).toBeInTheDocument();
  expect(screen.getByRole("main").firstElementChild).toHaveClass("status-line");
  expect(vi.mocked(fetch).mock.calls.map((c) => c[0])).toEqual(["/api/status"]);
});
