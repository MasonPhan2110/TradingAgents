import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, test, expect, vi } from "vitest";
import PageSearch, { suggest } from "./PageSearch";

beforeEach(() => {
  window.location.hash = "#/";
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => { vi.unstubAllGlobals(); });

const opener = () => screen.getByRole("button", { name: "Tìm màn, mã" });
const box = () => screen.getByRole("combobox", { name: "Tìm màn hoặc mã" });
const gone = () => {
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(opener()).toHaveAttribute("aria-expanded", "false");
};
const open = () => fireEvent.click(opener());
const type = (value: string) => fireEvent.change(box(), { target: { value } });
const options = () => screen.queryAllByRole("option").map((o) => o.querySelector("span")?.textContent ?? o.textContent);
const press = (key: string) => fireEvent.keyDown(box(), { key });
const PAGES = ["Hôm nay", "Tài khoản", "Báo cáo", "Kết quả", "Backtest", "Tác vụ và hệ thống", "Cài đặt"];

test("the button opens the box, focuses it and lists the screens", () => {
  render(<PageSearch />);
  expect(opener()).toHaveTextContent("Tìm màn, mã");
  gone();
  open();
  expect(opener()).toHaveAttribute("aria-expanded", "true");
  expect(box()).toHaveFocus();
  expect(box()).toHaveAttribute("aria-expanded", "true");
  expect(box()).toHaveAttribute("aria-controls", screen.getByRole("listbox").id);
  expect(options()).toEqual(PAGES);
  expect(screen.getAllByRole("option")[0]).toHaveTextContent("Màn");
});

test.each([{ ctrlKey: true }, { metaKey: true }])("%o+K opens the box, and reselects its text when open", (mod) => {
  render(<><input aria-label="other" /><PageSearch /></>);
  const other = screen.getByLabelText("other");
  other.focus();
  expect(fireEvent.keyDown(other, { key: "k", ...mod })).toBe(false);
  expect(box()).toHaveFocus();
  type("back");
  // focus leaving the box closes it, so "open but not in the input" means on its own close button
  const close = screen.getByRole("button", { name: "Đóng" });
  act(() => close.focus());
  fireEvent.keyDown(close, { key: "k", ...mod });
  const input = box() as HTMLInputElement;
  expect(input).toHaveFocus();
  expect([input.selectionStart, input.selectionEnd]).toEqual([0, 4]);
});

test("matching ignores case and Vietnamese marks, screens before the code", () => {
  expect(suggest("hpg")).toEqual([{ href: "#/chart/HPG", label: "HPG", hint: "Chi tiết mã" }]);
  expect(suggest("bao").map((s) => s.label)).toEqual(["Báo cáo", "BAO"]);
  expect(suggest("TAI").map((s) => s.label)).toEqual(["Tài khoản", "TAI"]);
  expect(suggest("tac vu").map((s) => s.label)).toEqual(["Tác vụ và hệ thống"]);
  expect(suggest("  ").map((s) => s.label)).toEqual(PAGES);
});

test("the search offers the results screen", () => {
  expect(suggest("ket qua")).toEqual([{ href: "#/results", label: "Kết quả", hint: "Màn" }]);
});

test("the search offers the settings page", () => {
  expect(suggest("cai").map((s) => s.label)).toEqual(["Cài đặt", "CAI"]);
  expect(suggest("cai")[0]).toMatchObject({ hint: "Màn", href: "#/settings" });
});

test.each([
  ["t", false], ["tc", true], ["tcb", true], ["e1vfv", true], ["abcdef", false], ["t-b", false], [" tcb ", true],
])("code suggestion for %j: %s", (query, offered) => {
  const last = suggest(query).at(-1);
  expect(last?.href.startsWith("#/chart/") ?? false).toBe(offered);
  if (offered) expect(last?.href).toBe(`#/chart/${query.trim().toUpperCase()}`);
});

test("Enter opens the first suggestion and closes the box", () => {
  render(<PageSearch />);
  open();
  type("tac vu");
  expect(screen.getByText("1 gợi ý")).toHaveAttribute("aria-live", "polite");
  press("Enter");
  expect(window.location.hash).toBe("#/control");
  gone();
  open();
  expect(box()).toHaveValue("");
});

test("arrows move the selection and wrap; Enter opens the selected one", () => {
  render(<PageSearch />);
  open();
  type("tai");
  const selected = () => screen.getAllByRole("option").map((o) => o.getAttribute("aria-selected"));
  expect(selected()).toEqual(["true", "false"]);
  press("ArrowDown");
  expect(selected()).toEqual(["false", "true"]);
  expect(box()).toHaveAttribute("aria-activedescendant", "search-opt-1");
  press("ArrowDown");
  expect(selected()).toEqual(["true", "false"]);
  press("ArrowUp");
  press("Enter");
  expect(window.location.hash).toBe("#/chart/TAI");
});

test("clicking a suggestion opens it and closes the box", () => {
  render(<PageSearch />);
  open();
  type("back");
  expect(options()).toEqual(["Backtest", "BACK"]);
  fireEvent.click(screen.getAllByRole("option")[0]);
  expect(window.location.hash).toBe("#/replay");
  gone();
});

test.each([
  ["Escape", () => press("Escape")],
  ["Escape on the close button", () => fireEvent.keyDown(screen.getByRole("button", { name: "Đóng" }), { key: "Escape" })],
  ["the close button", () => fireEvent.click(screen.getByRole("button", { name: "Đóng" }))],
  ["the search button", () => open()],
])("%s closes, clears and returns the focus to the button", (_, close) => {
  render(<PageSearch />);
  open();
  type("back");
  close();
  gone();
  expect(opener()).toHaveFocus();
  open();
  expect(box()).toHaveValue("");
});

test.each([
  ["backtest", "#/replay", true], ["hpg", "#/chart/HPG", true], ["bao cao", "#/reports", true],
])("choosing %j goes to %s, to the top: %s", (query, href, top) => {
  render(<PageSearch />);
  open();
  type(query);
  press("Enter");
  expect(window.location.hash).toBe(href);
  expect(vi.mocked(window.scrollTo).mock.calls).toEqual(top ? [[0, 0]] : []);
});

test("tabbing out closes the box and leaves the focus where it went", () => {
  render(<><PageSearch /><button type="button">next</button></>);
  open();
  const close = screen.getByRole("button", { name: "Đóng" });
  act(() => close.focus());
  expect(box()).toBeInTheDocument();
  const next = screen.getByRole("button", { name: "next" });
  act(() => next.focus());
  gone();
  expect(next).toHaveFocus();
});

test("a press outside closes the box, one inside does not", () => {
  render(<><p>outside</p><PageSearch /></>);
  open();
  fireEvent.pointerDown(box());
  expect(box()).toBeInTheDocument();
  fireEvent.pointerDown(screen.getByText("outside"));
  gone();
});

test("nothing found: one disabled row, and Enter does nothing", () => {
  render(<PageSearch />);
  open();
  type("không có trang");
  const [row, ...rest] = screen.getAllByRole("option");
  expect(rest).toHaveLength(0);
  expect(row).toHaveTextContent("Không tìm thấy màn hay mã nào.");
  expect(row).toHaveAttribute("aria-disabled", "true");
  expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent("Không tìm thấy màn hay mã nào.");
  press("Enter");
  expect(window.location.hash).toBe("#/");
  expect(box()).toHaveValue("không có trang");
});
