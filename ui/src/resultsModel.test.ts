import { expect, test } from "vitest";
import type { Report } from "./api";
import { LEVELS, percent, points, position, reportOf, scale, shown, unmeasurable, waiting } from "./resultsModel";

test("points: a fraction in points of a percent, one digit, no sign on a zero", () => {
  expect([0.002, -0.013, 0, -0.0004, null].map(points)).toEqual(["+0,2", "−1,3", "0,0", "0,0", "—"]);
});

test("percent: one digit and a sign", () => {
  expect([0.014, -0.031, -0.0004, null].map(percent)).toEqual(["+1,4%", "−3,1%", "0,0%", "—"]);
});

test("waiting says how far the sessions are", () => {
  expect(waiting(4, 5)).toBe("chờ, 4/5 phiên");
});

test("each level has its words", () => {
  expect(LEVELS).toEqual({
    none: "Chưa có dữ liệu", few: "Chưa đủ để kết luận", useful: "Đủ để tin là có ích", useless: "Đủ để tin là không có ích",
  });
});

test("position: zero in the middle, kept inside 1 to 99", () => {
  expect([0, 0.022, -0.022, 0.044, -0.044, 9, -9].map((x) => position(x, 0.044))).toEqual([50, 75, 25, 99, 1, 99, 1]);
});

test("the scale leaves room beyond the widest figure, and has a width without any", () => {
  expect(scale([0.01, -0.03, null])).toBeCloseTo(0.033);
  expect(position(0, scale([0, null]))).toBe(50);
});

test("a list is cut to 8 only when more than 10 are there", () => {
  const list = (n: number) => Array.from({ length: n }, (_, i) => i);
  expect([10, 11].map((n) => shown(list(n), false).length)).toEqual([10, 8]);
  expect(shown(list(11), true)).toHaveLength(11);
});

test("a ranking is not waiting when a pick has no prices, or when its sessions are over without a figure", () => {
  const picks = (...symbols: string[]) => symbols.map((symbol, i) => ({ rank: i + 1, symbol, weight: 50, r5: null, r20: null }));
  expect(unmeasurable(picks("AAA", "BBB"), 4, 20, ["CCC"])).toBe(false);
  expect(unmeasurable(picks("AAA", "BBB"), 4, 20, ["BBB"])).toBe(true);
  expect(unmeasurable(picks("AAA"), 20, 20, [])).toBe(true);
  expect(unmeasurable([], 0, 20, [])).toBe(true);
});

test("the report of a ranking is the one saved moments before it, when there is exactly one", () => {
  const find = (id: string, ...names: string[]) => reportOf(id, names.map((name) => ({ name, type: name.startsWith("VN30") ? "ranking" : "evening" }) as Report))?.name;
  const id = "VN30_2026-01-05_200003";
  expect(find(id, "VN30_2026-01-05_20-00-03")).toBe("VN30_2026-01-05_20-00-03");
  expect(find(id, "VN30_2026-01-05_19-59-03.md", "VN30_2026-01-05_08-00-00", "VN30_2026-01-05_20-01-00", "VN30_2026-01-04_20-00-02",
    "DAILY-VN30-evening_2026-01-05_20-00-01")).toBe("VN30_2026-01-05_19-59-03.md");
  expect(find(id, "VN30_2026-01-05_19-59-30", "VN30_2026-01-05_20-00-01")).toBeUndefined();     // which one?
  expect(find(id, "VN30_2026-01-05_19-59-02")).toBeUndefined();
  expect(find("VN30_2026-01-05", "VN30_2026-01-05_20-00-01")).toBeUndefined();
});
