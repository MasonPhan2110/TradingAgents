import { useEffect, useState } from "react";

export type PriceKind = "live" | "last" | "close";
export type Index = {
  date?: string; last: number; prev: number | null; change: number | null; kind: PriceKind; as_of: string; served?: boolean;
  prev_as_of?: string | null;
};
export type Alert = {
  at: string; level: "action" | "watch" | "info"; symbol: string; kind: string; message: string;
  active?: boolean;       // still holds at the latest scan
  holds?: boolean;       // still holds at the latest fast reading
};
export type Todo = "sell" | "trim" | "buy" | "wait";
export type BreadthRule = { measure: string; direction: "above" | "below"; level: number; sessions?: number };
export type WaitingFor =
  | { kind: "cash" }
  | { kind: "stop" }     // at or under the plan's stop: not to be bought
  | {
    kind: "tranche"; tranche: number; text?: string; breadth?: BreadthRule[];
    price: { index: string; direction: "above" | "below"; level: number; sessions?: number } | null;
  };
export type Tile = {
  symbol: string; held: boolean; price: number | null; ref: number | null; points: [string, number][];
  kind: PriceKind; as_of?: string | null; served?: boolean; stop: number | null; zone: [number, number] | null; cost: number | null;
  weight: number | null; alert: boolean;
  action: string | null; buy_on: number | null; entry_zone: [number, number] | null;
  // a server older than the page does not send these
  todo?: Todo | null; target?: number | null; review?: { action: string; day: string } | null;
  order?: { side: "buy" | "sell"; shares: number } | null; waiting_for?: WaitingFor | null;
  session_stop?: number | null; take_profit?: number | null; plan_stop?: number | null;
  shares?: number | null; available?: number | null; settling?: number | null; value?: number | null;
  unrealized?: number | null; unrealized_pct?: number | null; day?: number | null; at_stop?: number | null;
};
/** A tile without its price line, as the detail screen gets it. */
export type TileData = Omit<Tile, "points">;
export type FastCounts = { served: number; total: number };
export type FastStatus = { running?: boolean; at?: string | null; listings?: FastCounts; indices?: FastCounts };
export type ScanStatus = {
  running: boolean; in_session?: boolean; last_ok?: string | null; last_try?: string | null;
  next_at?: string | null; error?: string | null; failures?: number; red?: boolean; stale?: boolean;
  no_session?: boolean; book_error?: string | null;
  fast?: FastStatus;
};
export type Tcbs = { signed_in: boolean; expires_at: string | null; seconds_left: number | null; expired: boolean };
export type AccountSummary = {
  source: "live" | "last" | "close" | null; as_of: string | null; ref_as_of?: string | null;
  capital?: number | null; stocks?: number | null; cash?: number | null;
  unrealized?: number | null; unrealized_pct?: number | null; day?: number | null; if_sold?: number | null;
  sell_costs?: number | null; complete?: boolean | null; book_error?: string | null; message?: string;
};
export type WorldRow = { symbol: string; name: string; kind: "index" | "price" | "yield"; close: number; change: number | null;
  change_5?: number | null; change_20?: number | null; date: string };
export type Overview = {
  day: string; now: string; phase?: Phase; price?: { kind: PriceKind; at: string } | null; fills_today?: number; indices: Record<string, Index>;
  breadth: { above_ma50?: number | null; above_ma200?: number | null; up_20d?: number | null;
    foreign_net?: number | null; listings?: number; median_rsi?: number | null } | null;
  breadth_on?: string | null;      // the day of the evening the breadth came from
  width: { up?: number; down?: number; foreign_net?: number | null; listings?: number } | null;
  world: WorldRow[];
  plan: { ranked_on: string | null; stance: string | null; exposure_pct: number | null; target_pct: number | null;
    triggers: Record<string, string | null> } | null;
  rerank: string[]; alerts: Alert[]; flow_missing?: string | null; account: AccountSummary; tiles: Tile[]; scan: ScanStatus; tcbs: Tcbs;
};
export type AccountRow = {
  symbol: string; shares: number; available: number | null; settling: number | null; cost: number | null;
  price: number | null; ref: number | null; value: number | null; day: number | null;
  unrealized: number | null; unrealized_pct: number | null; weight: number | null; stop: number | null;
  at_stop: number | null; zone: [number, number] | null; change?: number | null;
  served?: boolean; as_of?: string | null;
};
export type Account = AccountSummary & { rows: AccountRow[]; fee_pct?: number; tax_pct?: number; change?: number | null; at_stop?: number | null };
export type Phase = "none" | "before" | "open" | "after";
export type Status = {
  // a server older than the page does not send these
  day?: string; phase?: Phase; price?: { kind: PriceKind; at: string } | null; kill?: boolean; run?: RunStatus | null;
  scan: ScanStatus; tcbs: Tcbs; docgraph: { configured: boolean; url: string | null };
  collect: { day: string; at: string } | null; llm?: Llm; host?: string;
};
export type Candle = { t: string; o: number; h: number; l: number; c: number; v: number };
export type TradeMarker = { day: string; time: string; side: string; price: number; shares: number; odd?: boolean };
export type Level = { entry_zone: [number, number] | null; stop: number | null; take_profit: number | null; cost: number | null };
export type ChartData = {
  symbol: string; tf: string;
  candles: Candle[];
  today: { candle: Candle | null; points: [string, number][]; source: "scan" | "bars" } | null;
  levels: Level;
  real_trades: TradeMarker[];
  paper_trades: TradeMarker[];
  alerts: Alert[];
  held: boolean; as_of: string; kind: PriceKind;
  day?: string; now?: string; tile?: TileData | null; plan_reason?: string | null;
};

export async function getJSON<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json() as Promise<T>;
}

export type Llm = { provider: string | null; deep: string | null; quick: string | null };

export function getChart(symbol: string, tf = "day"): Promise<ChartData> {
  return getJSON(`/api/chart/${symbol}?tf=${tf}`);
}

export type BacktestDay = {
  day: string; equity: number; vn30: number | null;
  positions: { symbol: string; shares: number; cost: number; price: number }[];
};
export type BacktestTrade = { day: string; time: string | null; symbol: string; side: string; shares: number; price: number };
export type Backtest = {
  reason: null | "no_data" | "no_plan"; capital: number; vn30: boolean; days: BacktestDay[]; trades: BacktestTrade[];
  unchecked: string[];   // indices the plans' rules could not read
};

/** A POST whose refusal carries the server's own words. */
async function post<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { method: "POST", ...init });
  } catch {
    throw new Error("Không gửi được yêu cầu. Kiểm tra tradingagents ui còn chạy không.");
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(typeof body?.detail === "string" ? body.detail : `Máy chủ báo lỗi ${response.status}.`);
  }
  return response.json() as Promise<T>;
}

export function postBacktest(capital: number): Promise<Backtest> {
  return post("/api/backtest", { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ capital }) });
}

/** How much the measured cases allow to be said. */
export type Evidence = "none" | "few" | "useful" | "useless";
export type QuestionId = "picks" | "tranches" | "stops" | "advice" | "ratings";
/** Returns and differences are fractions; `mean` is null while nothing is measured. */
export type Summary = { mean: number | null; good: number; measured: number; windows: number; level: Evidence };
export type PicksFigures = {
  done: number; picks: number | null; basket: number | null; etf: number | null; diff: number | null;
  beat: number | null; of: number | null; end: string | null;
};
export type PicksRow = {
  id: string; as_of: string; start: string | null; h5: PicksFigures; h20: PicksFigures; lesson: string | null;
  rows: { rank: number; symbol: string; weight: number; r5: number | null; r20: number | null }[];
};
export type TrancheRow = {
  id: string; as_of: string; start: string | null; end: string | null; done: number;
  exposure: number | null;    // percent of the capital
  plan: number | null; all_in: number | null; diff: number | null;
  unchecked: string[];        // the tranches, by number, and "cut"
  reason: "no_stance" | null;
};
export type StopRow = {
  day: string; symbol: string; stop: number; close: number; done: number;
  r5: number | null; r20: number | null; end5: string | null; end20: string | null;
};
export type Lot = {
  day: string; symbol: string; ret: number | null; etf: number | null; diff: number | null; done: number;
  start: string | null; end: string | null;
};
/** One advice or rating: `side` 1 is right above the VN30, -1 below it, 0 is not graded. */
export type MeasuredGroup = {
  key: string; side: 1 | 0 | -1; count: number; beat: number; mean: number | null; right: number | null;
  order: string | null; lots: Lot[];
};
export type Results = {
  schema_version: number; computed_at: string; closes_to: string; title: string; sub: string;
  missing: string[]; skipped: string[];
  questions: { id: QuestionId; answer: string; value: string; count: string; level: Evidence }[];
  picks: { h5: Summary; h20: Summary; rows: PicksRow[] };
  tranches: Summary & { saved: { mean: number | null; count: number }; given_up: { mean: number | null; count: number }; rows: TrancheRow[] };
  stops: Summary & { lower5: number; measured5: number; mean5: number | null; rows: StopRow[] };
  advice: Summary & { groups: MeasuredGroup[] };
  ratings: Summary & { groups: MeasuredGroup[] };
  upcoming: { date: string; label: string }[];
};
export type ResultsView = {
  running: boolean; started_at: string | null; blocked: string | null;
  error: { at: string; message: string } | null; result: Results | null;
};

export function getResults(): Promise<ResultsView> {
  return getJSON("/api/results");
}

export function postResults(): Promise<ResultsView> {
  return post("/api/results");
}

export type RunStatus = {
  status: "idle" | "started" | "running" | "done" | "error";
  command: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  report: string | null;
  ticker?: string | null;
  id?: number;            // counts this server's runs
  began?: string | null;
  ended?: string | null;
  elapsed_s?: number | null;
  progress?: Progress | null;
};

export type AgentState = "waiting" | "running" | "between" | "done" | "error" | "stopped" | "not_run";
export type StepState = "waiting" | "running" | "done" | "skipped" | "error" | "not_run";
export type Agent = {
  id: string; state: AgentState; started: string | null; ended: string | null; turn: number; of: number;
  turns?: string[];       // only /api/run sends the texts
};
export type Progress =
  | { kind: "agents"; started: boolean; room: number | null; rounds: { debate: number; risk: number };
    failed: { room: number; agent: string | null } | null; rating: string | null; agents: Agent[] }
  | { kind: "steps"; steps: { id: string; ai: boolean; state: StepState; started: string | null; ended: string | null }[] }
  | { kind: "collect"; symbol: string | null; index: number; done: number; total: number; stopped: string | null;
    missing?: string[] };   // listings gone through but not stored whole

export function getRun(): Promise<RunStatus> {
  return getJSON("/api/run");
}

/** A refused command: a 400 or 409 carries the server's own words; ``status`` tells them apart. */
async function startRun(path: string, label: string, init: RequestInit): Promise<RunStatus> {
  const r = await fetch(path, init);
  if (!r.ok) {
    let detail: unknown;
    if (r.status === 400 || r.status === 409) {
      try { detail = ((await r.json()) as { detail?: unknown }).detail; } catch { /* no body to quote */ }
    }
    throw Object.assign(new Error(typeof detail === "string" ? detail : `${label}: ${r.status}`), { status: r.status });
  }
  return r.json() as Promise<RunStatus>;
}

export function postRun(command: string): Promise<RunStatus> {
  return startRun(`/api/run/${command}`, `run/${command}`, { method: "POST" });
}

export type RunLog = { lines: { at: string; text: string; note: boolean }[]; total: number };

export async function getRunLog(since = 0): Promise<RunLog> {
  const { lines, total } = await getJSON<{ lines: (string | RunLog["lines"][number])[]; total: number }>(`/api/run/log?since=${since}`);
  // a server older than the page sends bare strings
  return { lines: lines.map((l) => (typeof l === "string" ? { at: "", text: l, note: true } : l)), total };
}

export function postResearch(ticker: string): Promise<RunStatus> {
  return startRun("/api/run/research", "research", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ticker }),
  });
}

export type TaskId = "scan" | "morning" | "evening" | "collect" | "research" | "tcbs" | "docgraph" | "rank";
export type Task = {
  id: TaskId; state: "ready" | "running" | "blocked" | "off" | "waiting"; at: string | null; error: string | null;
  phase?: Phase; last_ok?: string | null; failures?: number;   // scan
  symbol?: string | null;                                      // research
  expired?: boolean;                                           // tcbs
};
export type Activity = {
  at: string; kind: "run_start" | "run_done" | "run_error" | "report" | "collect" | "alert";
  command?: string; symbol?: string | null; type?: string; rating?: string | null; symbols?: number; alert?: Alert;
};
export type Analyses = {
  rows: { symbol: string; at: string; rating: string | null; report: string }[];
  buy: number; hold: number; sell: number; unknown: number;
};
export type Tasks = {
  tasks: Task[]; activity: Activity[]; analyses: Analyses;
  rounds: { debate: number; risk: number }; collect_allowed: boolean;
};

export function getTasks(): Promise<Tasks> {
  return getJSON("/api/tasks");
}

export type Report = {
  name: string;
  type: string;
  date: string;
  time: string | null;
  ticker: string | null;
  basket: string | null;
  is_dir: boolean;
};

export type ReportFile = { path: string; title: string; group: string };

export function getReports(): Promise<Report[]> {
  return getJSON("/api/reports");
}

export function getReportContent(filename: string): Promise<{ content: string }> {
  return getJSON(`/api/reports/${encodeURIComponent(filename)}`);
}

export function getReportFiles(name: string): Promise<ReportFile[]> {
  return getJSON(`/api/reports/${encodeURIComponent(name)}/files`);
}

export function getReportFile(name: string, path: string): Promise<{ content: string }> {
  return getJSON(`/api/reports/${encodeURIComponent(name)}/${path.split("/").map(encodeURIComponent).join("/")}`);
}

export function getReportFull(name: string): Promise<{ content: string }> {
  return getJSON(`/api/reports/${encodeURIComponent(name)}/full`);
}

export function postLogin(otp: string): Promise<{ ok: boolean; expires_at: string | null }> {
  return fetch("/api/login/tcbs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ otp }),
  }).then((r) => {
    if (!r.ok) return r.json().then((b: { detail?: string }) => { throw new Error(b.detail || `login: ${r.status}`); });
    return r.json();
  });
}

export function getLoginReady(): Promise<{ has_api_key: boolean }> {
  return getJSON("/api/login/tcbs/ready");
}

export const CONNECTION_LOST = "Mất kết nối, đang kết nối lại…";

/** The overview: a GET on every (re)connect, then whatever the server pushes; the newest answer wins. */
export function useOverview() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true, seq = 0, events: EventSource | null = null, retry: number | undefined;
    const load = () => {
      const mine = ++seq;
      getJSON<Overview>("/api/overview")
        .then((o) => { if (alive && mine === seq) { setData(o); setError(null); } })
        .catch((e: Error) => { if (alive && mine === seq) setError(e.message); });
    };
    const connect = () => {
      events = new EventSource("/api/events");
      events.onopen = load;
      events.addEventListener("overview", (e) => {
        if (!alive) return;
        try {
          const o = JSON.parse((e as MessageEvent).data);
          seq++;
          setData(o);
          setError(null);
        } catch {
          console.warn("bad overview event");
        }
      });
      events.onerror = () => {
        if (!alive) return;
        setError(CONNECTION_LOST);
        if (events?.readyState === EventSource.CLOSED) {
          events.close();
          retry = window.setTimeout(connect, 5000);
        }
      };
    };
    load();
    connect();
    return () => {
      alive = false;
      clearTimeout(retry);
      events?.close();
    };
  }, []);
  return { data, error };
}

export type SettingSource = "env" | "dotenv" | "store" | "none";
export type Setting = {
  name: string; description: string; secret: boolean; source: SettingSource; is_set: boolean; value: string;
};
export type SettingGroup = { group: string; settings: Setting[] };
export type SettingsResponse = { groups: SettingGroup[] };
export type SettingWriteResult = Pick<Setting, "name" | "source" | "is_set" | "value"> & { restart_required: boolean };

export function getSettings(): Promise<SettingsResponse> {
  return getJSON("/api/settings");
}

/** PUT with a value, DELETE without. The client's error texts are fixed so that none can quote the submitted value. */
async function writeSetting(name: string, value?: string): Promise<SettingWriteResult> {
  const put = value !== undefined;
  const headers: Record<string, string> = { "X-TradingAgents-Settings": "1" };
  if (put) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/api/settings/${encodeURIComponent(name)}`, {
      method: put ? "PUT" : "DELETE",
      headers,
      body: put ? JSON.stringify({ value }) : undefined,
    });
  } catch {
    throw new Error("Không gửi được yêu cầu. Kiểm tra tradingagents ui còn chạy không.");
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    if (typeof body?.detail === "string") throw new Error(body.detail);
    throw new Error(response.status === 403
      ? "Chỉ sửa được khi mở giao diện trên máy, 127.0.0.1"
      : `Máy chủ báo lỗi ${response.status}.`);
  }
  try {
    return (await response.json()) as SettingWriteResult;
  } catch {
    throw new Error("Không đọc được trả lời của máy chủ. Tải lại trang để xem giá trị hiện tại.");
  }
}

export function putSetting(name: string, value: string): Promise<SettingWriteResult> {
  return writeSetting(name, value);
}

export function deleteSetting(name: string): Promise<SettingWriteResult> {
  return writeSetting(name);
}
