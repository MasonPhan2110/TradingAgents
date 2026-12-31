import { useEffect, useLayoutEffect, useRef, useState } from "react";
import AfterSession from "./AfterSession";
import { CONNECTION_LOST, useOverview, type Alert, type Overview, type Status, type Tile } from "./api";
import { pct, pctTone, share, signed, stamp, tone, vnd } from "./format";
import { DASHBOARD_SECTIONS, hashParams, highlight, useHashParams } from "./hashParams";
import Ruler from "./Ruler";
import { useStatus } from "./status";
import { dayLabel, groups, headline, isEmpty, keepOrder, reason, rowAlert, type Group } from "./today";
import TodaySide from "./TodaySide";
import { useNews } from "./news";

const LEVELS: [Alert["level"], string][] = [["action", "Hành động"], ["watch", "Theo dõi"], ["info", "Thông tin"]];
const LEVEL_NAME = Object.fromEntries(LEVELS) as Record<Alert["level"], string>;

export const Chip = ({ level, at }: { level: Alert["level"]; at?: string }) => (
  <span className={`today-level ${level}`}>{LEVEL_NAME[level]}{at && ` ${at}`}</span>
);

export function NewMark({ symbol, alert }: { symbol: string; alert: Alert | null }) {
  const { isNew } = useNews();
  return alert && isNew(symbol, alert.kind, alert.level) ? <span className="today-new">Mới</span> : null;
}

function Alerts({ o, open, toggle }: { o: Overview; open: boolean; toggle: () => void }) {
  const [level, setLevel] = useState<Alert["level"] | null>(null);
  const shown = o.alerts.filter((a) => !level || a.level === level);
  const codes = new Set(o.tiles.map((t) => t.symbol));
  const filters: [Alert["level"] | null, string][] = [[null, "Tất cả"], ...LEVELS];
  const missing = (o.phase ?? "open") === "open" && o.flow_missing;
  return (
    <section className="today-alerts" data-section="alerts" aria-label="Cảnh báo">
      {o.alerts.length === 0 ? <p className="muted">Chưa có cảnh báo hôm nay.</p> : (
        <button type="button" className="btn" aria-expanded={open} onClick={toggle}>
          {open ? "Ẩn cảnh báo" : `Xem ${o.alerts.length} cảnh báo hôm nay`}
        </button>
      )}
      {missing && <p className="muted">{missing}</p>}
      {open && o.alerts.length > 0 && (
        <>
          <div className="buttons" role="group" aria-label="Lọc cảnh báo">
            {filters.map(([key, name]) => (
              <button key={name} type="button" className="btn" aria-pressed={level === key} onClick={() => setLevel(key)}>
                {name} ({o.alerts.filter((a) => !key || a.level === key).length})
              </button>
            ))}
          </div>
          <ul>
            {shown.map((a) => (
              // newest first: keyed by the alert, so a new one does not take over the link that has the focus
              <li key={`${a.at} ${a.symbol} ${a.kind} ${a.level} ${a.message}`}>
                <span>{a.at}</span>
                <span><Chip level={a.level} /></span>
                <span>
                  {codes.has(a.symbol) ? <a href={`#/chart/${a.symbol}`}>{a.symbol}</a> : <b>{a.symbol}</b>} {a.message}
                  {/* a server older than the page sends no phase: its alerts count as in the session */}
                  {(o.phase ?? "open") === "open" && a.active === false && " · đã qua"}
                </span>
              </li>
            ))}
          </ul>
          {shown.length === 0 && <p>Không có cảnh báo mức này.</p>}
        </>
      )}
    </section>
  );
}

function Row({ t, o, kill }: { t: Tile; o: Overview; kill: boolean }) {
  const alert = rowAlert(t, o.alerts, kill);
  const { isNew } = useNews();
  const why = reason(t, alert, kill, o.now.slice(11, 16), o.alerts);
  // a price that is neither today's nor the day the screen's prices are from is dated
  const priced = t.price != null ? t.as_of?.slice(0, 10) : undefined;
  const old = priced && priced !== o.day && priced !== o.price?.at ? priced : null;
  const change = t.price != null && t.ref ? t.price / t.ref - 1 : null;
  const fast = o.scan.fast;
  const someServed = (fast?.listings?.served ?? 0) + (fast?.indices?.served ?? 0) > 0;
  const fallbackTime = !old && someServed && t.served === false && t.as_of?.slice(11, 16);
  const newRow = !!alert && isNew(t.symbol, alert.kind, alert.level);
  return (
    <li className={`today-row${alert ? " alerted" : ""}${newRow ? " new" : ""}`} data-symbol={t.symbol}>
      <div>
        <div><a className="code" href={`#/chart/${t.symbol}`}>{t.symbol}</a> {vnd(t.price)}{old && <span className="muted"> {t.kind === "close" ? "giá" : "giá quét"} {stamp(old)}</span>}{fallbackTime && <span className="muted today-price-time"> giá lúc {fallbackTime}</span>}</div>
        <div className="muted">{t.held ? `${vnd(t.shares)} cp · ${share(t.weight)}` : "Chưa nắm giữ"}</div>
      </div>
      <div className="row-why">
        {alert && <div><Chip level={alert.level} at={alert.at} /> <NewMark symbol={t.symbol} alert={alert} /></div>}
        {why && <p>{why}</p>}
      </div>
      <Ruler tile={t} />
      <div className="row-day">
        <div className={pctTone(change)}>{pct(change)}</div>
        <div className={"small " + tone(t.day)}>{signed(t.day)}</div>
      </div>
      <div className="row-result">
        <div className={tone(t.unrealized)}>{signed(t.unrealized)}</div>
        <div className={"small " + pctTone(t.unrealized_pct)}>{pct(t.unrealized_pct)}</div>
      </div>
    </li>
  );
}

function GroupBlock({ g, o, kill, open, toggle }: {
  g: Group; o: Overview; kill: boolean; open: boolean; toggle: (() => void) | null;
}) {
  return (
    <section className="today-group">
      <div className="group-head">
        <div>
          <h2>{g.title}</h2>
          <span className="muted">{g.note}</span>
          {toggle && (
            <button type="button" className="btn" aria-expanded={open} aria-controls={`group-${g.id}`} onClick={toggle}>
              {open ? "Thu gọn" : "Mở ra"}
            </button>
          )}
        </div>
        {open && <><span className="muted row-day">{dayLabel(o)}</span><span className="muted row-result">Lãi/lỗ</span></>}
      </div>
      <ul id={`group-${g.id}`} hidden={!open}>
        {g.tiles.map((t) => <Row key={t.symbol} t={t} o={o} kill={kill} />)}
      </ul>
    </section>
  );
}

function FirstSteps() {
  return (
    <>
      <p>Làm ba bước này một lần, theo thứ tự. Xong thì màn Hôm nay tự có số.</p>
      <ol className="steps">
        <li>
          <h2>Đăng nhập TCBS</h2>
          <p>Để lấy tài khoản, danh mục và giá.</p>
          <a className="btn primary" href="#/control?section=login">Đăng nhập</a>
        </li>
        <li>
          <h2>Thu thập dữ liệu</h2>
          <p>Tải nến ngày của 30 mã. Chạy được sau 15:00.</p>
          <a className="btn" href="#/control?section=run">Mở Tác vụ</a>
        </li>
        <li>
          <h2>Xếp hạng rổ VN30</h2>
          <p>Để có kế hoạch, vùng mua và cắt lỗ.</p>
          <a className="btn" href="#/control?section=run">Mở Chạy lệnh để xếp hạng</a>
        </li>
      </ol>
    </>
  );
}

export function TodayView({ overview: o, status }: { overview: Overview; status: Status | null }) {
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [holdOpen, setHoldOpen] = useState(true);
  const [jump, setJump] = useState(0);
  const kill = !!status?.kill;
  const rawList = groups(o, kill);
  const order = useRef<{ key: string; list: Group[] } | null>(null);
  const listKey = `${o.scan.last_ok ?? ""}|${rawList.map((g) => `${g.id}:${[...g.tiles].map((t) => `${t.symbol}:${rowAlert(t, o.alerts, kill)?.kind ?? ""}:${rowAlert(t, o.alerts, kill)?.level ?? ""}`).sort().join(",")}`).join("|")}`;
  if (!order.current || order.current.key !== listKey)
    order.current = { key: listKey, list: rawList };
  else order.current = { key: listKey, list: keepOrder(order.current.list, rawList) };
  const list = order.current.list;
  // The row link (or the row a deep link marked) that has the focus as this update renders. Read afresh each time:
  // only this update can have moved it, and a focus the person has since put elsewhere is theirs.
  const had = document.activeElement?.matches("[data-symbol], [data-symbol] a.code")
    ? (document.activeElement as HTMLElement) : null;
  const { query, revision } = useHashParams();

  // a deep link first opens what it points into, then marks it once that is drawn
  useEffect(() => {
    const params = hashParams();
    const symbol = (params.get("symbol") ?? "").toUpperCase();
    if (params.get("section") === "alerts") setAlertsOpen(true);
    if (list.some((g) => g.id === "hold" && g.tiles.some((t) => t.symbol === symbol))) setHoldOpen(true);
    setJump((n) => n + 1);
    // keyed on the raw query: overview refreshes must not re-highlight
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, revision]);
  useEffect(() => {
    if (!jump) return;
    const params = hashParams();
    const symbol = (params.get("symbol") ?? "").toUpperCase();
    const section = params.get("section") ?? "";
    let el = Array.from(document.querySelectorAll<HTMLElement>("[data-symbol]"))
      .find((r) => r.dataset.symbol === symbol) ?? null;
    if (!el && (DASHBOARD_SECTIONS as readonly string[]).includes(section))
      el = document.querySelector<HTMLElement>(`[data-section="${section}"]`);
    if (el) return highlight(el);
  }, [jump]);

  // a row that moves is taken out of the page, which drops its focus
  useLayoutEffect(() => {
    if (!had || document.activeElement === had) return;
    const symbol = had.closest<HTMLElement>("[data-symbol]")!.dataset.symbol!;
    const group = list.find((g) => g.tiles.some((t) => t.symbol === symbol));
    if (!group) return;
    let target: HTMLElement | null;
    if (group.id === "hold" && !holdOpen) {
      target = document.querySelector(`[aria-controls="group-${group.id}"]`);
    } else {
      target = document.querySelector(`[data-symbol="${symbol}"]`);
      if (had.matches("a")) target = target!.querySelector("a.code");
      else target!.tabIndex = -1;
    }
    target?.focus({ preventScroll: true });
  });

  const { title, sub } = headline(o, kill, list.flatMap((g) => g.tiles.map((t) => t.symbol)));
  if (isEmpty(o)) {
    return (
      <div className="today today-empty">
        <h1>{title}</h1>
        <FirstSteps />
      </div>
    );
  }
  const a = o.account;
  return (
    <div className="today">
      <div className="today-main">
        <h1>{title}</h1>
        {sub && <p className="today-sub">{sub}</p>}
        <div className="today-compact">
          <div><div>{dayLabel(o)}</div><div className={"figure " + tone(a.day)}>{signed(a.day)}</div></div>
          <div><div>Lãi/lỗ chưa chốt</div><div className={"figure " + tone(a.unrealized)}>{signed(a.unrealized)}</div></div>
        </div>
        <Alerts o={o} open={alertsOpen} toggle={() => setAlertsOpen(!alertsOpen)} />
        {o.phase === "after" && <AfterSession overview={o} status={status} />}
        <div data-section="holdings">
          {list.map((g) => (
            <GroupBlock key={g.id} g={g} o={o} kill={kill} open={g.id !== "hold" || holdOpen}
              toggle={g.id === "hold" ? () => setHoldOpen(!holdOpen) : null} />
          ))}
          {list.length > 0 && (
            <div className="legend">
              <span><i className="mark-stop" />Cắt lỗ</span>
              <span><i className="mark-zone" />Vùng mua</span>
              <span><i className="mark-cost" />Giá vốn</span>
              <span><i className="mark-price" />Giá</span>
              <span className="muted">Mọi thước cùng tỷ lệ. Cắt lỗ tính theo giá đóng cửa.</span>
            </div>
          )}
        </div>
      </div>
      <TodaySide overview={o} />
    </div>
  );
}

export default function Today() {
  const { data, error } = useOverview();
  const { status, refresh } = useStatus();
  const { take } = useNews();
  // the status line above reads again with the new numbers
  useEffect(() => {
    if (data) refresh();
  }, [data, refresh]);
  useEffect(() => { if (data) take(data); }, [data, take]);

  if (!data) {
    if (error) return <p>Không đọc được dữ liệu: {error}</p>;
    return (
      <div className="today today-loading" aria-busy="true">
        <h1>Đang tải số liệu</h1>
        {[46, 100, 100, 100, 100, 100].map((w, i) => <span key={i} className="skeleton" style={{ width: `${w}%` }} />)}
      </div>
    );
  }
  // a lost connection is the shell banner's to report once there are numbers to show
  return (
    <>
      {error && error !== CONNECTION_LOST && <div className="banner" role="status">{error}</div>}
      <TodayView overview={data} status={status} />
    </>
  );
}
