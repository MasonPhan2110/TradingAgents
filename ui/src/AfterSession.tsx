import { useEffect, useRef, useState } from "react";
import { postRun, type Overview, type Status } from "./api";
import { signed, stamp, tone } from "./format";
import { useStatus } from "./status";
import { dayLabel } from "./today";
import { RerankSignals } from "./TodaySide";

/** Each holding's result of the day, as a bar from the middle, scaled to the largest one. */
function Results({ o }: { o: Overview }) {
  const rows = o.tiles.filter((t) => t.held && t.day != null).sort((a, b) => Math.abs(b.day!) - Math.abs(a.day!));
  const most = Math.abs(rows[0]?.day ?? 0) || 1;
  return (
    <div>
      <h3>Kết quả ngày</h3>
      {o.account.source ? (
        <>
          <div>{dayLabel(o)}</div>
          <div className={"figure " + tone(o.account.day)}>{signed(o.account.day)}</div>
        </>
      ) : <p>Chưa đọc được tài khoản.</p>}
      {rows.map((t) => {
        const width = (Math.abs(t.day!) / most) * 50;
        return (
          <div className="result" key={t.symbol}>
            <span>{t.symbol}</span>
            <span className={tone(t.day)}>{signed(t.day)}</span>
            <span className="result-bar" aria-hidden="true">
              <i className={tone(t.day)} style={{ left: `${t.day! < 0 ? 50 - width : 50}%`, width: `${width}%` }} />
            </span>
          </div>
        );
      })}
    </div>
  );
}

function EveningReport({ o, status }: { o: Overview; status: Status | null }) {
  const { lost, refresh } = useStatus();
  const [step, setStep] = useState<"idle" | "asking" | "sent">("idle");
  const [failed, setFailed] = useState("");
  const sending = useRef(false);
  const said = useRef<HTMLParagraphElement>(null);
  const run = status?.run;
  useEffect(() => { if (step === "sent") said.current?.focus(); }, [step]);

  const ask = (next: "idle" | "asking") => { setFailed(""); setStep(next); };

  const confirm = () => {
    // a ref, not the state: a double click lands before the next render
    if (sending.current) return;
    sending.current = true;
    postRun("evening")
      // "sent" lasts until the server answers a question asked after it took the run
      .then(() => { setStep("sent"); refresh(() => setStep((s) => (s === "sent" ? "idle" : s))); })
      .catch((e: Error) => {
        setStep("idle");
        if (e.message.endsWith(": 409")) refresh();
        setFailed(e.message.endsWith(": 409") ? "Đang có lệnh khác chạy." : `Không chạy được: ${e.message}`);
      })
      .finally(() => { sending.current = false; });
  };

  const running = run?.status === "started" || run?.status === "running" ? run.command : null;
  const tcbs = status?.tcbs ?? o.tcbs;
  // whichever answer brings the close first: a second run would be paid for nothing
  const written = [o.price, status?.price].some((p) => p?.kind === "close" && p.at === o.day);
  let body;
  if (lost) body = <p>Mất kết nối, chưa chạy được.</p>;
  else if (running === "evening" || (!running && step === "sent")) {
    body = <p ref={said} role="status" tabIndex={-1}>Đang chạy báo cáo chiều.</p>;
  }
  else if (running) body = <p>Đang có lệnh khác chạy. Chờ xong rồi chạy báo cáo chiều.</p>;
  else if (written) {
    // the last run may be another day's, or another routine's: only today's evening report is this one
    const named = run?.report;
    const report = named?.includes("-evening_") && (named.includes(o.day) || named.includes(o.day.replaceAll("-", "")))
      ? named : null;
    body = (
      <a className="btn" href={report ? `#/control?report=${encodeURIComponent(report)}` : "#/control?filter=evening"}>
        Đọc báo cáo
      </a>
    );
  } else if (!tcbs.signed_in || tcbs.expired) {
    body = (
      <>
        <p>Cần đăng nhập TCBS trước.</p>
        <a href="#/control?section=login">Đăng nhập TCBS</a>
      </>
    );
  } else if (step === "asking") {
    body = (
      <div role="group" aria-label="Xác nhận chạy lệnh">
        <p>Báo cáo gọi model AI nên tốn tiền. Đã chạy thì không hủy được.</p>
        <div className="buttons">
          <button type="button" className="btn primary" onClick={confirm}>Xác nhận chạy</button>
          {/* the focus goes to the choice that spends nothing */}
          <button type="button" className="btn" autoFocus onClick={() => ask("idle")}>Để sau</button>
        </div>
      </div>
    );
  } else {
    body = <button type="button" className="btn" onClick={() => ask("asking")}>Chạy báo cáo chiều</button>;
  }
  return (
    <>
      <h3>Báo cáo chiều</h3>
      {body}
      <p role="status" className="warn-text">{failed}</p>
    </>
  );
}

/** The block above the groups once the session is over. */
export default function AfterSession({ overview: o, status }: { overview: Overview; status: Status | null }) {
  return (
    <section className="after">
      <h2>Tổng kết</h2>
      <div className="after-cols">
        <Results o={o} />
        <div>
          {o.plan && (
            <>
              <h3>Có nên xếp hạng lại không?</h3>
              {o.rerank.length > 0 ? <RerankSignals signals={o.rerank} /> : <p>Chưa có tín hiệu nên xếp hạng lại.</p>}
              <p className="muted">Bản đang dùng xếp hạng ngày {stamp(o.plan.ranked_on)}.</p>
            </>
          )}
          <EveningReport o={o} status={status} />
        </div>
      </div>
    </section>
  );
}
