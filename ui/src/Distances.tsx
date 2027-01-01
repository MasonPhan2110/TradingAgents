import { useRef, useState } from "react";
import { scaleX, sortRows, stopGap, type SortKey } from "./accountModel";
import type { Account, AccountRow, Overview } from "./api";
import { pct, pctTone, share, signed, tone, vnd } from "./format";
import PriceScale from "./PriceScale";
import { few } from "./today";

const SORTS: [SortKey, string][] = [["stop", "Gần cắt lỗ trước"], ["zone", "Gần vùng mua trước"], ["weight", "Tỷ trọng lớn trước"]];
const TICKS = [-10, -5, 5, 10];

/** How far the price is from the stop, in words. */
function cutWords(r: AccountRow) {
  const gap = stopGap(r);
  return r.stop == null ? "Chưa có mức cắt lỗ"
    : gap == null ? "—"
    : r.price === r.stop ? "Đúng mức cắt lỗ"
    : gap < 0 ? `Dưới ${share(-gap)}` : share(gap);
}

/** ``real`` orders and draws the row; ``assumed`` is the same listing at the assumed price, if there is one. */
function Row({ real, assumed, readAt, stopAlert }: { real: AccountRow; assumed?: AccountRow; readAt?: string; stopAlert: boolean }) {
  const shown = assumed ?? real;
  const under = !!shown.price && shown.stop != null && shown.price <= shown.stop;
  const change = shown.price != null && shown.ref ? shown.price / shown.ref - 1 : null;
  return (
    <li className={under || stopAlert ? "distances-row alerted" : "distances-row"} data-symbol={real.symbol}>
      <div>
        <a className="code" href={`#/chart/${real.symbol}`}>{real.symbol}</a>
        <div className="small muted">{vnd(real.shares)} cp</div>
      </div>
      <div className="num">
        <div>{vnd(shown.price)}</div>
        {assumed
          ? <div className="small muted">thật {vnd(real.price)}</div>
          : <><div className={"small " + pctTone(change)}>{pct(change)}</div>
            {readAt && <div className="small muted">lúc {readAt}</div>}</>}
      </div>
      <PriceScale row={real} assumed={assumed?.price} />
      <div className="num distances-cut"><span className="distances-name">Cách cắt lỗ: </span>{cutWords(shown)}
        {assumed && <div className="small muted">thật {cutWords(real)}</div>}
      </div>
      <div className="num">
        <div className={tone(shown.unrealized)}>{signed(shown.unrealized)}</div>
        <div className={"small " + pctTone(shown.unrealized_pct)}>{pct(shown.unrealized_pct)}</div>
        {assumed && <div className="small muted">thật {signed(real.unrealized)}</div>}
      </div>
      <div className={"num distances-at-stop " + tone(real.at_stop)}>
        <span className="distances-name">Nếu đóng cửa ở cắt lỗ: </span>{signed(real.at_stop)}
      </div>
    </li>
  );
}

function Total({ real }: { real: Account }) {
  // a server older than the page sends no total
  if (real.at_stop == null) return null;
  const left = real.rows.filter((r) => r.at_stop == null);
  const lacking = ([["mức cắt lỗ", left.filter((r) => r.stop == null)], ["giá vốn", left.filter((r) => r.stop != null)]] as const)
    .filter(([, rows]) => rows.length)
    .map(([name, rows]) => `${few(rows.map((r) => r.symbol))} chưa có ${name}`);
  const note = left.length ? ` (${real.rows.length - left.length}/${real.rows.length} mã; ${lacking.join("; ")})` : "";
  return (
    <p className="distances-total">
      Nếu mọi mã đóng cửa ở mức cắt lỗ: <b className={tone(real.at_stop)}>{signed(real.at_stop)}</b>, chưa trừ phí và thuế.{note}
    </p>
  );
}

export default function Distances({ real, assumed, overview }: { real: Account; assumed: Account | null; overview?: Overview | null }) {
  const [sort, setSort] = useState<SortKey>("stop");
  const [, refreshOrder] = useState(0);
  const at = new Map(assumed?.rows.map((r) => [r.symbol, r]));
  const someServed = ((overview?.scan.fast?.listings?.served ?? 0) + (overview?.scan.fast?.indices?.served ?? 0)) > 0;
  // the time of a fallback price, only when it has one and it is today's: a record's ``as_of`` may be a date alone
  const readAt = (r: AccountRow) => (!assumed && someServed && r.served === false && r.as_of?.slice(0, 10) === overview?.day
    ? r.as_of?.slice(11, 16) : undefined);
  const stopAlerts = new Set((overview?.alerts ?? []).filter((a) => a.kind === "stop" && a.active !== false).map((a) => a.symbol));
  const scanKey = overview?.scan.last_ok ?? "";
  const symbolKey = real.rows.map((r) => r.symbol).join(",");
  const order = useRef<{ scanKey: string; symbolKey: string; sort: SortKey; before: Account | null; symbols: string[] } | null>(null);
  const sorted = () => ({ scanKey, symbolKey, sort, before: null, symbols: sortRows(real.rows, sort).map((r) => r.symbol) });
  const pressSort = (key: SortKey) => {
    setSort(key);
    order.current = { scanKey, symbolKey, sort: key, before: null, symbols: sortRows(real.rows, key).map((r) => r.symbol) };
    refreshOrder((value) => value + 1);
  };
  if (!order.current || order.current.sort !== sort || order.current.symbolKey !== symbolKey) {
    order.current = sorted();
  } else if (order.current.scanKey !== scanKey) {
    // The overview leads the account request: the order waits for the account read after it.
    order.current = { ...order.current, scanKey, before: real };
  } else if (order.current.before && order.current.before !== real) {
    order.current = sorted();
  }
  const bySymbol = new Map(real.rows.map((r) => [r.symbol, r]));
  const rows = order.current.symbols.map((symbol) => bySymbol.get(symbol)).filter((r): r is AccountRow => !!r);
  return (
    <section className="distances">
      <div className="distances-title">
        <h2>Khoảng cách tới các mức giá</h2>
        <div role="group" aria-label="Sắp xếp">
          {SORTS.map(([key, name]) => (
            <button key={key} type="button" className="btn" aria-pressed={sort === key} onClick={() => pressSort(key)}>{name}</button>
          ))}
        </div>
      </div>
      <div className="legend">
        <span><i className="scale-key-under" />Dưới cắt lỗ</span>
        <span><i className="mark-zone" />Vùng mua</span>
        <span><i className="scale-key-cost" />Giá vốn</span>
        <span><i className="scale-key-move" />Từ tham chiếu tới giá</span>
        {assumed && <span><i className="scale-key-assumed" />Giá giả định</span>}
      </div>
      <div className="distances-row distances-head">
        <span>Mã</span>
        <span className="num">{assumed ? "Giá giả định" : "Giá"}</span>
        <div className="scale-ticks" aria-hidden="true">
          {TICKS.map((t) => (
            <span key={t} style={{ left: `${scaleX(100 + t, 100).x}%` }}>{pct(t / 100, 0)}</span>
          ))}
          <b style={{ left: `${scaleX(100, 100).x}%` }}>Giá thật</b>
        </div>
        <span className="num distances-cut">Cách cắt lỗ</span>
        <span className="num">Lãi/lỗ</span>
        <span className="num distances-at-stop">Nếu đóng cửa ở cắt lỗ</span>
      </div>
      <ul>
        {rows.map((r) => (
          <Row key={r.symbol} real={r} assumed={at.get(r.symbol)} readAt={readAt(r)} stopAlert={stopAlerts.has(r.symbol)} />
        ))}
      </ul>
      <Total real={real} />
    </section>
  );
}
