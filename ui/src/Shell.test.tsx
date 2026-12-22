import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, test, expect, vi } from "vitest";
import App from "./App";
import { office, status } from "./fixtures";
import ThemeButton from "./ThemeButton";
import TopbarInfo from "./TopbarInfo";
// @ts-ignore: no @types/node in this project; vitest strips CSS imports, so the sheet is read from disk
import { readFileSync } from "node:fs";

declare const __dirname: string;
const css: string = readFileSync(`${__dirname}/styles.css`, "utf8");

vi.mock("./Office", () => ({ default: () => <div>Office screen</div> }));
vi.mock("./Dashboard", () => ({ default: () => <div>Dashboard screen</div> }));
vi.mock("./Control", () => ({ default: () => <div>Control screen</div> }));
vi.mock("./Replay", () => ({ default: () => <div>Backtest screen</div> }));
vi.mock("./Account", () => ({ default: () => <div>Account screen</div> }));
vi.mock("./Chart", () => ({ default: ({ symbol }: { symbol: string }) => <h1>Chart of {symbol}</h1> }));

const ok = (body: unknown) =>
  Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) } as Response);

beforeEach(() => {
  window.location.hash = "#/";
  localStorage.clear();
  vi.stubGlobal("fetch", vi.fn((url: unknown) => ok(url === "/api/status" ? status : office)));
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const nav = () => screen.getByRole("navigation", { name: "Các màn" });
const box = () => screen.getByRole("combobox", { name: "Tìm màn hoặc mã" });

test.each(["", "#/", "#/control", "#/replay", "#/account", "#/chart/TCB"])(
  "menu, search, theme button and status line are on %j", (hash) => {
    window.location.hash = hash;
    render(<App />);
    expect(within(nav()).getAllByRole("link")).toHaveLength(6);
    expect(screen.getByRole("button", { name: "Tìm màn, mã" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Giao diện:/ })).toBeInTheDocument();
    expect(screen.getByRole("main").querySelector(".status-line")).not.toBeNull();
  });

test.each([
  ["#/status", "Control screen"], ["#/alerts", "Dashboard screen"], ["#/reports", "Control screen"],
])("old hash %s ends on the new screen", async (from, text) => {
  window.location.hash = from;
  render(<App />);
  expect(await screen.findByText(text)).toBeInTheDocument();
});

test("the search reaches a code from the app: Ctrl+K, type, Enter", async () => {
  render(<App />);
  fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
  fireEvent.change(box(), { target: { value: "tcb" } });
  fireEvent.keyDown(box(), { key: "Enter" });
  expect(await screen.findByRole("heading", { name: "Chart of TCB" })).toBeInTheDocument();
});

test("top bar info shows the LLM provider, its models and the host", async () => {
  render(<TopbarInfo />);
  const pill = await screen.findByText("LLM: anthropic");
  expect(pill).toHaveAttribute("title", "Mô hình LLM — sâu: claude-opus-5-5, nhanh: claude-sonnet-5-5");
  expect(screen.getByText(office.host)).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith("/api/office");
});

test("top bar info: a null provider and missing models are dashes", async () => {
  vi.stubGlobal("fetch", vi.fn(() => ok({ ...office, llm: { provider: null, deep: null, quick: "q" } })));
  render(<TopbarInfo />);
  await screen.findByText(office.host);
  expect(screen.getByText("LLM: —")).toHaveAttribute("title", "Mô hình LLM — sâu: —, nhanh: q");
});

test("the LLM label's accessible name is its tooltip", async () => {
  render(<TopbarInfo />);
  expect(await screen.findByText("LLM: anthropic")).toHaveAttribute(
    "aria-label", "Mô hình LLM — sâu: claude-opus-5-5, nhanh: claude-sonnet-5-5");
});

test("a rejected request shows LLM: —", async () => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
  render(<TopbarInfo />);
  await act(async () => {});
  expect(screen.getByText("LLM: —")).toHaveAttribute("title", "Chưa đọc được cấu hình LLM");
});

test("top bar info reloads every 60s only while visible, and stops after unmount", async () => {
  vi.useFakeTimers();
  const state = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  const { unmount } = render(<TopbarInfo />);
  const tick = () => act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(fetch).toHaveBeenCalledTimes(1);
  await tick();
  expect(fetch).toHaveBeenCalledTimes(2);
  state.mockReturnValue("hidden");
  await tick();
  expect(fetch).toHaveBeenCalledTimes(2);
  unmount();
  expect(vi.getTimerCount()).toBe(0);
});

test("blocked storage: the theme still starts dark and cycles", () => {
  const blocked = () => { throw new Error("blocked"); };
  vi.stubGlobal("localStorage", { getItem: blocked, setItem: blocked });
  render(<ThemeButton />);
  expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  fireEvent.click(screen.getByRole("button"));
  expect(document.documentElement).toHaveAttribute("data-theme", "light");
});

test("AC-13: the shortcut works with an upper-case K (Caps Lock or Shift)", () => {
  render(<App />);
  expect(fireEvent.keyDown(document.body, { key: "K", ctrlKey: true })).toBe(false);
  expect(box()).toHaveFocus();
});

test("AC-15: the theme choice survives a screen change and a fresh mount", async () => {
  const { unmount } = render(<App />);
  fireEvent.click(screen.getByRole("button", { name: /^Giao diện:/ }));
  fireEvent.click(within(nav()).getByRole("link", { name: "Tác vụ và hệ thống" }));
  expect(await screen.findByText("Control screen")).toBeInTheDocument();
  expect(document.documentElement).toHaveAttribute("data-theme", "light");
  unmount();
  render(<App />);
  expect(screen.getByRole("button", { name: /^Giao diện: Sáng\./ })).toBeInTheDocument();
});

test("AC-16 / UX-14: the skip link comes first", () => {
  const { container } = render(<App />);
  expect(container.querySelector("a[href], button, input")).toHaveTextContent("Bỏ qua tới nội dung");
});

describe("styles.css", () => {
  const sheet = css.replace(/\/\*[\s\S]*?\*\//g, "");
  /** The body of the block that starts at `head`, nested rules included. */
  const block = (head: string) => {
    const start = sheet.indexOf(`${head} {`);
    expect(start, head).toBeGreaterThanOrEqual(0);
    let depth = 0;
    for (let i = sheet.indexOf("{", start); i < sheet.length; i++) {
      if (sheet[i] === "{") depth++;
      if (sheet[i] === "}" && --depth === 0) return sheet.slice(sheet.indexOf("{", start) + 1, i);
    }
    throw new Error(`unclosed ${head}`);
  };
  const vars = (body: string) =>
    Object.fromEntries([...body.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]));

  const names = ["bg", "panel", "panel-2", "line", "line-strong", "text", "text-2", "muted", "up", "down", "flat",
    "accent", "info", "accent-bg", "warn", "warn-bg", "bad-bg", "on-warn",
    "floor", "floor-line", "wall", "room-floor", "desk", "screen", "board-bg"];
  const palette = (values: string) =>
    Object.fromEntries(values.split(" ").map((v, i) => [`--${names[i]}`, `#${v}`]));
  const dark = palette("15181b 1c2024 272c32 30363c 68737e e9ebed b4bbc2 9da6af 4cc38a ff7587 e8d05a " +
    "8fb3ff 8fb3ff 2a3a5c ff9f47 33271b 33271b 1d1206 " +
    "15130f 221f19 5b5243 1f1b15 6e5a3c 2c4a68 060606");
  const light = palette("f5f6f7 ffffff e5e8eb d6dbdf 7f8992 15181b 465058 566069 0b7547 c01f3d 756000 " +
    "2354c4 2354c4 d3dffb a34700 ffecd8 ffecd8 ffffff " +
    "e6e1d6 d6cfc0 857a68 faf6ee c4a274 3d5f84 161513");

  test("theme blocks hold the values of the redesign palette", () => {
    expect(vars(block('[data-theme="dark"]'))).toEqual(dark);
    expect(vars(block('[data-theme="light"]'))).toEqual(light);
    expect(vars(block(":root:not([data-theme])"))).toEqual(light);
    expect(vars(block("@media (prefers-color-scheme: dark)"))).toEqual(dark);
    expect(sheet).not.toContain("--room-side");
  });

  test("the font is Source Sans 3 and the scale variables are declared at :root", () => {
    const root = block(":root");
    expect(root).toContain('font-family: "Source Sans 3", "Segoe UI", system-ui, sans-serif;');
    expect(root).toContain("font-size: 14px;");
    expect(vars(root)).toEqual(Object.fromEntries([
      ...[12, 13, 15, 17, 22, 28, 32].map((px, i) => [`--fs-${i + 1}`, `${px}px`]),
      ...[4, 8, 12, 16, 24, 32].map((px, i) => [`--sp-${i + 1}`, `${px}px`]),
      ["--r-1", "2px"], ["--r-2", "4px"],
    ]));
  });

  const phone = () => block("@media (max-width: 760px)");

  test("a 208px side rail, and no drawer or top bar left", () => {
    expect(block(".shell")).toContain("grid-template-columns: 208px minmax(0, 1fr)");
    expect(sheet).not.toMatch(/\.(topbar|scrim|only-narrow|sidebar)\b/);
  });

  test("up to 760px the menu sticks to the bottom under the room panel, with 44px targets", () => {
    const nav = /\.nav \{([^}]*)\}/.exec(phone())![1];
    expect(nav).toMatch(/position: fixed;[\s\S]*bottom: 0/);
    expect(Number(/z-index: (\d+)/.exec(nav)![1])).toBeLessThan(40);
    expect(phone()).toMatch(/\.nav-item \{[^}]*min-height: 44px/);
    expect(phone()).toMatch(/\.nav-item\.wide-only \{ display: none/);
    expect(phone()).toMatch(/\.content \{[^}]*calc\(54px \+ env\(safe-area-inset-bottom\)/);
  });

  test("the current item is marked in both menus", () => {
    expect(sheet).toMatch(/\.nav-item\[aria-current="page"\] \{[^}]*background: var\(--panel-2\)/);
    expect(phone()).toMatch(/\.nav-item\[aria-current="page"\] \{ border-top-color: var\(--text\)/);
  });

  test("the search popup sits in a layer above the content and the bottom menu", () => {
    expect(block(".rail-inner")).toMatch(/position: sticky[\s\S]*z-index: 30/);
    expect(phone()).toMatch(/\.rail \{ position: relative; z-index: 30/);
    const z = (body: string, selector: RegExp) => Number(new RegExp(`${selector.source} \\{[^}]*?z-index: (\\d+)`).exec(body)![1]);
    expect(z(sheet, /\.search-pop/)).toBeGreaterThan(z(phone(), /\.nav/));
  });

  test("the focused skip link is above every shell layer and the room panel", () => {
    const layers = [...sheet.matchAll(/z-index: (\d+)/g)].map((m) => Number(m[1]));
    const skip = Number(/\.skip-link:focus \{[^}]*z-index: (\d+)/.exec(sheet)![1]);
    expect(layers.filter((n) => n >= skip)).toEqual([skip]);
  });

  test("status line: wrapping, warnings in the warning colour", () => {
    expect(block(".status-line")).toMatch(/display: flex; flex-wrap: wrap; gap:/);
    expect(block(".status-line .warn")).toContain("color: var(--warn)");
  });

  test("banners and run strip: warning colours, long text wraps, a finger-sized strip on phones", () => {
    expect(block(".banner-bar")).toMatch(/flex-wrap: wrap[\s\S]*color: var\(--warn\)/);
    expect(block(".banner-bar")).toContain("background: var(--warn-bg)");
    expect(block(".banner-bar")).toContain("border-bottom: 1px solid var(--warn)");
    expect(block(".banner-bar > span")).toMatch(/min-width: 0[\s\S]*overflow-wrap: anywhere/);
    expect(block(".run-strip")).toMatch(/min-height: 42px[\s\S]*background: var\(--accent-bg\)[\s\S]*overflow-wrap: anywhere/);
    expect(block(".run-strip.done")).toContain("background: var(--panel-2)");
    expect(block(".run-strip.error")).toMatch(/background: var\(--warn-bg\); color: var\(--warn\)/);
    expect(phone()).toMatch(/\.run-strip \{[^}]*min-height: 46px/);
    // both sit in the page flow, so neither can cover the bottom menu
    expect(sheet).not.toMatch(/\.(banner-bar|run-strip)[^{]*\{[^}]*position: (fixed|sticky)/);
  });

  test("a deep-linked row is never tinted with --accent-bg behind up/down text", () => {
    expect(block("@keyframes deep-row")).toContain("var(--panel-2)");
    expect(sheet).not.toMatch(/tr\.deep-target > td \{[^}]*accent-bg/);
  });

  test("1400px content and a visible focus", () => {
    expect(block(".content")).toContain("max-width: 1400px");
    expect(sheet).toMatch(/\.icon-btn:focus-visible[^{]*\{ outline: 2px solid var\(--accent\)/);
  });
});
