import type { Lot, MeasuredGroup, PicksFigures, PicksRow, Results, ResultsView, StopRow, TrancheRow } from "./api";

/** Made-up results: every ranking, listing and figure here is invented. */
const none: PicksFigures = { done: 0, picks: null, basket: null, etf: null, diff: null, beat: null, of: null, end: null };
const wait = (done: number): PicksFigures => ({ ...none, done });
const over = (done: number, picks: number, etf: number, beat: number): PicksFigures =>
  ({ done, picks, basket: picks / 2, etf, diff: picks - etf, beat, of: 10, end: "2026-01-30" });
const ranking = (day: string, h5: PicksFigures, h20: PicksFigures): PicksRow => ({
  id: `VN30_${day}_200000`, as_of: day, start: day, h5, h20, lesson: null,
  rows: [
    { rank: 1, symbol: "AAA", weight: 60, r5: h5.picks, r20: h20.picks },
    { rank: 2, symbol: "BBB", weight: 40, r5: h5.picks, r20: h20.picks },
  ],
});
const tranche = (day: string, exposure: number, plan: number, all_in: number): TrancheRow => ({
  id: `VN30_${day}_200000`, as_of: day, start: day, end: "2026-01-30", done: 20, exposure, plan, all_in, diff: plan - all_in,
  unchecked: [], reason: null,
});
const pending = (day: string, done: number, reason: TrancheRow["reason"] = null): TrancheRow =>
  ({ ...tranche(day, 50, 0, 0), end: null, done, exposure: reason ? null : 50, plan: null, all_in: null, diff: null, reason });
const stop = (day: string, symbol: string, r5: number | null, r20: number | null, done = 20): StopRow =>
  ({ day, symbol, stop: 20000, close: 19800, done, r5, r20, end5: null, end20: null });
/** Lots that give the group's figures: those that did better share one difference, the others lost 3 points each. */
const lots = (count: number, beat: number, mean: number): Lot[] => Array.from({ length: count }, (_, i) => {
  const diff = !beat ? mean : i < beat ? (count * mean + (count - beat) * 0.03) / beat : -0.03;
  return { day: `2026-01-${20 - i}`, symbol: ["AAA", "BBB", "CCC", "DDD"][i], ret: diff + 0.01, etf: 0.01, diff, done: 5, start: "2026-01-21", end: "2026-01-28" };
});
export const waitingLot = (day: string, symbol: string, done: number): Lot =>
  ({ day, symbol, ret: null, etf: null, diff: null, done, start: day, end: null });
const group = (key: string, side: MeasuredGroup["side"], count: number, beat: number, mean: number | null,
  order: string | null = null, waits: Lot[] = []): MeasuredGroup => ({
  key, side, count, beat, mean, order, right: side && count ? (side > 0 ? beat : count - beat) : null,
  lots: [...waits, ...lots(count, beat, mean ?? 0)],
});

export const results: Results = {
  schema_version: 1, computed_at: "2026-02-10T08:06:00+07:00", closes_to: "2026-02-09",
  title: "Chưa đủ bằng chứng để biết AI có đáng tin không",
  sub: "Cả 5 câu đã có số nhưng còn ít lượt đo. Chưa có lý do để tin kế hoạch hơn, hay kém hơn, trước đây.",
  missing: [], skipped: [],
  questions: [
    { id: "picks", answer: "Hơn 0,5 điểm % sau 20 phiên, nhưng kém 0,3 điểm % sau 5 phiên.", value: "+0,5 điểm %", count: "2 bản, 1 đợt tách biệt", level: "few" },
    { id: "tranches", answer: "Đỡ lỗ khi các mã giảm giá, bớt lãi khi các mã tăng giá.", value: "+0,4 điểm %", count: "2 bản, 1 đợt tách biệt", level: "few" },
    { id: "stops", answer: "Một nửa cắt đúng, một nửa bán hụt.", value: "1/2 cắt đúng", count: "2 lần, sau 20 phiên", level: "few" },
    { id: "advice", answer: "Lời khuyên bán đúng 3/5 lượt, mua thêm đúng 2/4 lượt.", value: "5/9 đúng", count: "9 lượt mua, bán trong 12 lượt", level: "few" },
    { id: "ratings", answer: "Thứ tự chưa đúng: Overweight đang kém hơn Hold.", value: "5/8 đúng", count: "8 lượt mua, bán trong 10 lượt", level: "useless" },
  ],
  picks: {
    h5: { mean: -0.003, good: 1, measured: 3, windows: 2, level: "useless" },
    h20: { mean: 0.005, good: 1, measured: 2, windows: 1, level: "few" },
    rows: [
      ranking("2026-02-02", wait(4), wait(4)), ranking("2026-01-19", over(5, -0.02, -0.01, 3), wait(14)),
      ranking("2026-01-06", over(5, 0.012, 0.01, 7), over(20, 0.03, 0.012, 6)),
      ranking("2026-01-05", over(5, -0.011, -0.01, 4), over(20, -0.024, -0.016, 5)),
    ],
  },
  tranches: {
    mean: 0.004, good: 1, measured: 2, windows: 1, level: "few", saved: { mean: 0.014, count: 1 }, given_up: { mean: -0.006, count: 1 },
    rows: [
      pending("2026-02-02", 4), pending("2026-01-19", 14, "no_stance"),
      { ...tranche("2026-01-06", 60, 0.024, 0.03), unchecked: ["1"] }, tranche("2026-01-05", 40, -0.01, -0.024),
    ],
  },
  stops: {
    mean: 0.004, good: 1, measured: 2, windows: 2, level: "few", lower5: 2, measured5: 3, mean5: -0.006,
    rows: [stop("2026-02-06", "DDD", null, null, 1), stop("2026-01-28", "CCC", -0.007, null, 8), stop("2026-01-07", "BBB", 0.018, 0.032),
      stop("2026-01-06", "AAA", -0.029, -0.024)],
  },
  advice: {
    mean: 0.003, good: 5, measured: 9, windows: 3, level: "few",
    groups: [group("add", 1, 4, 2, 0.002), group("hold", 0, 3, 2, 0.004, null, [waitingLot("2026-02-06", "EEE", 1)]), group("trim", -1, 3, 1, -0.003), group("sell", -1, 2, 1, -0.012)],
  },
  ratings: {
    mean: -0.002, good: 5, measured: 8, windows: 3, level: "useless",
    groups: [group("Buy", 1, 2, 1, 0.005, "Phải cao nhất"), group("Overweight", 1, 3, 1, -0.006, "Đúng thứ tự"),
      group("Hold", 0, 2, 1, 0.003, "Ngược, cao hơn Overweight"), group("Underweight", -1, 3, 0, -0.009, "Đúng thứ tự"),
      group("Sell", -1, 0, 0, null, "Chưa có lượt")],
  },
  upcoming: [{ date: "2026-02-10", label: "Bản 02/02, sau 5 phiên" }, { date: "2026-02-20", label: "Bản 19/01, sau 20 phiên" }],
};

export const view = (more: Partial<ResultsView> = {}): ResultsView =>
  ({ running: false, started_at: null, blocked: null, error: null, result: results, ...more });

/** The first ranking is waiting and nothing else is there. */
const empty = { mean: null, good: 0, measured: 0, windows: 0, level: "none" } as const;
const unused = (g: MeasuredGroup): MeasuredGroup => ({ ...g, count: 0, beat: 0, mean: null, right: null, lots: [], order: g.order && "Chưa có lượt" });
export const nothingYet: Results = {
  ...results, title: "Chưa có kết quả nào để biết AI đúng hay sai",
  sub: "Mới có một bản xếp hạng, ngày 02/02. Kết quả đầu tiên dự kiến có sau khi đóng cửa ngày 10/02.",
  questions: results.questions.map((q, i) => ({
    ...q, answer: i < 2 ? "Bản 02/02 đang chờ, mới qua 4 phiên." : i === 2 ? "Chưa có lần nào thủng mức cắt lỗ." : "Chưa có lượt nào tới hạn.",
    value: "—", count: "0 lượt", level: "none",
  })),
  picks: { h5: empty, h20: empty, rows: results.picks.rows.slice(0, 1) },
  tranches: { ...empty, saved: { mean: null, count: 0 }, given_up: { mean: null, count: 0 }, rows: results.tranches.rows.slice(0, 1) },
  stops: { ...empty, lower5: 0, measured5: 0, mean5: null, rows: [] },
  advice: { ...empty, groups: results.advice.groups.map(unused) },
  ratings: { ...empty, groups: results.ratings.groups.map(unused) },
};
