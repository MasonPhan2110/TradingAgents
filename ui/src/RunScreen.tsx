import { useEffect, useRef, useState } from "react";
import { postResearch, postRun, type Progress, type RunLog, type RunStatus } from "./api";
import Confirm from "./Confirm";
import OfficeFloor from "./OfficeFloor";
import { agentViews, errorName, roomViews, runHeading, stepViews, symbolOf } from "./runModel";
import StateIcon from "./StateIcon";
import { useStatus } from "./status";
import { commandRow, confirmText, isRunning, type CommandId } from "./tasksModel";
import { useTasks } from "./TasksScreen";
import { runKey, useRun } from "./useRun";

const NEWEST = 8;

/** One agent's screen, small, for the room list. */
function Desk({ state }: { state: string }) {
  return (
    <svg width="26" height="26" viewBox="-20 -42 40 40" className={`g ${state}`} aria-hidden="true">
      <path className="mh" d="M-17 -39H17V-13H-17Z" />
      <path d="M-8 -7H8" stroke="var(--line-strong)" strokeWidth="2.4" />
      <path className="net" d="M-10 -32H8M-10 -26H4M-10 -20H9" />
      <path className="done-mark" d="m-8 -26 6 6 10 -12" />
      <path className="error-mark" d="M0 -34V-25M0 -19V-18.9" />
      <path className="stopped-mark" d="M-6 -32H-2V-20H-6ZM2 -32H6V-20H2Z" />
    </svg>
  );
}

function Log({ lines }: { lines: RunLog["lines"] }) {
  const [all, setAll] = useState(false);
  const newest = lines.filter((l) => l.note).slice(-NEWEST).reverse();
  const shown = all ? lines : newest;
  return (
    <section>
      <h2>Log chạy</h2>
      <div className={all ? "log-full" : undefined}>
        {shown.map((l, i) => (
          <div className="nk" key={i}>
            <span className="muted">{l.at}</span>
            <span className={l.note && l.text.endsWith("lỗi, lệnh đã dừng") ? "warn-text strong" : !all && i === 0 ? "strong" : undefined}>
              {l.text}
            </span>
          </div>
        ))}
      </div>
      {lines.length > newest.length && (
        <button type="button" className="link-btn" onClick={() => setAll(!all)}>
          {all ? "Thu gọn log" : `Xem cả log, ${lines.length} dòng`}
        </button>
      )}
    </section>
  );
}

function Rooms({ progress, symbol, ended, day, lines }: {
  progress: Progress; symbol: string; ended?: string | null; day?: string; lines: RunLog["lines"];
}) {
  const [picked, setPicked] = useState<number | null>(null);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const rooms = roomViews(progress);
  const shown = rooms[picked ?? (progress.kind === "agents" ? progress.room ?? 0 : 0)];
  return (
    <>
      <OfficeFloor rooms={rooms} agents={rooms.flatMap((r) => agentViews(progress, r.id, ended, day))} symbol={symbol}
        selected={shown.id} onSelect={setPicked} />
      <ul className="doc" aria-label="Các phòng">
        {rooms.map((r) => (
          <li key={r.id} className={r.state}>
            <button type="button" aria-pressed={r === shown} onClick={() => setPicked(r.id)}>
              <span>
                <span className="strong">{r.name}</span>
                <span className={`tt-p ${r.state}`}><StateIcon state={r.state} />{r.label}</span>
              </span>
              <span className="ds-ghe">{agentViews(progress, r.id).map((a) => <Desk key={a.id} state={a.desk} />)}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="duoi">
        <section aria-label="Phòng đang xem">
          <h2>{shown.name}</h2>
          <p className="second">{shown.about}</p>
          <ul className="ag-list">
            {agentViews(progress, shown.id, ended, day).map((a) => (
              <li className="ag" key={a.id}>
                <div>
                  <div className="strong">{a.name}</div>
                  <div className={`tt-p ${a.state}`}><StateIcon state={a.state} />{a.label}</div>
                </div>
                <div>
                  {a.full ? (
                    <>
                      <p className={open[a.id] ? "van" : "van cut"}>{a.text}</p>
                      <button type="button" className="link-btn" aria-expanded={Boolean(open[a.id])}
                        onClick={() => setOpen({ ...open, [a.id]: !open[a.id] })}>
                        {open[a.id] ? "Thu gọn" : "Xem đầy đủ"}
                      </button>
                    </>
                  ) : <p className="muted">{a.text}</p>}
                </div>
              </li>
            ))}
          </ul>
        </section>
        <Log lines={lines} />
      </div>
    </>
  );
}

function Steps({ progress, day, lines }: { progress: Progress; day?: string; lines: RunLog["lines"] }) {
  return (
    <div className="duoi">
      <section>
        <h2>Các bước</h2>
        <ol className="run-steps">
          {stepViews(progress, day).map((s) => (
            <li className="buoc" key={s.id}>
              <span className={`tt-p ${s.state}`}><StateIcon state={s.state} /></span>
              <span className={s.state === "running" ? "strong" : s.state === "waiting" || s.state === "skipped" ? "muted" : undefined}>
                {s.name}{s.ai && <span className="muted"> (gọi model AI)</span>}
              </span>
              <span className="muted">{s.label}</span>
            </li>
          ))}
        </ol>
      </section>
      <Log lines={lines} />
    </div>
  );
}

function Collect({ run, progress, lines }: {
  run: RunStatus; progress: Extract<Progress, { kind: "collect" }>; lines: RunLog["lines"];
}) {
  const { symbol, index, done, total, missing } = progress;
  const ended = run.status === "done";
  const words = ended && missing?.length
    ? `Đã duyệt ${total} mã, chưa lưu được đủ ${missing.length} mã: ${missing.join(", ")}. Chạy lại trong hôm nay.`
    : ended ? "Đã xong tất cả"
    : !symbol ? (run.status === "error" ? "Chưa tải mã nào" : "Đang đọc danh sách mã…")
    : run.status === "error" ? `Đã xong ${done} mã, dừng ở ${symbol}`
    : `Đã xong ${done} mã, đang tải ${symbol}`;
  return (
    <div className="duoi">
      <section>
        <h2>Tiến độ</h2>
        {symbol && <p className="big">{ended ? `${done}/${total} mã` : `${symbol} (${index}/${total})`}</p>}
        <div className="thanh" role="progressbar" aria-label="Số mã đã xong" aria-valuemin={0} aria-valuemax={total}
          aria-valuenow={done}>
          <span style={{ width: `${total ? (done / total) * 100 : 0}%` }} />
        </div>
        <p className="second">{words}</p>
      </section>
      <Log lines={lines} />
    </div>
  );
}

/** "Chạy lại từ đầu": the commands that call a model ask first. */
function Rerun({ run, lost }: { run: RunStatus; lost: boolean }) {
  const { status, lost: statusLost, refresh } = useStatus();
  // only the collect rule needs the tasks
  const tasks = useTasks(`${status?.run?.id}:${status?.run?.status}`);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const sending = useRef(false);
  const button = useRef<HTMLButtonElement>(null);
  // the tasks screen's lock: both readers can be the first to lose the server
  const row = status && commandRow(run.command as CommandId, status, tasks, symbolOf(run), lost || statusLost);
  const locked = !row || row.locked;
  const send = () => {
    if (sending.current) return;
    sending.current = true;
    setAsking(false);
    setError("");
    (run.command === "research" ? postResearch(symbolOf(run)) : postRun(run.command!))
      .then(() => refresh())
      .catch((e: Error & { status?: number }) => {
        if (e.status === 409) refresh();
        setError(e.status === 400 || e.status === 409 ? e.message : `Không chạy được: ${e.message}`);
      })
      .finally(() => { sending.current = false; });
  };
  return (
    <>
      <button ref={button} type="button" className="btn" disabled={locked}
        onClick={() => { setError(""); if (run.command === "collect") send(); else setAsking(true); }}>
        Chạy lại từ đầu
      </button>
      <div className="run-ask">
        {row?.locked && <p className={row.warn ? "warn-text" : "muted"}>{row.note}</p>}
        {asking && !locked && (
          <Confirm
            text={<><b>Chạy bây giờ?</b> {confirmText(run.command, true)}</>}
            onOk={send}
            onLater={() => { setAsking(false); button.current?.focus(); }} />
        )}
        {error && <p className="warn-text" role="alert">{error}</p>}
      </div>
    </>
  );
}

function Command({ run, log, lost }: { run: RunStatus; log: RunLog["lines"]; lost: boolean }) {
  const { progress } = run;
  const day = useStatus().status?.day;
  const top = runHeading(run, day);
  const failed = run.status === "error";
  const name = failed ? errorName(run, day) : "";
  return (
    <>
      <div className="run-head">
        <div>
          {/* not the line below: its minutes would be read out again and again */}
          <h1 tabIndex={-1} aria-live="polite">{top.title}</h1>
          <p className="second">{top.sub}</p>
        </div>
        {run.status === "done" && run.report && (
          <a className="btn primary" href={`#/reports?report=${encodeURIComponent(run.report)}`}>Đọc báo cáo</a>
        )}
        {failed && <Rerun run={run} lost={lost} />}
      </div>
      {failed && (
        <div className="loi-o">
          {name && <p className="warn-text strong">{name}</p>}
          <code>{run.error}</code>
          {/* the ranking saves its plan last, so no failure of it leaves a new one */}
          {run.command === "rank" && <p>Không có kế hoạch mới. Kế hoạch cũ, nếu có, vẫn đang được dùng.</p>}
        </div>
      )}
      {progress?.kind === "agents" ? <Rooms progress={progress} symbol={symbolOf(run)} ended={run.ended} day={day} lines={log} />
        : progress?.kind === "steps" ? <Steps progress={progress} day={day} lines={log} />
        : progress?.kind === "collect" ? <Collect run={run} progress={progress} lines={log} />
        : <Log lines={log} />}
    </>
  );
}

export default function RunScreen() {
  const { run, log, lost } = useRun();
  const idle = run?.status === "idle";
  useEffect(() => { if (idle) window.location.replace("#/control"); }, [idle]);
  // the 10 s status still says running when a run has just ended, which would keep the rerun locked
  const { refresh } = useStatus();
  const running = run !== null && isRunning(run);
  const wasRunning = useRef(running);
  useEffect(() => {
    if (wasRunning.current && !running) refresh();
    wasRunning.current = running;
  }, [running, refresh]);
  if (!run || idle) return <p>{lost ? "Không đọc được dữ liệu." : "Đang tải…"}</p>;
  return (
    <div className="tasks run">
      <a className="btn back" href="#/control">
        <span aria-hidden="true">‹</span> Tác vụ và hệ thống
      </a>
      {lost && <p className="warn-text" role="status">Mất kết nối, đang giữ nội dung đọc được lần cuối.</p>}
      {/* a new run drops the picked room, the opened texts and any pending question */}
      <Command key={runKey(run)} run={run} log={log} lost={lost} />
    </div>
  );
}
