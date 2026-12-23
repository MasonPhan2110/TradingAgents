import { expect, test } from "vitest";
import type { Backtest } from "./api";
import { chart, figures, parseCapital, seek, step, type Play } from "./backtestModel";

const days = (equity: number[], vn30: (number | null)[] = equity.map(() => null)) =>
  equity.map((e, i) => ({ day: `2026-11-${String(i + 2).padStart(2, "0")}`, equity: e, vn30: vn30[i], positions: [] }));
const result = (equity: number[], vn30?: (number | null)[]): Backtest =>
  ({ reason: null, capital: 100_000_000, vn30: !!vn30, days: days(equity, vn30), trades: [], unchecked: [] });

test("parseCapital keeps the digits, at most twelve", () => {
  expect(parseCapital("300.000.000")).toBe(300_000_000);
  expect(parseCapital("a12 3đ")).toBe(123);
  expect(parseCapital("")).toBe(0);
  expect(parseCapital("9999999999999")).toBe(999_999_999_999);
});

test("step moves speed/5 sessions a tick and is done at the last one", () => {
  const p: Play = { state: "playing", at: 0 };
  expect(step(p, 1, 21)).toEqual({ state: "playing", at: 0.2 });
  expect(step(p, 10, 21)).toEqual({ state: "playing", at: 2 });
  expect(step(p, 100, 21)).toEqual({ state: "done", at: 20 });
  expect(step(p, 1, 1)).toEqual({ state: "done", at: 0 });
  expect(step({ state: "paused", at: 3 }, 10, 21)).toEqual({ state: "paused", at: 3 });
});

test("seek keeps playing, otherwise pauses or is done at the end", () => {
  expect(seek({ state: "playing", at: 0 }, 5, 21)).toEqual({ state: "playing", at: 5 });
  expect(seek({ state: "stopped", at: 8 }, 3, 21)).toEqual({ state: "paused", at: 3 });
  expect(seek({ state: "done", at: 20 }, 3, 21)).toEqual({ state: "paused", at: 3 });
  expect(seek({ state: "paused", at: 3 }, 20, 21)).toEqual({ state: "done", at: 20 });
});

test("figures of a session: drawdown from the peak, the capital being the first one", () => {
  const b = result([99_000_000, 110_000_000, 99_000_000], [101_000_000, 102_000_000, 103_000_000]);
  expect(figures(b, 0).drawdown).toBeCloseTo(-0.01);
  const f = figures(b, 2.6);
  expect(f.equity).toBe(99_000_000);
  expect(f.gain).toBe(-1_000_000);
  expect(f.pct).toBeCloseTo(-0.01);
  expect(f.vn30).toBeCloseTo(0.03);
  expect(f.alpha).toBeCloseTo(-0.04);
  expect(f.drawdown).toBeCloseTo(-0.1);
});

test("figures without the VN30 have no VN30 and no alpha", () => {
  expect(figures(result([101_000_000]), 0)).toMatchObject({ vn30: null, alpha: null });
});

test("alpha agrees with the two percentages shown", () => {
  // -1,07% and -2,26% shown; the unrounded difference would read +1,18
  const f = figures(result([98_925_100], [97_744_900]), 0);
  expect(f.alpha).toBeCloseTo(0.0119, 10);
});

test("chart marks with a dot only the points that have no neighbour", () => {
  const c = chart(result([1e8, 1e8, 1e8, 1e8], [1e8, null, 1.01e8, 1.02e8]), 3);
  expect(c.equity).not.toContain("h0");
  expect(c.equityDots).toBe("");
  expect(c.vn30).not.toContain("h0");
  expect(c.vn30Dots.match(/h0/g)).toHaveLength(1);
  expect(chart(result([1e8]), 0).equityDots).toContain("h0");
});

const moves = (path: string) => (path.match(/M/g) ?? []).length;

test("chart breaks the VN30 line at a session without it", () => {
  const b = result([1e8, 1e8, 1e8, 1e8], [1e8, null, 1.01e8, 1.02e8]);
  const c = chart(b, 3);
  expect(moves(c.equity)).toBe(1);
  expect(moves(c.vn30)).toBe(2);
  expect(chart(result([1e8, 1e8]), 1).vn30).toBe("");
});

test.each([1, 2, 3, 6, 21, 240])("chart of %i sessions has finite coordinates and distinct day labels", (n) => {
  const b = result(Array<number>(n).fill(1e8));
  const c = chart(b, n - 1);
  expect(JSON.stringify(c)).not.toMatch(/NaN|Infinity/);
  const at = c.xs.map((x) => x.x);
  expect(c.xs.length).toBe(Math.min(n, 5));
  expect(new Set(at).size).toBe(at.length);
  if (n === 1) expect(at).toEqual([50]);
  if (n === 2) expect(at).toEqual([0, 100]);
});

test.each([[1e7, 1.0001e7], [3e8, 3.4e8], [999_999_999_999, 5e11]])("chart from %d to %d has a few grid lines", (capital, last) => {
  const c = chart({ ...result([capital, last]), capital }, 1);
  expect(c.ys.length).toBeGreaterThan(0);
  expect(c.ys.length).toBeLessThanOrEqual(6);
  expect(new Set(c.ys.map((y) => y.t)).size).toBe(c.ys.length);
});
