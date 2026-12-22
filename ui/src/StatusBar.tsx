import type { Status as Data } from "./api";
import { minutesText } from "./statusText";

const hoursLeft = (sec: number) => {
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60);
  return h ? `còn ${h}h${m > 0 ? m + "p" : ""}` : `còn ${minutesText(m)}`;
};

const shortDate = (iso: string) => {
  const m = /(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  return m ? `${m[3]}/${m[2]} lúc ${m[4]}:${m[5]}` : iso;
};

export function StatusBarView({ status }: { status: Data }) {
  const { tcbs, scan, docgraph, collect } = status;
  return (
    <div className="statusbar">
      <span>
        {tcbs.expired
          ? <a href="#/control?section=login" className="tcbs-expired">TCBS: hết hạn</a>
          : tcbs.signed_in && tcbs.seconds_left === null
            ? <span className="muted">TCBS: chưa rõ hạn</span>
          : tcbs.signed_in
            ? <span className={tcbs.seconds_left! < 3600 ? "tcbs-warn" : "tcbs-ok"}>TCBS: {hoursLeft(tcbs.seconds_left!)}</span>
            : <span className="muted">TCBS: chưa đăng nhập</span>}
      </span>
      <span>
        {scan.running
          ? <>Quét: mỗi 2 phút{scan.last_ok ? ` · lần cuối ${scan.last_ok}` : ""}</>
          : <span className="muted">Quét: Không chạy</span>}
      </span>
      <span>DocGraph: {docgraph.configured ? "✓" : <span className="muted">chưa cấu hình</span>}</span>
      <span>Collect: {collect ? shortDate(collect.at) : <span className="muted">chưa chạy</span>}</span>
    </div>
  );
}
