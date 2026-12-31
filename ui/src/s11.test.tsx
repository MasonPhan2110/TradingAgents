import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import Distances from "./Distances";
import { held, overview } from "./fixtures";

afterEach(cleanup);

const order = () => within(screen.getByRole("list")).getAllByRole("listitem").map((r) => r.getAttribute("data-symbol"));
const item = (symbol: string) => within(screen.getByRole("list")).getAllByRole("listitem").find((r) => r.dataset.symbol === symbol)!;

test("a fast price update does not reorder distances until the slow scan changes", () => {
  const view = render(<Distances real={held} assumed={null} overview={{ ...overview, scan: { ...overview.scan, last_ok: "13:14" } }} />);
  expect(order()).toEqual(["VCB", "FPT", "HPG", "MWG", "TCB"]);
  const live = { ...held, rows: held.rows.map((r) => r.symbol === "VCB" ? { ...r, price: 58000 } : r) };
  view.rerender(<Distances real={live} assumed={null} overview={{ ...overview, scan: { ...overview.scan, last_ok: "13:14" } }} />);
  expect(order()).toEqual(["VCB", "FPT", "HPG", "MWG", "TCB"]);
  view.rerender(<Distances real={live} assumed={null} overview={{ ...overview, scan: { ...overview.scan, last_ok: "13:16" } }} />);
  expect(order()).toEqual(["VCB", "FPT", "HPG", "MWG", "TCB"]);
});

test("fallback distance rows show their read time only when another listing is served", () => {
  const real = { ...held, rows: held.rows.map((r) => r.symbol === "VCB" ? { ...r, served: false, as_of: "2026-11-06 13:12" } : { ...r, served: true }) };
  render(<Distances real={real} assumed={null} overview={{ ...overview, scan: { ...overview.scan, fast: {
    running: true, at: "13:14", listings: { served: 4, total: 5 }, indices: { served: 0, total: 2 },
  } } }} />);
  expect(item("FPT")).not.toHaveTextContent("giá lúc 13:12");
  expect(item("VCB")).toHaveTextContent("giá lúc 13:12");
  fireEvent.click(screen.getByRole("button", { name: "Gần vùng mua trước" }));
  expect(order()).toEqual(["TCB", "FPT", "HPG", "MWG", "VCB"]);
});

test("an active stop alert marks a row even when its price is just above the stop", () => {
  const real = { ...held, rows: held.rows.map((r) => r.symbol === "VCB" ? { ...r, price: 59200 } : r) };
  render(<Distances real={real} assumed={null} overview={{ ...overview, alerts: [
    { symbol: "VCB", kind: "stop", level: "watch", at: "13:14", message: "gần cắt lỗ", active: true },
  ] }} />);
  expect(item("VCB")).toHaveClass("alerted");
});
