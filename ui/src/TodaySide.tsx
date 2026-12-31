import { useState } from "react";
import type { Overview } from "./api";
import { idx, pct, pctTone, share, signed, stamp, tone, vnd, worldChange } from "./format";
import { dayLabel } from "./today";

const LOGIN = "#/control?section=login";
const STANCES: Record<string, string> = {
  defensive: "phòng thủ", neutral: "trung lập", aggressive: "tích cực", cash: "giữ tiền mặt",
};

export const Line = ({ name, children, className }: { name: React.ReactNode; children: React.ReactNode; className?: string }) => (
  <div className="kv"><span>{name}</span><span className={className}>{children}</span></div>
);

const Named = ({ mark, text }: { mark: string; text: string }) => <><i className={mark} aria-hidden="true" />{text}</>;

/** The server's world names in Vietnamese; one not listed is shown as sent. */
const WORLD: Record<string, string> = {
  "Brent oil": "Dầu Brent", Gold: "Vàng", "US dollar index": "Chỉ số USD", "US 10-year yield": "Lợi suất Mỹ 10 năm",
};

/** The day most rows are of: it is said once, at the top. */
function commonDay(dates: string[]): string | undefined {
  const count = (d: string) => dates.filter((x) => x === d).length;
  return [...dates].sort((a, b) => count(b) - count(a))[0];
}

/** Why the ranking should be run again, with a link to the commands that can run it. It starts nothing itself. */
export function RerankSignals({ signals }: { signals: string[] }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <p className="warn-text">Có {signals.length === 1 ? "một" : signals.length} tín hiệu nên xếp hạng lại</p>
      <button type="button" className="btn" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Ẩn lý do" : "Xem lý do"}
      </button>
      {open && (
        <>
          <ul className="reasons">{signals.map((s) => <li key={s}>{s}</li>)}</ul>
          <a className="btn" href="#/control?section=run">Mở Chạy lệnh để xếp hạng lại</a>
        </>
      )}
    </>
  );
}

function AccountBlock({ o }: { o: Overview }) {
  const a = o.account;
  const error = a.book_error || o.scan.book_error;
  return (
    <section>
      <h2>Tài khoản</h2>
      {error && <p className="warn-text">Không đọc được tài khoản ({error}). <a href={LOGIN}>Đăng nhập lại</a></p>}
      {!a.source ? (
        !error && <p>Chưa đọc được tài khoản. <a href={LOGIN}>Đăng nhập</a></p>
      ) : (
        <>
          {a.as_of && !a.as_of.startsWith(o.day) && <p className="muted">Số của {stamp(a.as_of)}</p>}
          <div className="side-day">
            <div>{dayLabel(o)}</div>
            <div className={"figure " + tone(a.day)}>{signed(a.day)}</div>
          </div>
          <Line name="Tổng tài sản">{vnd(a.capital)}</Line>
          <Line name="Cổ phiếu">{vnd(a.stocks)}</Line>
          <Line name="Tiền mặt">{vnd(a.cash)}</Line>
          <Line name="Lãi/lỗ chưa chốt" className={tone(a.unrealized)}>{signed(a.unrealized)} ({pct(a.unrealized_pct)})</Line>
          <Line name="Nếu bán hết" className={tone(a.if_sold)}>{signed(a.if_sold)}</Line>
          <p className="muted">
            Đơn vị VND. Nếu bán hết đã trừ phí và thuế.{a.complete === false && " Thiếu giá vài mã."}
          </p>
        </>
      )}
    </section>
  );
}

function PlanBlock({ o }: { o: Overview }) {
  const p = o.plan;
  if (!p) {
    return (
      <section data-section="plan">
        <h2>Chưa có kế hoạch</h2>
        <p>Xếp hạng rổ VN30 để có vùng mua, cắt lỗ và tỷ trọng.</p>
        <a className="btn" href="#/control?section=run">Mở Chạy lệnh để xếp hạng</a>
      </section>
    );
  }
  const { stocks, capital } = o.account;
  const real = stocks != null && capital ? stocks / capital : null;
  const now = p.exposure_pct == null ? null : p.exposure_pct / 100;
  const most = p.target_pct == null ? null : p.target_pct / 100;
  const at = (v: number) => `${Math.min(100, Math.max(0, v * 100))}%`;
  const phase = o.phase ?? "open";
  return (
    <section data-section="plan">
      <h2>{p.stance ? `Kế hoạch: ${STANCES[p.stance] ?? p.stance}` : "Kế hoạch"}</h2>
      <p className="muted">Xếp hạng ngày {stamp(p.ranked_on)}</p>
      <p>Tỷ trọng cổ phiếu</p>
      <div className="exposure" role="img"
        aria-label={`Thực tế ${share(real)}, kế hoạch lúc này ${share(now, 0)}, tối đa ${share(most, 0)}`}>
        {real != null && <span className="exposure-real" style={{ width: at(real) }} />}
        {now != null && <span className="exposure-now" style={{ left: at(now) }} />}
        {most != null && <span className="exposure-most" style={{ left: at(most) }} />}
      </div>
      <Line name={<Named mark="mark-real" text="Thực tế" />}>{share(real)}</Line>
      <Line name={<Named mark="mark-now" text="Kế hoạch lúc này" />}>{share(now, 0)}</Line>
      <Line name={<Named mark="mark-most" text="Tối đa" />}>{share(most, 0)}</Line>
      {(phase === "open" || phase === "before") && o.rerank.length > 0 && <RerankSignals signals={o.rerank} />}
    </section>
  );
}

function MarketBlock({ o }: { o: Overview }) {
  const b = o.breadth, w = o.width;
  const foreign = w?.foreign_net ?? b?.foreign_net;
  const counted = (part: number | undefined) =>
    part == null || !w?.listings ? "—" : vnd(Math.round(part * w.listings));
  // breadth is the last evening's: its day is said unless that is today
  const dated = o.breadth_on !== o.day && (b?.above_ma50 != null || w?.foreign_net == null && foreign != null) && (
    <p className="muted">Theo báo cáo chiều {o.breadth_on ? stamp(o.breadth_on) : "gần nhất"}</p>
  );
  const fallback = w?.foreign_net == null && foreign != null;
  const day = commonDay(o.world.map((r) => r.date));
  const fast = o.scan.fast;
  const someServed = (fast?.listings?.served ?? 0) + (fast?.indices?.served ?? 0) > 0;
  return (
    <section data-section="market">
      <h2>Thị trường</h2>
      {Object.entries(o.indices).map(([code, i]) => {
        const as = i.as_of?.slice(0, 10);
        const fallbackTime = someServed && i.served === false ? i.as_of?.slice(11, 16) : null;
        return (
          <Line key={code} name={as && as !== o.day ? `${code} (${stamp(as)})` : fallbackTime ? `${code} (lúc ${fallbackTime})` : code}>
            {idx(i.last)} <span className={pctTone(i.change)}>{pct(i.change)}</span>
          </Line>
        );
      })}
      {w?.up != null && <Line name="Số mã tăng / giảm">{w.listings ? `${counted(w.up)} / ${counted(w.down)}` : "—"}</Line>}
      {b?.above_ma50 != null && <Line name="Trên MA50">{share(b.above_ma50, 0)} số mã</Line>}
      {b?.above_ma200 != null && <Line name="Trên MA200">{share(b.above_ma200, 0)} số mã</Line>}
      {!fallback && dated}
      {foreign != null && <Line name="Khối ngoại ròng">{pct(foreign, 1)} khối lượng</Line>}
      {fallback && dated}
      {day && <h3>Thế giới, số ngày {stamp(day)}</h3>}
      {o.world.map((r) => {
        const name = WORLD[r.name] ?? r.name;
        return (
          <Line key={r.symbol} name={r.date === day ? name : `${name} (${stamp(r.date)})`} className={pctTone(r.change)}>
            {worldChange(r)}
          </Line>
        );
      })}
    </section>
  );
}

export default function TodaySide({ overview }: { overview: Overview }) {
  return (
    <aside className="today-side">
      <AccountBlock o={overview} />
      <PlanBlock o={overview} />
      <MarketBlock o={overview} />
    </aside>
  );
}
