import type { Account, AccountRow, Overview, Status, ChartData, Tile, Task, Tasks } from "./api";

/** A pick not held, with nothing due; a test names only what it is about. */
export const tile = (more: Partial<Tile> = {}): Tile => ({
  symbol: "AAA", held: false, price: 10000, ref: 10000, points: [], kind: "live", as_of: "2026-11-06",
  stop: null, zone: null, cost: null, weight: null, alert: false, action: "hold", buy_on: null, entry_zone: null,
  todo: null, target: null, review: null, order: null, waiting_for: null, session_stop: null, take_profit: null,
  ...more,
});

export const overview: Overview = {
  day: "2026-11-06", now: "2026-11-06T13:14:00+07:00", phase: "open", price: { kind: "live", at: "13:14" }, fills_today: 1,
  indices: {
    VNINDEX: { last: 1725.36, prev: 1740.73, change: -0.00883, kind: "live", as_of: "2026-11-06 13:14" },
    VN30: { last: 1846.39, prev: 1865.23, change: -0.0101, kind: "live", as_of: "2026-11-06 13:14" },
  },
  breadth: { above_ma50: 0.333, above_ma200: 0.233, up_20d: 0.533, foreign_net: -0.057 },
  width: { up: 0.33, down: 0.63, foreign_net: -0.026 },
  world: [{ symbol: "^GSPC", name: "S&P 500", kind: "index", close: 7353.73, change: -0.0436, change_5: -0.0268, change_20: -0.0556, date: "2026-11-05" }],
  plan: { ranked_on: "2026-11-03", stance: "defensive", exposure_pct: 30, target_pct: 90, triggers: { "1": null, cut: null } },
  rerank: [],
  alerts: [
    { at: "13:14", level: "watch", symbol: "TCB", kind: "to_sell", message: "theo kế hoạch cần bán (đang 84.7% vốn, mục tiêu 4.3%)." },
    { at: "10:49", level: "info", symbol: "HDB", kind: "in_zone", message: "giá 22,000 trong vùng mua 21,600-22,000." },
  ],
  account: { source: "live", as_of: "2026-11-06T13:14", ref_as_of: "2026-11-05", capital: 11065919, stocks: 10661950, cash: 403969,
    unrealized: -532809, unrealized_pct: -0.0476, day: -134850, if_sold: -559464, sell_costs: 26655,
    complete: true, book_error: "", message: "" },
  tiles: [
    { symbol: "TCB", held: true, price: 21650, ref: 21950, points: [["09:15", 21900], ["13:14", 21650]], kind: "live", as_of: "2026-11-06",
      stop: 20350, zone: null, cost: 22909, weight: 0.847, alert: true, action: "hold", buy_on: null, entry_zone: null,
      todo: "trim", target: 0.043, session_stop: 20350 },
    { symbol: "HDB", held: true, price: 22500, ref: 22450, points: [["09:15", 22400], ["13:14", 22500]], kind: "live", as_of: "2026-11-06",
      stop: null, zone: [21600, 22000], cost: 21806, weight: 0.0102, alert: false, action: "buy", buy_on: 2, entry_zone: [21600, 22000],
      todo: "wait", target: 0.063, waiting_for: { kind: "cash" } },
  ],
  scan: { running: true, in_session: true, last_ok: "13:14", last_try: "13:14", next_at: "13:16", error: "",
    failures: 0, red: false, stale: false, no_session: false, book_error: "" },
  tcbs: { signed_in: true, expires_at: "2026-11-07T09:00", seconds_left: 70000, expired: false },
};

export const account: Account = {
  ...overview.account, fee_pct: 0.15, tax_pct: 0.1,
  rows: [
    { symbol: "TCB", shares: 433, available: 433, settling: 0, cost: 22909, price: 21650, ref: 21950, value: 9374450,
      day: -129900, unrealized: -545147, unrealized_pct: -0.055, weight: 0.8471, stop: 20350, at_stop: -1108047, zone: null },
    { symbol: "HDB", shares: 5, available: 5, settling: 0, cost: 21806, price: 22500, ref: 22450, value: 112500,
      day: 250, unrealized: 3470, unrealized_pct: 0.0318, weight: 0.0102, stop: null, at_stop: null, zone: [21600, 22000] },
  ],
};

type Held = [symbol: string, shares: number, cost: number, price: number, ref: number, stop: number, zone?: [number, number]];
const HELD_CAPITAL = 312465000;
const heldRow = ([symbol, shares, cost, price, ref, stop, zone]: Held): AccountRow => ({
  symbol, shares, available: shares, settling: 0, cost, price, ref, stop, zone: zone ?? null,
  value: price * shares, day: (price - ref) * shares, unrealized: (price - cost) * shares,
  unrealized_pct: (price - cost) / cost, weight: (price * shares) / HELD_CAPITAL, at_stop: (stop - cost) * shares,
});

/** A made-up account of five listings, for the account screen. */
export const held: Account = {
  source: "live", as_of: "2026-11-06T13:14:00+07:00", ref_as_of: "2026-11-05", fee_pct: 0.15, tax_pct: 0.1,
  complete: true, book_error: "",
  capital: HELD_CAPITAL, stocks: 216065000, cash: 96400000, unrealized: 4115000, unrealized_pct: 4115000 / 211950000,
  day: 265000, if_sold: 3574838, sell_costs: 540162, at_stop: -13230000,
  rows: ([
    ["HPG", 2000, 26400, 27650, 27250, 24800],
    ["FPT", 500, 118500, 112300, 113400, 108000],
    ["TCB", 1500, 33200, 35450, 35100, 31500, [34200, 35000]],
    ["MWG", 400, 78900, 84200, 84200, 75500],
    ["VCB", 300, 61800, 59200, 60900, 58900],
  ] as Held[]).map(heldRow),
};

export const status: Status = {
  day: "2026-11-06", phase: "open", price: { kind: "live", at: "13:14" }, kill: false, run: null,
  scan: overview.scan, tcbs: overview.tcbs,
  docgraph: { configured: true, url: "http://127.0.0.1:8088" },
  collect: { day: "2026-11-06", at: "2026-11-06T16:34:18" },
  llm: { provider: "anthropic", deep: "claude-opus-5-5", quick: "claude-sonnet-5-5" }, host: "127.0.0.1 · trên máy này",
};

export const chartData: ChartData = {
  symbol: "TCB",
  tf: "day",
  candles: [
    { t: "2026-11-05", o: 21900, h: 22050, l: 21800, c: 21950, v: 15000000 },
    { t: "2026-11-06", o: 21950, h: 22000, l: 21600, c: 21650, v: 18500000 },
  ],
  today: {
    candle: { t: "2026-11-06", o: 21950, h: 22000, l: 21600, c: 21650, v: 18500000 },
    points: [["09:15", 21900], ["13:14", 21650]],
    source: "scan",
  },
  levels: { entry_zone: [21600, 22000], stop: 20350, take_profit: 24000, cost: 22909 },
  real_trades: [
    { day: "2026-11-06", time: "10:30", side: "buy", price: 21800, shares: 100 },
  ],
  paper_trades: [
    { day: "2026-11-06", time: "11:00", side: "buy", price: 21750, shares: 50 },
  ],
  alerts: [
    { at: "13:14", level: "watch", symbol: "TCB", kind: "to_sell", message: "theo kế hoạch cần bán" },
  ],
  held: true,
  as_of: "2026-11-06",
  kind: "live",
};

const task = (id: Task["id"], more: Partial<Task> = {}): Task => ({ id, state: "ready", at: null, error: null, ...more });

export const tasks: Tasks = {
  tasks: [
    task("scan", { state: "running", phase: "open", last_ok: "13:14", failures: 0 }),
    task("morning"), task("evening"), task("collect", { at: "2026-11-06T08:05:00+07:00" }),
    task("research", { symbol: null }), task("rank"), task("tcbs", { at: "2026-11-07T09:00:00+07:00" }), task("docgraph", { state: "off" }),
  ],
  activity: [], analyses: { rows: [], buy: 0, hold: 0, sell: 0, unknown: 0 }, rounds: { debate: 1, risk: 1 },
  collect_allowed: false,
};
