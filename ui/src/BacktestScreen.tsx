import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { postBacktest, type Backtest, type BacktestTrade } from "./api";
import { chart, figures, parseCapital, seek, step, type Play } from "./backtestModel";
import { pct, pctTone, signed, vnd } from "./format";

const MIN_CAPITAL = 10_000_000;
const SPEEDS = [1, 10, 50, 100];
const SHOWN = 8;

type View = {
  capital: string; speed: number; result: Backtest | null; play: Play;
  runs: number; busy: boolean; error: string | null;
};
const EMPTY: View = {
  capital: "300.000.000", speed: 10, result: null, play: { state: "idle", at: 0 }, runs: 0, busy: false, error: null,
};
// outlives the screen, so leaving it keeps the result and a computation under way; a reload drops both
let kept = EMPTY;
const screens = new Set<() => void>();
const update = (change: (v: View) => Partial<View>) => {
  kept = { ...kept, ...change(kept) };
  screens.forEach((redraw) => redraw());
};
const subscribe = (redraw: () => void) => {
  screens.add(redraw);
  return () => {
    screens.delete(redraw);
    if (!screens.size && kept.play.state === "playing") kept = { ...kept, play: { ...kept.play, state: "paused" } };
  };
};
export const forgetBacktest = () => { kept = EMPTY; };

/** The run button is locked while it computes, so there is never a second request to race with. */
function compute(capital: number) {
  update(() => ({ busy: true, error: null }));
  postBacktest(capital).then(
    (result) => update((v) => ({
      busy: false, result, runs: v.runs + 1,
      play: { state: !result.days.length ? "idle" : screens.size ? "playing" : "paused", at: 0 },
    })),
    (e: Error) => update(() => ({ busy: false, error: e.message })),
  );
}

const date = (day: string) => `${day.slice(8, 10)}/${day.slice(5, 7)}/${day.slice(0, 4)}`;

function title(play: Play, sessions: number) {
  const n = Math.floor(play.at) + 1;
  return {
    idle: "Backtest trên dữ liệu quá khứ",
    playing: `Đang chạy, phiên ${n}/${sessions}`,
    paused: `Tạm dừng ở phiên ${n}/${sessions}`,
    done: `Đã chạy xong ${sessions} phiên`,
    stopped: `Đã dừng hẳn ở phiên ${n}/${sessions}`,
  }[play.state];
}

function Figures({ result, at, capital }: { result: Backtest | null; at: number; capital: number | null }) {
  const f = result && figures(result, at);
  const lacking = f && f.vn30 == null ? "không có dữ liệu VN30" : null;
  const list: [string, string, string, string][] = [
    ["Vốn ban đầu", vnd(result ? result.capital : capital), "", ""],
    ["Tài sản", vnd(f?.equity), "", ""],
    ["Lãi/lỗ", pct(f?.pct), f ? signed(f.gain) : "", pctTone(f?.pct)],
    ["VN30", pct(f?.vn30), lacking ?? "mua và giữ", pctTone(f?.vn30)],
    ["Alpha", pct(f?.alpha), lacking ?? "so với VN30, điểm %", pctTone(f?.alpha)],
    ["Sụt giảm lớn nhất", pct(f?.drawdown), "từ đỉnh tài sản", pctTone(f?.drawdown)],
  ];
  return (
    <div className="account-figures" data-testid="account-figures">
      {list.map(([name, value, note, colour]) => (
        <div key={name}>
          <div className="muted">{name}</div>
          <div className={"figure " + colour}>{value}</div>
          <div className="muted">{note}</div>
        </div>
      ))}
    </div>
  );
}

function Plot({ result, at }: { result: Backtest; at: number }) {
  const c = chart(result, at);
  const f = figures(result, at);
  const stroke = { fill: "none", vectorEffect: "non-scaling-stroke" } as const;
  const dot = { ...stroke, strokeWidth: 5, strokeLinecap: "round" } as const;
  // the lines start right of the widest y label
  const gutter = Math.max(0, ...c.ys.map((y) => y.t.length));
  return (
    <div className="bt-bieu">
      <div>
        <div className="bt-ve" style={{ left: `${gutter + 1}ch` }}>
          <svg viewBox="0 0 1000 320" preserveAspectRatio="none" role="img"
            aria-label={`Đường tài sản ${pct(f.pct)}${result.vn30 ? ` so với mua và giữ VN30 ${pct(f.vn30)}` : ""}`}>
            <path d={c.grid} stroke="var(--line)" {...stroke} />
            <path d={c.capital} stroke="var(--muted)" {...stroke} />
            <path d={c.now} stroke="var(--line-strong)" {...stroke} />
            {result.vn30 && <>
              <path className="bt-vn30" d={c.vn30} stroke="var(--accent)" strokeWidth="2" strokeDasharray="6 4" {...stroke} />
              <path d={c.vn30Dots} stroke="var(--accent)" {...dot} />
            </>}
            <path d={c.equity} stroke="var(--text)" strokeWidth="2" {...stroke} />
            <path d={c.equityDots} stroke="var(--text)" {...dot} />
          </svg>
          {c.xs.map((x) => <span key={x.x} className="bt-x" style={{ left: `${x.x}%`, transform: x.shift }}>{x.t}</span>)}
        </div>
        {c.ys.map((y) => <span key={y.t} className="bt-y" style={{ top: y.y }}>{y.t}</span>)}
      </div>
      <div>
        <span className="bt-the" style={{ top: c.y1 }}><span>Tài sản</span><span>{pct(f.pct)}</span></span>
        {c.y2 != null && <span className="bt-the vn30" style={{ top: c.y2 }}><span>VN30</span><span>{pct(f.vn30)}</span></span>}
      </div>
    </div>
  );
}

function Positions({ list }: { list: Backtest["days"][number]["positions"] }) {
  return (
    <section>
      <h2>Vị thế</h2>
      {!list.length && <p>Chưa giữ mã nào ở phiên này.</p>}
      <div className="bt-cuon">
        <table>
          <thead>
            <tr>{["Mã", "SL", "Giá vốn", "Giá", "Lãi/lỗ"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
          </thead>
          <tbody>
            {list.map((p) => {
              const gain = (p.price - p.cost) * p.shares;
              return (
                <tr key={p.symbol}>
                  <td><b>{p.symbol}</b></td>
                  <td className="num">{vnd(p.shares)}</td>
                  <td className="num">{vnd(p.cost)}</td>
                  <td className="num">{vnd(p.price)}</td>
                  <td className="num">
                    <div className={pctTone(p.price / p.cost - 1)}>{signed(gain)}</div>
                    <div className={"muted " + pctTone(p.price / p.cost - 1)}>{pct(p.price / p.cost - 1)}</div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Trades({ list }: { list: BacktestTrade[] }) {
  const [all, setAll] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const shown = (all ? list : list.slice(-SHOWN)).slice().reverse();
  return (
    <section>
      <h2 ref={heading} tabIndex={-1}>Lệnh khớp giả lập, {list.length} lệnh</h2>
      <div className="bt-cuon">
        <table>
          <thead>
            <tr>{["Ngày", "Lệnh", "SL", "Giá"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
          </thead>
          <tbody>
            {shown.map((t, i) => (
              <tr key={i}>
                <td>{date(t.day)}</td>
                <td>
                  {/* a dashed triangle marks a simulated fill, turned over for a sale */}
                  <svg className={t.side === "buy" ? "bt-fill" : "bt-fill sell"} width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M8 2 14.5 13.5H1.5Z" />
                  </svg>
                  {t.side === "buy" ? "Mua" : "Bán"} {t.symbol}
                </td>
                <td className="num">{vnd(t.shares)}</td>
                <td className="num">{vnd(t.price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!all && list.length > SHOWN && (
        // the button leaves with its press: the focus goes to the title of the list it opened
        <button type="button" className="btn" onClick={() => { setAll(true); heading.current?.focus(); }}>
          Xem tất cả {list.length} lệnh
        </button>
      )}
    </section>
  );
}

export default function BacktestScreen() {
  const { capital, speed, result, play, runs, busy, error } = useSyncExternalStore(subscribe, () => kept);
  const heading = useRef<HTMLHeadingElement>(null);
  const start = useRef<HTMLButtonElement>(null);
  const pause = useRef<HTMLButtonElement>(null);
  const resume = useRef<HTMLButtonElement>(null);
  const [focus, setFocus] = useState<{ on: typeof pause | typeof heading } | null>(null);
  useEffect(() => { focus?.on.current?.focus(); }, [focus]);
  // a reply takes the focus only if the user has not put it elsewhere meanwhile
  const waiting = useRef(busy);
  useEffect(() => {
    const answered = waiting.current && !busy;
    waiting.current = busy;
    if (answered && (document.activeElement === document.body || document.activeElement === start.current))
      (pause.current ?? start.current)?.focus();
  }, [busy]);

  const sessions = result?.days.length ?? 0;
  const shown = sessions ? result : null;     // a reply with a reason has nothing to draw
  const playing = play.state === "playing";
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => update((v) => ({ play: step(v.play, v.speed, sessions) })), 200);
    return () => clearInterval(timer);
  }, [playing, sessions]);

  const to = (state: Play["state"], on: typeof pause | typeof heading) => {
    update((v) => ({ play: { ...v.play, state } }));
    setFocus({ on });
  };
  const amount = parseCapital(capital);
  const low = amount < MIN_CAPITAL;

  const day = shown && shown.days[Math.floor(play.at)];
  const live = playing || play.state === "paused";
  return (
    <div className="account backtest">
      <div>
        <span className="chip gl">Giả lập</span>
        <h1 ref={heading} tabIndex={-1}>{title(play, sessions)}</h1>
        <p className="account-sub">
          {shown && day
            ? `Ngày ${date(day.day)}. Mua bán giả lập, không đụng tới tài khoản thật. Dữ liệu ${date(shown.days[0].day).slice(0, 5)} đến ${date(shown.days[sessions - 1].day)}.`
            : "Nhập vốn rồi bắt đầu. Mọi lệnh ở đây là giả lập, không đụng tới tài khoản thật."}
        </p>
      </div>
      <div className="bt-dk">
        <label className="bt-von">
          <span className="muted">Vốn (VND)</span>
          <input type="text" inputMode="numeric" value={capital} disabled={live || busy}
            onChange={(e) => {
              const typed = parseCapital(e.target.value);
              update(() => ({ capital: /\d/.test(e.target.value) ? vnd(typed) : "" }));
            }} />
        </label>
        {!live && (
          <button type="button" className="btn primary" ref={start} disabled={low || busy} onClick={() => compute(amount)}>
            {busy ? "Đang tính…" : shown ? "Chạy lại từ đầu" : "Bắt đầu"}
          </button>
        )}
        {playing && <button type="button" className="btn" ref={pause} onClick={() => to("paused", resume)}>Tạm dừng</button>}
        {play.state === "paused" && <button type="button" className="btn primary" ref={resume} onClick={() => to("playing", pause)}>Tiếp tục</button>}
        {live && <button type="button" className="btn" onClick={() => to("stopped", heading)}>Dừng hẳn</button>}
        <div className="bt-toc" role="group" aria-label="Tốc độ">
          <span className="muted">Tốc độ</span>
          {SPEEDS.map((s) => (
            <button key={s} type="button" className="btn" aria-pressed={speed === s} onClick={() => update(() => ({ speed: s }))}>×{s}</button>
          ))}
        </div>
      </div>
      {low && !live && <p className="banner" role="alert">Vốn tối thiểu 10.000.000 để mua được một lô.</p>}
      {error && <p className="banner" role="alert">{error}</p>}
      {result?.reason === "no_data" && (
        <p role="status">Chưa có dữ liệu 1 phút để chạy backtest. <a href="#/control?section=run">Thu thập dữ liệu</a></p>
      )}
      {result?.reason === "no_plan" && <p role="status">Chưa có kế hoạch nào trong khoảng dữ liệu, nên chưa chạy được backtest.</p>}
      {!!result?.unchecked.length && (
        <p className="banner" role="status">
          Không lấy được {result.unchecked.join(", ")}: các điều kiện mua thêm và giảm tỷ trọng theo chỉ số này không được kiểm tra.
        </p>
      )}
      <Figures result={shown} at={play.at} capital={low ? null : amount} />
      {shown && day && (
        <section>
          <div className="legend">
            <span><i className="bt-key" />Tài sản</span>
            {shown.vn30 && <span><i className="bt-key vn30" />Mua và giữ VN30</span>}
            <span><i className="bt-key von" />Vốn ban đầu</span>
          </div>
          <Plot result={shown} at={play.at} />
          <label className="account-slider bt-tua">
            <b>Tua tới phiên</b>
            <input type="range" min={0} max={sessions - 1} step={1} value={Math.floor(play.at)} disabled={busy} aria-valuetext={date(day.day)}
              onChange={(e) => update((v) => ({ play: seek(v.play, Number(e.target.value), sessions) }))} />
            <span className="num">{date(day.day)}</span>
          </label>
        </section>
      )}
      {shown && day && (
        <div className="bt-hai">
          <Positions list={day.positions} />
          <Trades key={runs} list={shown.trades.filter((t) => t.day <= day.day)} />
        </div>
      )}
    </div>
  );
}
