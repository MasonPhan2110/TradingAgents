import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import AlertBar from "./AlertBar";
import { NewsProvider, useNews } from "./news";
import type { Alert, Overview } from "./api";
import { overview, tile } from "./fixtures";

const shell = vi.hoisted(() => ({ kill: false }));
vi.mock("./status", () => ({ useStatus: () => ({ status: { kill: shell.kill } }) }));

const alert = (more: Partial<Alert> = {}): Alert => ({
  at: "13:14", level: "watch", symbol: "TCB", kind: "stop", message: "m", ...more,
});
const data = (alerts: Alert[], more: Partial<Overview> = {}): Overview => ({
  ...overview, now: "2026-11-06T13:14:30+07:00", alerts,
  tiles: [tile({ symbol: "TCB", held: true, todo: "sell" }), tile({ symbol: "HDB", held: true, todo: "sell" }),
    tile({ symbol: "ACB", todo: "buy" })],
  ...more,
});
let push: (value: Overview) => void = () => {};
function Feed() {
  const { take } = useNews();
  push = (value) => act(() => take(value));
  return null;
}
/** The first value is the page's first data; each later one is a push. */
const run = (...values: Overview[]) => {
  render(<NewsProvider><Feed /><AlertBar /><main id="main" tabIndex={-1} /></NewsProvider>);
  values.forEach((v) => push(v));
};
const bar = () => screen.queryByRole("region", { name: "Cảnh báo mới" });
const close = () => screen.getByRole("button", { name: "Đóng cảnh báo mới" });

afterEach(() => {
  cleanup();
  shell.kill = false;
  window.location.hash = "";
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test.each(["in_zone", "buy_under_stop"])("with KILL on, a %s alert of a pick to buy stays out of the bar", (kind) => {
  shell.kill = true;
  run(data([]), data([alert({ symbol: "ACB", kind, level: "info" })]));
  expect(bar()).toBeNull();
});

test("with KILL off, the same alert joins the bar", () => {
  run(data([]), data([alert({ symbol: "ACB", kind: "in_zone", level: "info" })]));
  expect(bar()).toHaveTextContent("ACB vừa vào vùng mua");
});

test("two index alerts new at once: one entry for the index, announced once", () => {
  run(data([]), data([
    alert({ symbol: "VNINDEX", kind: "fall", level: "action", at: "13:14" }),
    alert({ symbol: "VNINDEX", kind: "cross_cut", level: "action", at: "13:10" }),
  ]));
  expect(screen.getAllByRole("link", { name: /VNINDEX/ })).toHaveLength(1);
  expect(screen.getByRole("status").textContent).toBe("Cảnh báo mới: VNINDEX vừa giảm mạnh lúc 13:14");
});

test("a later index alert takes the older one's place in the bar", () => {
  const older = alert({ symbol: "VNINDEX", kind: "cross_cut", level: "action", at: "10:00" });
  const fresh = alert({ symbol: "VNINDEX", kind: "fall", level: "action", at: "13:14" });
  run(data([]), data([older]), data([fresh, older]));
  expect(bar()).toHaveTextContent("VNINDEX vừa giảm mạnh lúc 13:14");
  expect(bar()).not.toHaveTextContent("vượt ngưỡng");
});

test("an alert that does not join the bar is not announced", () => {
  const stop = alert({ level: "action" });
  run(data([]), data([stop]), data([{ ...stop, active: false }, alert({ kind: "move", level: "info" })]));
  expect(screen.getByRole("status").textContent).toContain("cần quyết định");
  expect(screen.getByRole("status").textContent).not.toContain("biến động mạnh");
});

test("a new day takes only its own alerts", () => {
  run(data([]), data([alert()]), data([alert({ symbol: "HDB" })], { day: "2026-11-09", now: "2026-11-09T13:14:30+07:00" }));
  expect(bar()).toHaveTextContent("HDB");
  expect(bar()).not.toHaveTextContent("TCB");
});

test("a focused listing keeps the focus when its alert is replaced by a more serious one", () => {
  run(data([]), data([alert()]));
  screen.getByRole("link", { name: /TCB/ }).focus();
  push(data([alert({ level: "action" }), alert()]));
  expect(document.activeElement).toBe(screen.getByRole("link", { name: "TCB" }));
});

test("when an update removes the focused link, the focus goes to 'Đóng'", () => {
  run(data([]), data([alert()]));
  screen.getByRole("link", { name: /TCB/ }).focus();
  push(data([alert()], { tiles: [] }));
  expect(document.activeElement).toBe(close());
});

test("a focused link kept by a push keeps the focus", () => {
  run(data([]), data([alert()]));
  const link = screen.getByRole("link", { name: /TCB/ });
  link.focus();
  push(data([alert({ symbol: "HDB", level: "action" }), alert()]));
  expect(document.activeElement).toBe(link);
});

test.each(["link", "button"])("when a new day removes the bar under the focused %s, the focus goes to #main", (role) => {
  run(data([]), data([alert()]));
  screen.getByRole(role).focus();
  push(data([], { day: "2026-11-09" }));
  expect(bar()).toBeNull();
  expect(document.activeElement?.id).toBe("main");
});

const layout = (native: boolean) => {
  vi.stubGlobal("CSS", { supports: () => native });
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(57);
  vi.stubGlobal("scrollY", 400);
  const scrollBy = vi.fn();
  const scrollTo = vi.fn();
  vi.stubGlobal("scrollBy", scrollBy);
  vi.stubGlobal("scrollTo", scrollTo);
  return { scrollBy, scrollTo };
};

test("a browser that anchors the scroll itself is never scrolled by the bar", () => {
  const { scrollBy, scrollTo } = layout(true);
  run(data([]), data([alert()]), data([alert()]), data([alert(), alert({ symbol: "HDB" })]));
  fireEvent.click(close());
  expect(scrollBy).not.toHaveBeenCalled();
  expect(scrollTo).not.toHaveBeenCalled();
});

test("a browser without scroll anchoring is scrolled only by the bar's own change of height", () => {
  const { scrollBy } = layout(false);
  run(data([]), data([alert()]));
  expect(scrollBy.mock.calls).toEqual([[0, 57]]);
  push(data([alert()]));
  expect(scrollBy).toHaveBeenCalledTimes(1);
  fireEvent.click(close());
  expect(scrollBy.mock.calls).toEqual([[0, 57], [0, -57]]);
});

test("the bar's height is published for what must stay clear of it, and cleared with the bar", () => {
  layout(true);
  run(data([]), data([alert()]));
  expect(document.documentElement.style.getPropertyValue("--alert-height")).toBe("57px");
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(0);
  fireEvent.click(close());
  expect(document.documentElement.style.getPropertyValue("--alert-height")).toBe("0px");
});

test.each(["near_stop", "move"])("a stop raised in the same minute as a %s of the same level takes its place and is announced", (kind) => {
  const first = alert({ kind });
  run(data([]), data([first]), data([alert(), first]));
  expect(bar()).toHaveTextContent("TCB vừa xuống dưới cắt lỗ lúc 13:14");
  expect(screen.getByRole("status").textContent).toBe("Cảnh báo mới: TCB vừa xuống dưới cắt lỗ lúc 13:14");
});
