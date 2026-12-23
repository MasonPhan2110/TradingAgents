import { useEffect, useRef, useState } from "react";
import { getReports, type Report } from "./api";
import { useHashParams } from "./hashParams";
import ReportReader from "./ReportReader";
import { address, dayOf, FILTERS, matches, reportTitle } from "./reportsModel";
import { useStatus } from "./status";

function List({ reports, filter, query, onQuery }: {
  reports: Report[]; filter: string; query: string; onQuery: (q: string) => void;
}) {
  const of = (kind: string) => (kind === "all" ? reports : reports.filter((r) => r.type === kind));
  const found = of(filter).filter((r) => matches(r, query));
  const days = [...new Set(found.map((r) => r.date))];
  return (
    <>
      <div>
        <h1 tabIndex={-1}>Báo cáo</h1>
        <p className="account-sub">{reports.length ? `${reports.length} báo cáo` : "Chưa có báo cáo nào"}</p>
      </div>
      <div className="bc-loc">
        <div role="group" aria-label="Lọc theo loại">
          {FILTERS.map(([id, label]) => (
            // replace: Back leaves the list instead of walking through the filters tried
            <button key={id} type="button" className="btn" aria-pressed={filter === id}
              onClick={() => window.location.replace(address({ filter: id }))}>
              {label} {of(id).length}
            </button>
          ))}
        </div>
        <input type="text" autoComplete="off" aria-label="Tìm theo mã hoặc ngày" placeholder="Mã hoặc ngày, ví dụ 21/12"
          value={query} onChange={(e) => onQuery(e.target.value)} />
      </div>
      {days.map((day) => {
        const list = found.filter((r) => r.date === day);
        return (
          <section key={day}>
            <h2>{dayOf(list[0])}</h2>
            <ul>
              {list.map((r) => (
                <li key={r.name} className="dbc">
                  <a href={address({ filter, report: r.name })}>{reportTitle(r)}</a>
                  <span className="muted">{r.time}</span>
                  <span className="muted" aria-hidden="true">›</span>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      {!found.length && (
        <p className="account-sub">
          {reports.length ? "Không có báo cáo nào khớp bộ lọc."
            : "Báo cáo xuất hiện ở đây sau khi chạy báo cáo sáng, báo cáo chiều hoặc phân tích mã."}
        </p>
      )}
    </>
  );
}

export default function ReportsScreen() {
  const { params } = useHashParams();
  const name = params.get("report") || null;
  const filter = FILTERS.find(([id]) => id === params.get("filter"))?.[0] ?? "all";
  const [reports, setReports] = useState<Report[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");
  // the linked name the newest list was read for
  const [checked, setChecked] = useState<string | null>(null);
  // a run that ends while the screen is open adds a report
  const written = useStatus().status?.run?.report ?? null;

  const sent = useRef(0);
  const load = (asked: string | null) => {
    const mine = ++sent.current;
    setFailed(false);
    setChecked(null);
    getReports().then(
      (list) => { if (mine === sent.current) { setReports(list); setChecked(asked); } },
      () => { if (mine === sent.current) setFailed(true); },
    );
  };
  useEffect(() => load(null), []);

  const loaded = reports !== null;
  useEffect(() => {
    if (loaded && written && !reports.some((r) => r.name === written)) load(name);
  }, [written, loaded]);

  const report = reports?.find((r) => r.name === name);
  const missing = loaded && name !== null && !report;
  useEffect(() => {
    if (!missing) return;
    load(name);
    return () => setChecked(null);   // the next visit asks again
  }, [missing, name]);

  const screen = useRef<HTMLDivElement>(null);
  const shown = useRef(name);
  useEffect(() => {
    if (shown.current === name) return;
    shown.current = name;
    // "center" also brings back what stands above the title
    const heading = screen.current?.querySelector("h1");
    heading?.scrollIntoView?.({ block: "center" });
    heading?.focus({ preventScroll: true });
  }, [name]);

  return (
    <div className="account reports" ref={screen}>
      {report ? <ReportReader key={report.name} report={report} file={params.get("file")} filter={filter} />
        : reports && !name ? <List reports={reports} filter={filter} query={query} onQuery={setQuery} />
        : (
          <>
            <h1 tabIndex={-1}>Báo cáo</h1>
            {failed ? (
              <p role="alert">
                Không đọc được danh sách báo cáo. <button type="button" className="btn" onClick={() => load(name)}>Thử lại</button>
              </p>
            ) : missing && checked === name ? (
              <p>Không tìm thấy báo cáo này. <a className="btn" href={address({ filter })}>Danh sách báo cáo</a></p>
            ) : <p>Đang tải…</p>}
          </>
        )}
    </div>
  );
}
