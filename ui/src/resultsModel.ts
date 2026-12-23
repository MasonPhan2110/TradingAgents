import type { Evidence, PicksRow, Report } from "./api";
import { pct } from "./format";

export const ADVICE: Record<string, string> = { add: "Mua thêm", hold: "Giữ", trim: "Bán bớt", sell: "Bán hết" };

export const LEVELS: Record<Evidence, string> = {
  none: "Chưa có dữ liệu", few: "Chưa đủ để kết luận", useful: "Đủ để tin là có ích", useless: "Đủ để tin là không có ích",
};

/** 0.014 → "+1,4%". */
export const percent = (x: number | null) => pct(x, 1);
/** A difference in points of a percent: 0.002 → "+0,2". */
export const points = (x: number | null) => percent(x).replace("%", "");
/** The same without its sign, for a sentence that says more or less: -0.002 → "0,2". */
export const size = (x: number | null) => points(x).replace(/^[+−]/, "");

export const waiting = (done: number, of: number) => `chờ, ${done}/${of} phiên`;

/** Where a figure stands on an axis from -max to max, in percent of its width. */
export const position = (x: number, max: number) => Math.min(99, Math.max(1, 50 + (x / max) * 50));

/** The end of the axis: a little beyond the widest figure. */
export const scale = (values: (number | null)[]) => Math.max(...values.map((v) => Math.abs(v ?? 0))) * 1.1 || 1;

const SHOWN = 8;
/** The first rows, unless only one or two more would be hidden. */
export const shown = <T,>(rows: T[], all: boolean, first = SHOWN) => (all || rows.length <= first + 2 ? rows : rows.slice(0, first));

/** For a ranking without a figure: whether waiting will not bring one. */
export const unmeasurable = (picks: PicksRow["rows"], done: number, of: number, missing: string[]) =>
  done >= of || !picks.length || picks.some((p) => missing.includes(p.symbol));

export const rankingHref = (id: string | null) => (id ? `#/results?ranking=${encodeURIComponent(id)}` : "#/results");

/** A record's basket and day, and the second of that day in its name: "VN30_2026-01-05_200000", "VN30_2026-01-05_19-59-57". */
function written(name: string): { day: string; second: number } | null {
  const m = /^(.+_\d{4}-\d{2}-\d{2})_(\d{2})-?(\d{2})-?(\d{2})(?:\.md)?$/.exec(name);
  return m && { day: m[1], second: +m[2] * 3600 + +m[3] * 60 + +m[4] };
}

const APART = 60;     // seconds
/** The report of a ranking: `rank` saves it moments before the ranking's own file. Undefined without exactly one
 *  such report, also for a ranking dated otherwise than the day it was made. */
export function reportOf(id: string, reports: Report[]): Report | undefined {
  const saved = written(id);
  const near = reports.filter((r) => {
    const at = r.type === "ranking" ? written(r.name) : null;
    return saved && at && at.day === saved.day && at.second <= saved.second && saved.second - at.second <= APART;
  });
  return near.length === 1 ? near[0] : undefined;
}
