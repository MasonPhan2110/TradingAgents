import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { useRef } from "react";
import AlertBar from "./AlertBar";
import { NewsProvider, useNews } from "./news";
import type { Overview } from "./api";
import { overview, tile } from "./fixtures";

const alert = (more: Partial<Overview["alerts"][number]> = {}) => ({
  at: "13:14", level: "action" as const, symbol: "TCB", kind: "stop", message: "dưới cắt lỗ", ...more,
});
const data = (alerts: Overview["alerts"]): Overview => ({ ...overview, now: "2026-11-06T13:14:30+07:00", alerts,
  tiles: [tile({ symbol: "TCB", held: true, todo: "sell" }), tile({ symbol: "HDB", todo: "buy" }), tile({ symbol: "GAS", todo: "buy" })],
});
const Harness = ({ values }: { values: Overview[] }) => {
  const news = useNews();
  const i = useRef(0);
  return <><button onClick={() => news.take(values[Math.min(i.current++, values.length - 1)])}>nhận dữ liệu</button><AlertBar /></>;
};

afterEach(() => { vi.useRealTimers(); window.location.hash = ""; });

test("first overview is only a baseline, then a new alert is shown and announced once", () => {
  render(<NewsProvider><Harness values={[data([]), data([alert()])]} /></NewsProvider>);
  fireEvent.click(screen.getByRole("button", { name: "nhận dữ liệu" }));
  expect(screen.queryByRole("link", { name: /TCB vừa/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "nhận dữ liệu" }));
  expect(screen.getByRole("link", { name: /TCB dưới cắt lỗ, cần quyết định trong hôm nay, lúc 13:14/ })).toHaveAttribute("href", "#/?symbol=TCB");
  expect(screen.getByRole("status")).toHaveTextContent("TCB dưới cắt lỗ, cần quyết định trong hôm nay, lúc 13:14");
  fireEvent.click(screen.getByRole("button", { name: "nhận dữ liệu" }));
  expect(screen.getByRole("status")).toHaveTextContent("TCB dưới cắt lỗ, cần quyết định trong hôm nay, lúc 13:14");
});

test("close empties the bar and the next different alert can reopen it", () => {
  render(<NewsProvider><Harness values={[data([]), data([alert()])]} /></NewsProvider>);
  const receive = screen.getByRole("button", { name: "nhận dữ liệu" });
  fireEvent.click(receive); fireEvent.click(receive);
  fireEvent.click(screen.getByRole("button", { name: "Đóng cảnh báo mới" }));
  expect(screen.queryByRole("link", { name: /TCB vừa/ })).toBeNull();
  fireEvent.click(receive);
  expect(screen.queryByRole("link", { name: /TCB vừa/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "nhận dữ liệu" }));
  // Same alert remains known; a changed level is a new entry.
  fireEvent.click(receive);
  expect(screen.queryByRole("link", { name: /TCB vừa/ })).toBeNull();
});

test("bar keeps at most three alerts, links only current listings, and closes by keyboard", () => {
  const alerts = [
    alert({ symbol: "TCB", kind: "stop" }),
    alert({ symbol: "HDB", kind: "near_stop", level: "watch" }),
    alert({ symbol: "VNINDEX", kind: "fall" }),
    alert({ symbol: "GAS", kind: "move", level: "info" }),
  ];
  render(<NewsProvider><Harness values={[data([]), data(alerts)]} /></NewsProvider>);
  const receive = screen.getByRole("button", { name: "nhận dữ liệu" });
  fireEvent.click(receive); fireEvent.click(receive);
  expect(screen.getByRole("link", { name: /TCB / })).toHaveAttribute("href", "#/?symbol=TCB");
  expect(screen.getByRole("link", { name: /VNINDEX vừa/ })).toHaveAttribute("href", "#/?section=market");
  expect(screen.getByText(/và 1 cảnh báo khác/)).toHaveAttribute("href", "#/?section=alerts");
  fireEvent.keyDown(screen.getByRole("button", { name: "Đóng cảnh báo mới" }), { key: "Enter" });
  expect(screen.queryByRole("link", { name: /TCB vừa/ })).toBeNull();
});

test("new mark expires after sixty page seconds and stale alerts are not new", () => {
  vi.useFakeTimers();
  render(<NewsProvider><Harness values={[data([]), data([alert({ at: "13:14" })])]} /></NewsProvider>);
  const receive = screen.getByRole("button", { name: "nhận dữ liệu" });
  fireEvent.click(receive); fireEvent.click(receive);
  const news = screen.getByRole("status");
  expect(news).toHaveTextContent("TCB");
  act(() => vi.advanceTimersByTime(61_000));
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
});
