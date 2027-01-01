import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";
import type { Account, AccountRow } from "./api";
import Distances from "./Distances";
import { held, overview } from "./fixtures";

afterEach(cleanup);

const patch = (symbol: string, more: Partial<AccountRow>, a: Account = held): Account =>
  ({ ...a, rows: a.rows.map((r) => (r.symbol === symbol ? { ...r, ...more } : r)) });
const show = (real = held, assumed: Account | null = null) => render(<Distances real={real} assumed={assumed} />);
const rows = () => within(screen.getByRole("list")).getAllByRole("listitem");
const row = (symbol: string) => rows().find((r) => r.dataset.symbol === symbol)!;
const order = () => rows().map((r) => r.dataset.symbol);
const mark = (symbol: string, name: string) => row(symbol).querySelector<HTMLElement>(`.scale-${name}`)!;

test("UX-18: the order is computed from the account read after a slow scan", () => {
  const scanned = (last_ok: string) => ({ ...overview, scan: { ...overview.scan, last_ok } });
  const view = render(<Distances real={held} assumed={null} overview={scanned("13:14")} />);
  expect(order()[0]).toBe("VCB");
  // the overview of the new scan arrives first; the account is fetched after it
  view.rerender(<Distances real={held} assumed={null} overview={scanned("13:16")} />);
  view.rerender(<Distances real={patch("HPG", { price: 24900 })} assumed={null} overview={scanned("13:16")} />);
  expect(order()[0]).toBe("HPG");
});

test("UX-17: a price tick after a slow scan that left the account as it was keeps the order", () => {
  const scanned = (last_ok: string) => ({ ...overview, scan: { ...overview.scan, last_ok } });
  const view = render(<Distances real={held} assumed={null} overview={scanned("13:14")} />);
  const before = order();
  // the new scan's overview, then its account: the same figures as before
  view.rerender(<Distances real={held} assumed={null} overview={scanned("13:16")} />);
  view.rerender(<Distances real={{ ...held, rows: [...held.rows] }} assumed={null} overview={scanned("13:16")} />);
  // a later fast beat moves one price only
  view.rerender(<Distances real={patch("HPG", { price: 24900 })} assumed={null} overview={scanned("13:16")} />);
  expect(order()).toEqual(before);
});

test("UX-18: pressing the selected sort recomputes after a fast price change", () => {
  const scanned = { ...overview, scan: { ...overview.scan, last_ok: "13:14" } };
  const view = render(<Distances real={held} assumed={null} overview={scanned} />);
  const live = patch("HPG", { price: 24800 });
  view.rerender(<Distances real={live} assumed={null} overview={scanned} />);

  fireEvent.click(screen.getByRole("button", { name: "Gần cắt lỗ trước" }));

  expect(order()[0]).toBe("HPG");
});

test("UX-23: a fallback row says \"lúc HH:MM\", as design 2.5 words it", () => {
  const real = patch("VCB", { served: false, as_of: "2026-11-06 13:12" });
  render(<Distances real={real} assumed={null} overview={{ ...overview, scan: { ...overview.scan,
    fast: { running: true, at: "13:14", listings: { served: 4, total: 5 }, indices: { served: 0, total: 2 } } } }} />);
  expect(within(row("VCB")).getByText("lúc 13:12")).toBeInTheDocument();
});

test("UX-23: a fallback row priced from an earlier day's record never shows \"lúc\" without a time", () => {
  // signed out in the morning: the rows come from yesterday's record, whose as_of is a date only
  const real = patch("VCB", { served: false, as_of: "2026-11-05" });
  render(<Distances real={real} assumed={null} overview={{ ...overview, scan: { ...overview.scan,
    fast: { running: true, at: "09:14", listings: { served: 4, total: 5 }, indices: { served: 0, total: 2 } } } }} />);
  expect(row("VCB").textContent).not.toMatch(/lúc(?! \d\d:\d\d)/);
});

test("UX-23: a fallback row never shows another day's time as today's", () => {
  // an earlier day's close record that says when it was written
  const real = patch("VCB", { served: false, as_of: "2026-11-05T15:02" });
  render(<Distances real={real} assumed={null} overview={{ ...overview, scan: { ...overview.scan,
    fast: { running: true, at: "09:14", listings: { served: 4, total: 5 }, indices: { served: 0, total: 2 } } } }} />);
  expect(row("VCB").textContent).not.toContain("lúc");
});

test("a row", () => {
  show();
  const vcb = row("VCB");
  expect(within(vcb).getByRole("link", { name: "VCB" })).toHaveAttribute("href", "#/chart/VCB");
  for (const text of ["300 cp", "59.200", "−2,79%", "0,5%", "−780.000", "−4,21%", "−870.000"]) {
    expect(vcb).toHaveTextContent(text);
  }
  expect(vcb).not.toHaveClass("alerted");
});

test("the scale's name", () => {
  show();
  const name = "Giá 35.450, cắt lỗ 31.500, vùng mua 34.200–35.000, giá vốn 33.200, tham chiếu 35.100";
  expect(within(row("TCB")).getByRole("img")).toHaveAccessibleName(name);
  cleanup();
  show(held, patch("TCB", { price: 33678 }));
  expect(within(row("TCB")).getByRole("img")).toHaveAccessibleName(`${name}, giả định 33.678`);
});

test("levels off the scale stand at the edge with an arrow", () => {
  show(patch("TCB", { stop: 35450 / 2, cost: 71000, zone: [17000, 18000] }));
  expect(mark("TCB", "stop").style.left).toBe("0%");
  expect(mark("TCB", "stop-text")).toHaveTextContent("‹ 17.725");
  expect(mark("TCB", "cost").style.left).toBe("100%");
  expect(mark("TCB", "cost")).toHaveTextContent("›");
  expect(mark("TCB", "zone-text")).toHaveTextContent("‹ 17.000–18.000");
});

test("the two labels share the line in the order of their levels", () => {
  show();
  const stop = mark("TCB", "stop-text");
  const zone = mark("TCB", "zone-text");
  expect(stop).toHaveClass("first");
  expect(zone).toHaveClass("second");
  // each needs the other's width to keep clear of it
  const line = stop.parentElement!;
  expect(line.style.getPropertyValue("--lw")).toBe("6ch");
  expect(line.style.getPropertyValue("--rw")).toBe("13ch");
});

describe("at or under the stop", () => {
  test.each([[58000, 58900, "Dưới 1,6%"], [58900, 58900, "Đúng mức cắt lỗ"]])("price %s", (price, stop, text) => {
    show(patch("VCB", { price, stop }));
    expect(row("VCB")).toHaveTextContent(text);
    expect(row("VCB")).toHaveClass("alerted");
  });
});

test("no stop: said in words, the other levels still drawn", () => {
  show(patch("HPG", { stop: null, at_stop: null }));
  expect(row("HPG")).toHaveTextContent("Chưa có mức cắt lỗ");
  expect(within(row("HPG")).getByRole("img")).toHaveAccessibleName("Giá 27.650, giá vốn 26.400, tham chiếu 27.250");
  expect(mark("HPG", "stop")).toBeNull();
});

test("no price: no scale", () => {
  show(patch("HPG", { price: null }));
  expect(row("HPG")).toHaveTextContent("Không có giá");
  expect(within(row("HPG")).queryByRole("img")).toBeNull();
  expect(document.body.innerHTML).not.toContain("NaN");
});

test("sorting", () => {
  show();
  const button = (name: string) => screen.getByRole("button", { name });
  expect(button("Gần cắt lỗ trước")).toHaveAttribute("aria-pressed", "true");
  expect(order()).toEqual(["VCB", "FPT", "HPG", "MWG", "TCB"]);
  fireEvent.click(button("Gần vùng mua trước"));
  expect(button("Gần vùng mua trước")).toHaveAttribute("aria-pressed", "true");
  expect(button("Gần cắt lỗ trước")).toHaveAttribute("aria-pressed", "false");
  expect(order()).toEqual(["TCB", "FPT", "HPG", "MWG", "VCB"]);
  fireEvent.click(button("Tỷ trọng lớn trước"));
  expect(order()).toEqual(["FPT", "HPG", "TCB", "MWG", "VCB"]);
});

describe("the total", () => {
  const all = "Nếu mọi mã đóng cửa ở mức cắt lỗ: −13.230.000, chưa trừ phí và thuế.";
  const total = () => document.querySelector(".distances-total");

  test("every listing counted", () => {
    show();
    expect(total()).toHaveTextContent(all);
    expect(total()).not.toHaveTextContent("mã;");
  });

  test.each([
    [{ stop: null, at_stop: null }, "(4/5 mã; HPG chưa có mức cắt lỗ)"],
    [{ cost: null, at_stop: null }, "(4/5 mã; HPG chưa có giá vốn)"],
  ])("says what it leaves out", (more, note) => {
    show(patch("HPG", more));
    expect(total()).toHaveTextContent(note);
  });

  test("an older server sends no total", () => {
    const { at_stop: _, ...old } = held;
    show(old);
    expect(total()).toBeNull();
    expect(document.body.innerHTML).not.toContain("NaN");
  });
});

test("assumed prices", () => {
  const assumed = patch("VCB", { price: 56240, unrealized: -1668000, unrealized_pct: -0.09, at_stop: -1 });
  // by the assumed figures FPT would be nearest its stop; the rows must not move while dragging
  show(held, patch("FPT", { price: 100000 }, assumed));
  const vcb = row("VCB");
  for (const text of ["56.240", "thật 59.200", "Dưới 4,7%", "−1.668.000", "−9,00%", "−870.000"]) {
    expect(vcb).toHaveTextContent(text);
  }
  expect(vcb).toHaveClass("alerted");
  expect(vcb.querySelector(".distances-cut")).toHaveTextContent("thật 0,5%");
  expect(vcb).toHaveTextContent("thật −780.000");
  expect(parseFloat(mark("VCB", "price").style.left)).toBeCloseTo(54.17, 2);
  expect(parseFloat(mark("VCB", "assumed").style.left)).toBeCloseTo(33.33, 1);
  expect(order()).toEqual(["VCB", "FPT", "HPG", "MWG", "TCB"]);
  // the column's heading and the legend
  expect(screen.getAllByText("Giá giả định")).toHaveLength(2);
});

test("a listing the assumed account does not have is drawn as real", () => {
  show(held, { ...held, rows: held.rows.filter((r) => r.symbol !== "VCB") });
  expect(row("VCB")).not.toHaveTextContent("thật");
  expect(mark("VCB", "assumed")).toBeNull();
  expect(row("TCB")).toHaveTextContent("thật");
});

test("a zone with one end off the scale points that way", () => {
  show(patch("TCB", { zone: [17000, 35000] }));
  expect(mark("TCB", "zone-text")).toHaveTextContent("‹ 17.000–35.000");
  cleanup();
  show(patch("TCB", { zone: [35000, 71000] }));
  expect(mark("TCB", "zone-text")).toHaveTextContent("35.000–71.000 ›");
  cleanup();
  show(patch("TCB", { zone: [17000, 71000] }));
  expect(mark("TCB", "zone-text")).toHaveTextContent("‹ 17.000–71.000 ›");
});

test("a reference off the scale leaves an arrow", () => {
  show(patch("TCB", { ref: 71000 }));
  expect(mark("TCB", "ref")).toHaveTextContent("›");
  expect(mark("TCB", "ref").style.left).toBe("100%");
  expect(mark("HPG", "ref")).toBeNull();
});

test("ticks, legend and the names of the unheaded figures", () => {
  show();
  const ticks = [...document.querySelector(".scale-ticks")!.children].map((t) => t.textContent);
  expect(ticks).toEqual(["−10%", "−5%", "+5%", "+10%", "Giá thật"]);
  const legend = [...document.querySelector(".legend")!.children].map((t) => t.textContent);
  expect(legend).toEqual(["Dưới cắt lỗ", "Vùng mua", "Giá vốn", "Từ tham chiếu tới giá"]);
  expect(row("VCB").querySelector(".distances-cut")).toHaveTextContent("Cách cắt lỗ: 0,5%");
  expect(row("VCB").querySelector(".distances-at-stop")).toHaveTextContent("Nếu đóng cửa ở cắt lỗ: −870.000");
});

test("on a wide screen the names are hidden from sight only", () => {
  const css = readFileSync("src/styles.css", "utf8");
  const rule = /\n\.distances-name \{([^}]*)\}/.exec(css)![1];
  expect(rule).toContain("clip");
  expect(rule).not.toContain("display: none");
});
