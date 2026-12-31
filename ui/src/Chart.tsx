import { useEffect, useReducer, useRef, useState } from "react";
import {
  CandlestickSeries, HistogramSeries, LineStyle, TickMarkType, createChart, createSeriesMarkers,
  type IChartApi, type ISeriesApi, type ISeriesMarkersPluginApi, type SeriesMarker, type Time,
} from "lightweight-charts";
import { getChart, getJSON, type Alert, type Candle, type ChartData, type Overview, type TradeMarker } from "./api";
import { pct, pctTone, priceLabel, share, signed, stamp, tone, vnd } from "./format";
import { useStatus } from "./status";
import { actionVi, dayLabel, groups, keepOrder, orderKey, previousWorkday, reason, rowAlert } from "./today";
import { Chip, NewMark } from "./TodayScreen";
import { Line } from "./TodaySide";
import { useNews } from "./news";

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Daily bars: sorted, one per day, with today's live candle replacing or following the last. */
function bars(candles: Candle[], today: Candle | null | undefined): Candle[] {
  const byDay = new Map<string, Candle>();
  for (const c of [...(candles ?? []), ...(today ? [today] : [])]) {
    if (![c.o, c.h, c.l, c.c].every((x) => typeof x === "number" && Number.isFinite(x))) continue;
    const t = c.t.slice(0, 10);
    byDay.set(t, { ...c, t });
  }
  return [...byDay.values()].sort((a, b) => a.t.localeCompare(b.t));
}

const ohlc = (c: Candle) => ({ time: c.t as Time, open: c.o, high: c.h, low: c.l, close: c.c });
export const toCandles = (candles: Candle[], today: Candle | null | undefined) => bars(candles, today).map(ohlc);
const volume = (c: Candle) => ({ time: c.t as Time, value: c.v });

/** A chart time as "YYYY-MM-DD", in whichever form the library hands it back. */
const dayOf = (t: Time) =>
  typeof t === "string" ? t
    : typeof t === "number" ? new Date(t * 1000).toISOString().slice(0, 10)
    : `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`;

/** The axis labels in Vietnamese: the library's own would follow the browser's language. */
function tickLabel(time: Time, type: TickMarkType) {
  const [year, month, day] = dayOf(time).split("-");
  return type === TickMarkType.Year ? year : type === TickMarkType.Month ? `Th${Number(month)}` : `${day}/${month}`;
}

/** Trade markers: real ones in colour, paper ones grey; odd lots are smaller. */
export function toMarkers(real: TradeMarker[], paper: TradeMarker[]): SeriesMarker<Time>[] {
  const make = (t: TradeMarker, paperTrade: boolean): SeriesMarker<Time> => {
    const buy = t.side === "buy";
    return {
      time: t.day,
      position: buy ? "belowBar" : "aboveBar",
      shape: buy ? "arrowUp" : "arrowDown",
      color: paperTrade ? cssVar("--muted") || "#888" : buy ? cssVar("--up") || "#2a2" : cssVar("--down") || "#d33",
      size: t.odd ? 0.6 : 1,
    };
  };
  const all = [...(real ?? []).map((t) => make(t, false)), ...(paper ?? []).map((t) => make(t, true))];
  return all.sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
}

/** What is wrong with the history: it stops before the last working day, or it is very short. */
export function gapNote(candles: Candle[], day: string): string | null {
  if (!candles.length) return null;
  // today's live candle says nothing of the days before it
  const last = candles.filter((c) => c.t.slice(0, 10) < day).at(-1)?.t.slice(0, 10);
  const notes = [
    last && last < previousWorkday(day) && `Dữ liệu đến ${stamp(last)}.`,
    candles.length < 20 && `Chỉ có ${candles.length} phiên dữ liệu.`,
  ].filter(Boolean);
  return notes.join(" ") || null;
}

/** The levels in force: the tile's, which a chart event refreshes; an older server sends them apart. */
const levelsOf = ({ tile, levels }: ChartData) =>
  tile ? { entry_zone: tile.zone, stop: tile.stop, take_profit: tile.take_profit ?? null, cost: tile.cost } : levels;

const priceOf = (data: ChartData) =>
  data.tile ? data.tile.price : bars(data.candles, data.today?.candle).at(-1)?.c ?? null;

/** Every level and the price, high to low; ``gap`` is the level's distance from the price. */
export function levelRows(data: ChartData): { label: string; price: number; gap: number | null }[] {
  const { entry_zone, stop, take_profit, cost } = levelsOf(data);
  const price = priceOf(data);
  const zone = entry_zone && entry_zone.length > 1 ? entry_zone : null;
  const all: [string, number | null | undefined][] = [
    ["Chốt lời", take_profit], ["Vùng mua, cao", zone && Math.max(...zone)], ["Vùng mua, thấp", zone && Math.min(...zone)],
    ["Giá vốn", cost], ["Cắt lỗ", stop], ["Giá", price],
  ];
  return all
    .flatMap(([label, v]) => (v == null ? [] : [{ label, price: v, gap: label === "Giá" || !price ? null : v / price - 1 }]))
    .sort((a, b) => b.price - a.price);
}

/** What a day's price is compared with, in the head and under the chart: the tile's reference on its
 * own day, else the close of the working day before; nothing across a hole in the history. */
function refFor(data: ChartData, all: Candle[], day: string): number | null {
  if (data.tile?.ref && day === (data.tile.as_of?.slice(0, 10) ?? data.day)) return data.tile.ref;
  const prev = all.filter((c) => c.t < day).at(-1);
  return prev && prev.t >= previousWorkday(day) ? prev.c : null;
}

/** The session being read: the hovered or stepped-to one, else the last. */
function Readout({ data, all, at }: { data: ChartData; all: Candle[]; at: number }) {
  const bar = all[at];
  if (!bar) return null;
  const day = data.day ?? data.as_of;
  const today = bar.t === day;
  const closed = (data.tile?.kind ?? data.kind) === "close" && (data.tile?.as_of ?? data.as_of).startsWith(day);
  const ref = refFor(data, all, bar.t);
  const change = ref ? bar.c / ref - 1 : null;
  return (
    <p className="readout">
      <b>{stamp(bar.t)}</b>{" "}
      <span>Mở {vnd(bar.o)}</span>{" "}<span>Cao {vnd(bar.h)}</span>{" "}<span>Thấp {vnd(bar.l)}</span>{" "}
      <span>{today && !closed ? "Giá" : "Đóng"} {vnd(bar.c)}</span>{" "}
      <span className={pctTone(change)}>{pct(change)}</span>{" "}
      <span>KL {today && !bar.v ? "—" : vnd(bar.v)}</span>
    </p>
  );
}

function readoutText(data: ChartData, bar: Candle | undefined): string {
  if (!bar) return "";
  const day = data.day ?? data.as_of;
  const today = bar.t === day;
  const closed = (data.tile?.kind ?? data.kind) === "close" && (data.tile?.as_of ?? data.as_of).startsWith(day);
  const ref = refFor(data, bars(data.candles, data.today?.candle), bar.t);
  const change = ref ? bar.c / ref - 1 : null;
  return `${stamp(bar.t)} Mở ${vnd(bar.o)} Cao ${vnd(bar.h)} Thấp ${vnd(bar.l)} ${today && !closed ? "Giá" : "Đóng"} ${vnd(bar.c)} ${pct(change)} KL ${today && !bar.v ? "—" : vnd(bar.v)}`;
}

const SPANS: [number, string][] = [[22, "1 tháng"], [60, "3 tháng"]];

function PriceChart({ data }: { data: ChartData }) {
  const [span, setSpan] = useState(60);
  const [picked, setPicked] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const latest = useRef(data);
  latest.current = data;
  const said = useRef<string | null>(null);     // the session last announced
  const chart = useRef<{
    api: IChartApi; price: ISeriesApi<"Candlestick">; volume: ISeriesApi<"Histogram">;
    markers?: ISeriesMarkersPluginApi<Time>;
  } | null>(null);
  const [theme, repaint] = useReducer((n: number) => n + 1, 0);
  const all = bars(data.candles, data.today?.candle);
  const found = all.findIndex((c) => c.t === picked);
  const at = found < 0 ? all.length - 1 : found;

  /** The person moved to a session: a price that changes under it is not said again. */
  const announce = (day: string) => {
    if (said.current === day) return;
    said.current = day;
    const now = latest.current;
    setAnnouncement(readoutText(now, bars(now.candles, now.today?.candle).find((c) => c.t === day)));
  };

  // the colours are CSS variables: a theme switch, ours or the system's, paints the same chart again
  useEffect(() => {
    const seen = new MutationObserver(repaint);
    seen.observe(document.documentElement, { attributeFilter: ["data-theme", "class"] });
    const system = window.matchMedia?.("(prefers-color-scheme: dark)");
    system?.addEventListener("change", repaint);
    return () => { seen.disconnect(); system?.removeEventListener("change", repaint); };
  }, []);

  useEffect(() => {
    const api = createChart(box.current!, {
      autoSize: true,
      localization: { priceFormatter: vnd, timeFormatter: (t: Time) => dayOf(t).split("-").reverse().join("/") },
      timeScale: { tickMarkFormatter: tickLabel },
    });
    const price = api.addSeries(CandlestickSeries, {});
    const vol = api.addSeries(HistogramSeries, {
      priceScaleId: "volume", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false,
    });
    price.priceScale().applyOptions({ scaleMargins: { top: 0.05, bottom: 0.22 } });
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    const drawn = bars(data.candles, data.today?.candle);
    try {
      price.setData(drawn.map(ohlc));
      vol.setData(drawn.filter((c) => c.v).map(volume));
    } catch (e) { console.warn("chart data rejected", e); }
    let markers: ISeriesMarkersPluginApi<Time> | undefined;
    try { markers = createSeriesMarkers(price, []); } catch (e) { console.warn("markers rejected", e); }
    // only a pointer's: the library also reports the session a scroll or new data slides under a resting crosshair
    api.subscribeCrosshairMove((p) => {
      if (p.time && p.sourceEvent) {
        const day = dayOf(p.time);
        setPicked(day);
        announce(day);
      }
    });
    chart.current = { api, price, volume: vol, markers };
    return () => { api.remove(); chart.current = null; };
    // today's candle is applied by the effect below, so a live tick does not rebuild the chart
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data.candles, data.real_trades, data.paper_trades]);

  useEffect(() => {
    const drawn = chart.current;
    if (!drawn) return;
    const line = cssVar("--line"), up = cssVar("--up"), down = cssVar("--down");
    drawn.api.applyOptions({
      layout: { background: { color: cssVar("--bg") || "transparent" }, textColor: cssVar("--text"), attributionLogo: false },
      grid: { vertLines: { color: line }, horzLines: { color: line } },
      rightPriceScale: { borderColor: line }, timeScale: { borderColor: line },
    });
    drawn.price.applyOptions({
      upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down,
    });
    drawn.volume.applyOptions({ color: cssVar("--line-strong") });
    try { drawn.markers?.setMarkers(toMarkers(data.real_trades, data.paper_trades)); } catch (e) { console.warn("markers rejected", e); }
  }, [theme, data.candles, data.real_trades, data.paper_trades]);

  // only a button or a new history moves the view: a live price leaves the zoom and scroll alone
  useEffect(() => {
    const n = bars(data.candles, data.today?.candle).length;
    chart.current?.api.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - span) - 0.5, to: n - 0.5 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [span, data.candles, data.real_trades, data.paper_trades]);

  const { stop, take_profit, cost, entry_zone } = levelsOf(data);
  const [low, high] = entry_zone ?? [];
  useEffect(() => {
    const drawn = chart.current;
    if (!drawn) return;
    const lines = ([
      [stop, "--down", LineStyle.Dashed, "Cắt lỗ"], [take_profit, "--up", LineStyle.Dashed, "Chốt lời"],
      [cost, "--text-2", LineStyle.Dotted, "Giá vốn"], [low, "--accent", LineStyle.Dotted, "Vùng mua"],
      [high, "--accent", LineStyle.Dotted, "Vùng mua"],
    ] as const).flatMap(([price, color, lineStyle, title]) => (price == null ? [] : [drawn.price.createPriceLine(
      { price, color: cssVar(color), lineStyle, lineWidth: 1, axisLabelVisible: true, title })]));
    // a rebuilt or removed chart took its lines with it
    return () => { if (chart.current === drawn) lines.forEach((l) => drawn.price.removePriceLine(l)); };
  }, [stop, take_profit, cost, low, high, theme, data.candles, data.real_trades, data.paper_trades]);

  useEffect(() => {
    const bar = bars([], data.today?.candle)[0];
    if (!bar || !chart.current) return;
    try {
      chart.current.price.update(ohlc(bar));
      if (bar.v) chart.current.volume.update(volume(bar));
    } catch (e) { console.warn("live bar rejected", e); }
  }, [data.today]);

  const step = (by: number) => {
    const next = at + by, bar = all[next];
    setPicked(bar.t);
    announce(bar.t);
    const drawn = chart.current;
    if (!drawn) return;
    const mark = () => drawn.api.setCrosshairPosition(bar.c, bar.t as Time, drawn.price);
    // bring a session outside the view into it, at the same zoom
    const scale = drawn.api.timeScale();
    const view = scale.getVisibleLogicalRange();
    if (!view || (next >= view.from && next <= view.to)) return mark();
    const width = view.to - view.from;
    const from = next < view.from ? next - 0.5 : next + 0.5 - width;
    scale.setVisibleLogicalRange({ from, to: from + width });
    // the range lands on the next frame, and until then the time would be placed by the old one
    requestAnimationFrame(() => { if (chart.current === drawn) mark(); });
  };

  return (
    <section aria-label="Biểu đồ nến ngày">
      <div className="chart-head">
        <h2>Nến ngày</h2>
        <div className="buttons" role="group" aria-label="Khoảng thời gian">
          {SPANS.map(([n, name]) => (
            <button key={n} type="button" className="btn" aria-pressed={span === n} onClick={() => setSpan(n)}>{name}</button>
          ))}
        </div>
        <div className="buttons">
          <button type="button" className="btn" disabled={at <= 0} onClick={() => step(-1)}>Phiên trước</button>
          <button type="button" className="btn" disabled={at >= all.length - 1} onClick={() => step(1)}>Phiên sau</button>
        </div>
      </div>
      <Readout data={data} all={all} at={at} />
      <p className="sr-only" aria-live="polite">{announcement}</p>
      <div ref={box} className="chart-box" />
      <p className="muted">Mũi tên màu: khớp thật. Mũi tên xám: giả lập.</p>
      {(() => {
        const time = data.now?.slice(11, 16) ?? "";
        const weekday = data.now ? new Date(`${data.now.slice(0, 10)}T12:00:00+07:00`).getDay() : 0;
        const inSession = weekday >= 1 && weekday <= 5 && ((time >= "09:00" && time < "11:30") || (time >= "13:00" && time < "15:00"));
        const served = inSession ? data.tile?.served : undefined;
        const cadence = served ? "giá cập nhật mỗi 5 giây"
          : served === false || data.today?.source === "scan" ? "giá quét mỗi 2 phút" : null;
        return cadence && <p className="muted">{cadence}</p>;
      })()}
    </section>
  );
}

const FILTERS: [boolean | null, string][] = [[null, "Tất cả"], [false, "Khớp thật"], [true, "Giả lập"]];

function Orders({ data }: { data: ChartData }) {
  const [paper, setPaper] = useState<boolean | null>(null);
  const rows = [
    ...(data.real_trades ?? []).map((t) => ({ ...t, paper: false })),
    ...(data.paper_trades ?? []).map((t) => ({ ...t, paper: true })),
  ].filter((t) => paper == null || t.paper === paper)
    .sort((a, b) => `${b.day} ${b.time}`.localeCompare(`${a.day} ${a.time}`));
  return (
    <section className="detail-orders">
      <h2>Lệnh</h2>
      <div className="buttons" role="group" aria-label="Lọc lệnh">
        {FILTERS.map(([key, name]) => (
          <button key={name} type="button" className="btn" aria-pressed={paper === key} onClick={() => setPaper(key)}>{name}</button>
        ))}
      </div>
      {rows.length === 0 ? <p>Chưa có lệnh.</p> : (
        <div className="tablewrap" tabIndex={0}>
          <table>
            <thead><tr>
              <th>Ngày</th><th className="num">Giờ</th><th>Loại</th><th>Bên</th><th className="num">Số cổ phiếu</th><th className="num">Giá</th>
            </tr></thead>
            <tbody>
              {rows.map((t, i) => (
                <tr key={i}>
                  <td>{stamp(t.day)}</td>
                  <td className="num">{t.time}</td>
                  <td>{t.paper ? "Giả lập" : "Khớp thật"}</td>
                  <td>{t.side === "buy" ? "Mua" : "Bán"}</td>
                  <td className="num">{vnd(t.shares)}{t.odd ? " (lô lẻ)" : ""}</td>
                  <td className="num">{vnd(t.price)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted">Lệnh thật chỉ gồm lệnh hệ thống đã ghi lại.</p>
    </section>
  );
}

function Head({ symbol, data, alerts, overview }: { symbol: string; data: ChartData; alerts: Alert[]; overview: Overview | null }) {
  const kill = !!useStatus().status?.kill;
  const { tile } = data;
  const day = data.day ?? data.as_of;
  const all = bars(data.candles, data.today?.candle);
  const price = priceOf(data);
  const priced = (tile ? tile.as_of : data.as_of)?.slice(0, 10);
  const ref = refFor(data, all, priced ?? day);
  const alert = tile ? rowAlert(tile, alerts, kill) : null;
  const someServed = ((overview?.scan.fast?.listings?.served ?? 0) + (overview?.scan.fast?.indices?.served ?? 0)) > 0;
  const why = tile ? reason(tile, alert, kill, data.now?.slice(11, 16), alerts) : "";
  const held = tile?.held ?? data.held;
  return (
    <>
      <div className="detail-price">
        <h1>{symbol}</h1>
        <span className="figure">{vnd(price)}</span>
        {price != null && ref && (
          <span className={pctTone(price / ref - 1)}>{signed(price - ref)} ({pct(price / ref - 1)})</span>
        )}
        <span className="muted">
          {tile?.served === false && someServed && tile.as_of?.slice(11, 16)
            ? `giá lúc ${tile.as_of.slice(11, 16)}`
            : priceLabel(tile?.kind ?? data.kind)}{priced && priced !== day && ` ${stamp(priced)}`}
        </span>
        <span className="muted">
          {!held ? "Chưa nắm giữ" : tile ? `${vnd(tile.shares)} cp đang giữ` : "Đang nắm giữ"}
        </span>
      </div>
      {(alert || why) && (
        <div className="why">
          {alert && <><Chip level={alert.level} at={alert.at} /> <NewMark symbol={symbol} alert={alert} /></>}
          {why && <p>{why}</p>}
        </div>
      )}
    </>
  );
}

function Side({ data, overview }: { data: ChartData; overview: Overview | null }) {
  const status = useStatus().status;
  const { tile } = data;
  const day = data.day ?? data.as_of;
  const recorded = overview?.account.as_of?.slice(0, 10);
  const planStop = tile ? tile.plan_stop ?? tile.stop : null;
  // a server older than the page sends no phase: its alerts count as in the session
  const inSession = (status?.phase ?? overview?.phase ?? "open") === "open";
  return (
    <aside className="today-side">
      <section>
        <h2>Các mức giá</h2>
        <p className="muted">Khoảng cách so với giá. Cắt lỗ tính theo giá đóng cửa.</p>
        {levelRows(data).map((r) => (
          <Line key={r.label} name={r.label}>
            {vnd(r.price)} <span className="muted">{r.gap == null ? "" : pct(r.gap)}</span>
          </Line>
        ))}
      </section>
      {tile?.held && (
        <section>
          <h2>Đang giữ</h2>
          {recorded && recorded !== day && <p className="muted">Số của {stamp(recorded)}</p>}
          {!overview && <p className="muted">Không đọc được ngày của số tài khoản.</p>}
          <Line name="Số lượng">{vnd(tile.shares)}</Line>
          <Line name="Bán được">{vnd(tile.available)}</Line>
          <Line name="Đang về">{vnd(tile.settling)}</Line>
          <Line name="Giá vốn">{vnd(tile.cost)}</Line>
          <Line name="Lãi/lỗ" className={tone(tile.unrealized)}>{signed(tile.unrealized)} ({pct(tile.unrealized_pct)})</Line>
          {/* the tile's time is the price's, not the account's: without the overview no day is claimed */}
          <Line name={overview ? dayLabel(overview) : "Lãi/lỗ ngày"} className={tone(tile.day)}>{signed(tile.day)}</Line>
          <Line name="Tỷ trọng">{share(tile.weight)}</Line>
          <Line name="Nếu đóng cửa ở cắt lỗ" className={tone(tile.at_stop)}>{signed(tile.at_stop)}</Line>
        </section>
      )}
      {tile && (
        <section>
          <h2>Kế hoạch</h2>
          {!tile.action ? <p>Không có trong kế hoạch.</p> : (
            <>
              <Line name="Hành động">{actionVi[tile.action] ?? tile.action}</Line>
              <Line name="Vùng mua">{tile.zone && tile.zone.length > 1
                ? `${vnd(Math.min(...tile.zone))}–${vnd(Math.max(...tile.zone))}` : "—"}</Line>
              <Line name="Tỷ trọng mục tiêu">{share(tile.target)}</Line>
              {/* a later review may hold another stop: then this one is named as the plan's */}
              <Line name={planStop === tile.stop ? "Cắt lỗ" : "Cắt lỗ của kế hoạch"}>{vnd(planStop)}</Line>
              {data.plan_reason && <p>{data.plan_reason}</p>}
            </>
          )}
        </section>
      )}
      <section>
        <h2>Cảnh báo hôm nay</h2>
        {data.alerts.length === 0 ? <p>Không có.</p> : (
          <ul>
            {data.alerts.map((a, i) => (
              <li key={i}>
                <Chip level={a.level} at={a.at} /> {a.message}{inSession && a.active === false && " · đã qua"}
              </li>
            ))}
          </ul>
        )}
      </section>
    </aside>
  );
}

/** One listing: its price and why, the daily candles with the levels and trades, and everything held and planned. */
export default function Chart({ symbol, back }: { symbol: string; back: { href: string; label: string } }) {
  const [data, setData] = useState<ChartData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const { take } = useNews();
  const loaded = useRef<string | undefined>(undefined);     // the day of the candles on screen
  const strip = useRef<{ key: string; list: { id: string; tiles: Overview["tiles"] }[] } | null>(null);
  const kill = !!useStatus().status?.kill;

  useEffect(() => {
    let alive = true;
    // for the code strip and the account's day; without it the screen still stands
    getJSON<Overview>("/api/overview").then((o) => { if (alive) { setOverview((pushed) => pushed ?? o); take(o); } }).catch(() => {});
    return () => { alive = false; };
  }, [take]);

  useEffect(() => { if (overview) take(overview); }, [overview, take]);

  useEffect(() => {
    let alive = true;
    setData(null); setError(null);
    getChart(symbol)
      .then((d) => { if (alive) { loaded.current = d.day; setData(d); } })
      .catch((e: Error) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [symbol]);

  // Live: the overview (the account's day), today, the alerts and the tile change; the candles stay.
  useEffect(() => {
    let alive = true, reading = false, events: EventSource | null = null, retry: number | undefined;
    // yesterday's candle was only in ``today``: a new day reads the history again, until it succeeds
    const reread = () => {
      reading = true;
      getChart(symbol)
        .then((d) => { if (alive) { loaded.current = d.day; setData(d); } })
        .catch((e: Error) => console.warn("chart not reread", e))
        .finally(() => { reading = false; });
    };
    const connect = () => {
      if (typeof EventSource === "undefined") return;
      events = new EventSource(`/api/events?symbol=${encodeURIComponent(symbol)}`);
      // sent just before each chart event
      events.addEventListener("overview", (e) => {
        if (!alive) return;
        try { setOverview(JSON.parse((e as MessageEvent).data)); } catch { console.warn("bad overview event"); }
      });
      events.addEventListener("chart", (e) => {
        if (!alive) return;
        try {
          const p = JSON.parse((e as MessageEvent).data);
          setData((d) => (d ? { ...d, day: p.day ?? d.day, now: p.now ?? d.now, today: p.today ?? d.today,
            alerts: p.alerts ?? d.alerts, tile: p.tile ?? d.tile } : d));
          if (p.day && loaded.current && p.day !== loaded.current && !reading) reread();
        } catch { console.warn("bad chart event"); }
      });
      events.onerror = () => {
        if (!alive) return;
        if (events?.readyState === EventSource.CLOSED) {
          events.close();
          retry = window.setTimeout(connect, 5000);
        }
      };
    };
    connect();
    return () => { alive = false; events?.close(); window.clearTimeout(retry); };
  }, [symbol]);

  const shown = data?.symbol === symbol ? data : null;
  const empty = !!shown && bars(shown.candles, shown.today?.candle).length === 0;
  const gap = shown && gapNote(bars(shown.candles, shown.today?.candle), shown.day ?? shown.as_of);
  // the chart's alerts come without the symbol the shared rules match on
  const alerts = (shown?.alerts ?? []).map((a) => ({ ...a, symbol }));
  if (overview) {
    const key = orderKey(overview, groups(overview, kill), kill);
    const next = [{ id: "strip", tiles: overview.tiles }];
    strip.current = { key, list: strip.current?.key === key ? keepOrder(strip.current.list, next) : next };
  }

  return (
    <div className="today detail">
      <div className="today-main">
        <div className="buttons codes">
          <a className="btn" href={back.href}>← {back.label}</a>
          {overview && (
            <nav className="buttons codes" aria-label="Chọn mã">
              {strip.current?.list[0].tiles.map((t) => (
                <a key={t.symbol} className="btn" href={`#/chart/${t.symbol}`}
                  aria-current={t.symbol === symbol ? "page" : undefined}>{t.symbol}</a>
              ))}
            </nav>
          )}
        </div>
        <div className="detail-head">
          {shown ? <Head symbol={symbol} data={shown} alerts={alerts} overview={overview} /> : <h1>{symbol}</h1>}
        </div>
        {error && <p>{error.endsWith(": 404")
          ? `Chưa có dữ liệu cho mã ${symbol}. Chỉ xem được mã trong kế hoạch, đang giữ hoặc đã thu thập giá.`
          : `Lỗi tải biểu đồ: ${error}`}</p>}
        {!shown && !error && <p>Đang tải…</p>}
        {gap && (
          <div className="banner">
            <span>{gap}</span> <a href="#/control?section=run">Tới Thu thập dữ liệu</a>
          </div>
        )}
        {empty && <p>Chưa có dữ liệu giá.</p>}
        {shown && !empty && <PriceChart data={shown} />}
      </div>
      {shown && <Side data={shown} overview={overview} />}
      {shown && <Orders data={shown} />}
    </div>
  );
}
