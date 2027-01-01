import { useEffect, useRef, useState } from "react";
import {
  accountTitle, assumedFigures, assumedTitle, dayLeft, figures, knownGains, moveOf, noted, uniform, unpriced,
  type Figure, type Moves,
} from "./accountModel";
import { CONNECTION_LOST, useOverview, type Account as Data } from "./api";
import Distances from "./Distances";
import { pct, pctTone, share, signed, stamp, tone, vnd } from "./format";
import { useStatus } from "./status";
import { dayLabel, few } from "./today";
import { useAccount } from "./useAccount";
import { useNews } from "./news";

const START: Moves = { all: 0, own: {} };
const LOGIN = "#/control?section=login";

const percent = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toLocaleString("vi-VN")}%`;

function Figures({ list }: { list: Figure[] }) {
  return (
    <div className="account-figures" data-testid="account-figures">
      {list.map((f) => (
        <div key={f.name}>
          <div className="muted">{f.name}</div>
          <div className={"figure " + f.tone}>{f.value}</div>
          <div className="muted">{f.note}</div>
        </div>
      ))}
    </div>
  );
}

function Slider({ name, value, shown, extra, onChange }: {
  name: string; value: number; shown: string; extra?: string; onChange: (v: number) => void;
}) {
  return (
    <label className="account-slider">
      <b>{name}</b>
      <input type="range" min={-10} max={10} step={0.5} value={value} aria-label={name} aria-valuetext={shown}
        onChange={(e) => onChange(Number(e.target.value))} />
      <span className="num">{shown}</span>
      <span className="num muted">{extra}</span>
    </label>
  );
}

function Sliders({ account, moves, move }: { account: Data; moves: Moves; move: (m: Moves) => void }) {
  return (
    <section className="account-sliders">
      <h2>Đổi giá</h2>
      <div className="account-all">
        <Slider name="Cả danh mục" value={moves.all} shown={uniform(moves) ? percent(moves.all) : "khác nhau"}
          onChange={(all) => move({ all, own: {} })} />
        <button type="button" className="btn" onClick={() => move(START)}>Về 0%</button>
      </div>
      <div className="account-own">
        {account.rows.map((r) => (
          <Slider key={r.symbol} name={r.symbol} value={moveOf(moves, r.symbol)} shown={percent(moveOf(moves, r.symbol))}
            extra={vnd(r.price)} onChange={(v) => move({ all: moves.all, own: { ...moves.own, [r.symbol]: v } })} />
        ))}
      </div>
    </section>
  );
}

/** The roles are written out: on a phone the CSS turns the table into a list, which would drop them. */
function Table({ real, assumed, label }: { real: Data; assumed: Data | null; label: string }) {
  const shown = assumed ?? real;
  const [total, actualTotal] = [shown, real].map(knownGains);
  const left = (rows: Data["rows"]) => rows.length > 0 && <div className="muted">{noted("", rows)}</div>;
  const was = new Map(real.rows.map((r) => [r.symbol, r]));
  const missing = unpriced(shown).length;
  // a share of an incomplete capital would be wrong
  const weight = (v: number | null | undefined) => (missing ? "—" : share(v));
  const stockWeight = (a: Data) => weight(a.stocks != null && a.capital ? a.stocks / a.capital : null);
  const headers = ["Mã", "Số lượng", "Giá vốn", assumed ? "Giá giả định" : "Giá", label, "Lãi/lỗ", "Giá trị", "Tỷ trọng"];
  const cell = (i: number) => ({ role: "cell", className: "num", "data-label": headers[i] });
  const day = (v: number | null | undefined) => (assumed ? "flat" : tone(v));
  const actual = (text: string) => assumed && <div className="muted">thật {text}</div>;
  return (
    <section className="account-detail">
      <h2 id="account-detail">Chi tiết từng mã đang giữ</h2>
      <table role="table" aria-labelledby="account-detail">
        <thead role="rowgroup">
          <tr role="row">{headers.map((h) => <th key={h} role="columnheader" scope="col">{h}</th>)}</tr>
        </thead>
        <tbody role="rowgroup">
          {shown.rows.map((r) => {
            const change = r.price != null && r.ref ? r.price / r.ref - 1 : null;
            const now = was.get(r.symbol);
            return (
              <tr key={r.symbol} role="row">
                <th role="rowheader" scope="row">{r.symbol}</th>
                <td {...cell(1)}>
                  <div>{vnd(r.shares)}</div>
                  {r.available != null && <div className="muted">bán được {vnd(r.available)}, đang về {vnd(r.settling ?? 0)}</div>}
                </td>
                <td {...cell(2)}>{vnd(r.cost)}</td>
                <td {...cell(3)}>
                  <div>{vnd(r.price)}</div>
                  <div className="muted">
                    {r.price == null ? "Không có giá" : assumed ? `thật ${vnd(now?.price)}` : r.ref ? `tham chiếu ${vnd(r.ref)}` : ""}
                  </div>
                </td>
                <td {...cell(4)}>
                  <div className={day(r.day)}>{assumed ? "—" : signed(r.day)}</div>
                  {!assumed && change != null && <div className={"muted " + pctTone(change)}>{pct(change)}</div>}
                </td>
                <td {...cell(5)}>
                  <div className={tone(r.unrealized)}>{signed(r.unrealized)}</div>
                  <div className={"muted " + pctTone(r.unrealized_pct)}>{pct(r.unrealized_pct)}</div>
                  {actual(signed(now?.unrealized))}
                </td>
                <td {...cell(6)}>{vnd(r.value)}{actual(vnd(now?.value))}</td>
                <td {...cell(7)}>{weight(r.weight)}{actual(weight(now?.weight))}</td>
              </tr>
            );
          })}
        </tbody>
        <tfoot role="rowgroup">
          <tr role="row">
            <th role="rowheader" scope="row">{missing ? `${shown.rows.length - missing}/` : ""}{shown.rows.length} mã</th>
            <td {...cell(1)} />
            <td {...cell(2)} />
            <td {...cell(3)} />
            <td {...cell(4)}><span className={day(shown.day)}>{assumed ? "—" : signed(shown.day)}</span>{!assumed && left(dayLeft(shown))}</td>
            <td {...cell(5)}><span className={tone(total.unrealized)}>{signed(total.unrealized)}</span>{actual(signed(actualTotal.unrealized))}{left(shown.rows.filter((r) => r.unrealized == null))}</td>
            <td {...cell(6)}>{vnd(shown.stocks)}{actual(vnd(real.stocks))}</td>
            <td {...cell(7)}>{stockWeight(shown)}{actual(stockWeight(real))}</td>
          </tr>
        </tfoot>
      </table>
      <p className="muted">Bán được là phần đã về tài khoản. Lãi/lỗ chưa trừ lãi vay margin; giá vốn là số TCBS báo. Mã đã bán hết trong ngày không có trong bảng.</p>
    </section>
  );
}

export default function Account() {
  const { data: overview, error: overviewError } = useOverview();
  const { status, refresh } = useStatus();
  const { take } = useNews();
  const { real, assumed, answered, moves, error, move, stop, reload } = useAccount(overview);
  // the status line above reads again with the new numbers
  useEffect(() => {
    if (overview) refresh();
  }, [overview, refresh]);
  useEffect(() => { if (overview) take(overview); }, [overview, take]);

  const assuming = moves !== null;
  const start = useRef<HTMLButtonElement>(null);
  const back = useRef<HTMLButtonElement>(null);
  const [pressed, setPressed] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  // the pressed button leaves the screen: the focus goes to the one that undoes it, or to the title
  // when the data ended the assumption and it cannot be started again
  useEffect(() => {
    if (!pressed) return;
    const to = assuming ? back.current : start.current && !start.current.disabled ? start.current : heading.current;
    to?.focus();
  }, [assuming, pressed]);

  // wait for the overview or its failure, so that the day's label is not written twice
  if (!real || (!overview && !overviewError)) {
    return (
      <div className="account">
        {error && !real
          ? <><p role="alert">{error}</p><button type="button" className="btn" onClick={reload}>Thử lại</button></>
          : <p>Đang tải…</p>}
      </div>
    );
  }

  // never the record's own day, which would call a past session "Hôm nay"
  const day = overview?.day ?? status?.day ?? "";
  const { title, sub } = assumed && answered ? assumedTitle(assumed, answered) : accountTitle(real, day, overview?.plan ?? null);
  const missing = unpriced(real);
  const holds = real.rows.length > 0;
  return (
    <div className="account">
      {assuming && (
        <div className="assume-banner" role="alert">
          <p>Đang giả định giá. Các số bên dưới không phải số thật.</p>
          <button type="button" className="btn primary" ref={back} onClick={() => { setPressed(true); stop(); }}>Về số thật</button>
        </div>
      )}
      {overviewError && overviewError !== CONNECTION_LOST && <div className="banner" role="status">{overviewError}</div>}
      {error && <div className="banner" role="alert">{error}</div>}
      {real.book_error && (
        <div className="banner" role="status">
          Không đọc được tài khoản ({real.book_error}){real.as_of && `, đang hiện số lúc ${stamp(real.as_of)}`}.{" "}
          <a href={LOGIN}>Đăng nhập lại</a>
        </div>
      )}
      <div className="account-head">
        <div>
          <h1 ref={heading} tabIndex={-1}>{title}</h1>
          {sub && <p className="account-sub">{sub}</p>}
          {!real.source && <a href={LOGIN}>Đăng nhập TCBS</a>}
        </div>
        {!assuming && holds && (
          <div>
            <button type="button" className="btn" ref={start} disabled={missing.length > 0}
              aria-describedby={missing.length ? "assume-locked" : undefined}
              onClick={() => { setPressed(true); move(START); }}>Giả định giá</button>
            {missing.length > 0 && (
              <p id="assume-locked" className="muted">Thiếu giá {few(missing.map((r) => r.symbol))} nên chưa giả định được.</p>
            )}
          </div>
        )}
      </div>
      {real.source && <>
        <Figures list={assumed ? assumedFigures(real, assumed) : figures(real, day)} />
        {moves && <Sliders account={assumed ?? real} moves={moves} move={move} />}
        {holds && <>
          <Distances real={real} assumed={assumed} overview={overview} />
          <Table real={real} assumed={assumed} label={dayLabel({ day, account: real })} />
        </>}
      </>}
    </div>
  );
}
