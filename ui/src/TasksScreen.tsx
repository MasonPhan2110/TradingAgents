import { useEffect, useRef, useState } from "react";
import {
  getLoginReady, getTasks, postLogin, postResearch, postRun, type Analyses, type Status, type Tasks, type TaskId,
} from "./api";
import Confirm from "./Confirm";
import CopyCommand from "./CopyCommand";
import { CONTROL_SECTIONS, highlight, useHashParams } from "./hashParams";
import { useStatus } from "./status";
import { timeLeft } from "./statusText";
import {
  activityText, commandRow, confirmText, heading, isRunning, leansText, signedOut, taskRow, when, type CommandId,
} from "./tasksModel";

const TASKS_MS = 10_000;
const RUN = "#/run";

const COMMANDS: { id: CommandId; name: string; about: string }[] = [
  { id: "research", name: "Phân tích một mã", about: "12 agent ở 5 phòng cùng đánh giá một mã." },
  { id: "morning", name: "Báo cáo sáng", about: "Kế hoạch trong ngày, chạy trước phiên." },
  { id: "evening", name: "Báo cáo chiều", about: "Tổng kết phiên và xem kế hoạch còn đúng không." },
  { id: "collect", name: "Thu thập dữ liệu", about: "Tải dữ liệu thị trường mới nhất." },
  { id: "rank", name: "Xếp hạng lại", about: "Lập lại kế hoạch của rổ." },
];
const NAMES: Record<TaskId, string> = {
  scan: "Quét giá", morning: "Báo cáo sáng", evening: "Báo cáo chiều", collect: "Thu thập dữ liệu",
  research: "Phân tích mã", tcbs: "Đăng nhập TCBS", docgraph: "DocGraph", rank: "Xếp hạng",
};

/** The prototype's marks beside "Đang chạy" and "Bị chặn"; the words say the state. */
function StateIcon({ state }: { state: string }) {
  if (state === "running") {
    return (
      <svg className="task-icon" width="11" height="11" viewBox="0 0 12 12" aria-hidden="true">
        <path d="M3 1.5 10 6 3 10.5Z" fill="currentColor" />
      </svg>
    );
  }
  if (state !== "blocked") return null;
  return (
    <svg className="task-icon" width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
      <path d="M8 2 15 14H1Z" />
      <path d="M8 6.5v3.4M8 12v.01" />
    </svg>
  );
}

/** Read when the screen opens, every 10 s, and at once when a run starts or ends. */
export function useTasks(run: string): Tasks | null {
  const [tasks, setTasks] = useState<Tasks | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () => { getTasks().then((t) => { if (alive) setTasks(t); }).catch(() => {}); };
    load();
    const id = setInterval(load, TASKS_MS);
    return () => { alive = false; clearInterval(id); };
  }, [run]);
  return tasks;
}

function Commands({ status, tasks, lost }: { status: Status; tasks: Tasks | null; lost: boolean }) {
  const { refresh } = useStatus();
  const [code, setCode] = useState("");
  const [asking, setAsking] = useState<CommandId | null>(null);
  const [failed, setFailed] = useState<{ id: CommandId; text: string } | null>(null);
  const sending = useRef(false);
  const list = useRef<HTMLDivElement>(null);
  const busy = isRunning(status.run);
  const askedLocked = asking !== null && commandRow(asking, status, tasks, code, lost).locked;
  // dropped for good: a question that came back on its own would take the focus
  useEffect(() => { if (askedLocked) setAsking(null); }, [askedLocked]);
  // a refusal speaks of the run in progress
  useEffect(() => { if (!busy) setFailed(null); }, [busy]);

  const send = (id: CommandId) => {
    // a ref, not the state: a double click lands before the next render
    if (sending.current) return;
    sending.current = true;
    setAsking(null);
    setFailed(null);
    (id === "research" ? postResearch(code.trim().toUpperCase()) : postRun(id))
      .then(() => { refresh(); window.location.hash = RUN; })
      .catch((e: Error & { status?: number }) => {
        if (e.status === 409) refresh();
        const theirs = e.status === 400 || e.status === 409;
        setFailed({ id, text: theirs ? e.message : `Không chạy được: ${e.message}` });
      })
      .finally(() => { sending.current = false; });
  };

  return (
    <div ref={list}>
      {COMMANDS.map(({ id, name, about }) => {
        const row = commandRow(id, status, tasks, code, lost);
        return (
          <div className="cl" key={id}>
            <div className="cl-top">
              <div>
                <h3 id={`cl-${id}-name`}>{name}</h3>
                <p className="second">{about}</p>
                <p id={`cl-${id}-note`} className={row.warn ? "warn-text" : "muted"}>
                  {row.cost ? <><span className="cl-cost">{row.cost}</span>{row.note.slice(row.cost.length)}</> : row.note}
                </p>
              </div>
              <div className="cl-do">
                {id === "research" && (
                  <>
                    <label htmlFor="tasks-code">Mã</label>
                    <input id="tasks-code" className="cl-code" type="text" maxLength={6} autoComplete="off" value={code}
                      onChange={(e) => { setCode(e.target.value); setAsking(null); }}
                      onKeyDown={(e) => {
                        if (e.key !== "Enter") return;
                        // or the same key press would reach "Để sau" once the question takes the focus
                        e.preventDefault();
                        if (row.locked) return;
                        setFailed(null);
                        setAsking(id);
                      }} />
                  </>
                )}
                <button type="button" className="btn" data-cl={id} disabled={row.locked}
                  aria-describedby={`cl-${id}-name cl-${id}-note`}
                  onClick={() => { setFailed(null); if (id === "collect") send(id); else setAsking(id); }}>
                  {id === "research" ? "Phân tích" : "Chạy"}
                </button>
              </div>
            </div>
            {asking === id && !row.locked && (
              <Confirm
                text={<><b>Chạy bây giờ?</b> {confirmText(id)}</>}
                onOk={() => send(id)}
                onLater={() => { setAsking(null); list.current?.querySelector<HTMLElement>(`[data-cl="${id}"]`)?.focus(); }} />
            )}
            {failed?.id === id && <p className="warn-text" role="alert">{failed.text}</p>}
          </div>
        );
      })}
    </div>
  );
}

function tcbsLine({ tcbs, price }: Status): { text: string; warn: boolean } {
  const { expired, signed_in, expires_at, seconds_left: left } = tcbs;
  if (expired) {
    const kept = price?.kind === "live" ? ` Mọi màn đang giữ số của lần quét ${price.at}.` : "";
    return { text: `Đã hết hạn lúc ${expires_at?.slice(11, 16)}.${kept}`, warn: true };
  }
  if (!signed_in) return { text: "Chưa đăng nhập.", warn: true };
  if (left === null) return { text: "Chưa rõ hạn đăng nhập.", warn: true };
  return { text: `Còn ${timeLeft(left)}, hết hạn lúc ${expires_at?.slice(11, 16)}.`, warn: left < 3600 };
}

function Login({ status, hasKey, section, linkKey }: { status: Status; hasKey: boolean; section: string | null; linkKey: string }) {
  const { refresh } = useStatus();
  const [asked, setAsked] = useState<"link" | "button" | null>(null);
  const [otp, setOtp] = useState("");
  const [error, setError] = useState("");
  const sending = useRef(false);
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLElement>(null);
  const out = signedOut(status);
  const open = out || asked !== null;
  const line = tcbsLine(status);

  useEffect(() => { if (section === "login") setAsked("link"); }, [linkKey]);
  // only a click moves the focus into the box; a link keeps it on the panel
  useEffect(() => { if (asked === "button") input.current?.focus(); }, [asked]);

  const submit = () => {
    if (sending.current || otp.length !== 6) return;
    sending.current = true;
    setError("");
    postLogin(otp)
      .then(() => { setAsked(null); box.current?.focus(); refresh(); })
      .catch((e: Error) => { setError(e.message); input.current?.focus(); })
      // the code is kept nowhere once it has had its answer
      .finally(() => { setOtp(""); sending.current = false; });
  };

  return (
    <section ref={box} tabIndex={-1} data-section="login" aria-labelledby="tasks-login">
      <h2 id="tasks-login">Đăng nhập TCBS</h2>
      <p className={line.warn ? "warn-text" : "second"}>{line.text}</p>
      {!open ? (
        <button type="button" className="btn" onClick={() => setAsked("button")}>Đăng nhập lại</button>
      ) : hasKey ? (
        <>
          <label htmlFor="tasks-otp" className="second">Smart OTP 6 số trong app TCBS</label>
          <div className="cl-do">
            <input id="tasks-otp" ref={input} className="otp" type="text" inputMode="numeric" maxLength={6}
              autoComplete="one-time-code" value={otp}
              onChange={(e) => { setOtp(e.target.value.replace(/\D/g, "")); setError(""); }}
              onKeyDown={(e) => { if (e.key === "Enter") submit(); }} />
            <button type="button" className="btn primary" disabled={otp.length !== 6} onClick={submit}>Đăng nhập</button>
          </div>
          {error && <p className="warn-text" role="alert">{error}</p>}
        </>
      ) : (
        <>
          <p className="second">Máy này chưa lưu API key nên không nhập Smart OTP ở đây được. Mở terminal và chạy:</p>
          <CopyCommand command="tradingagents login tcbs" />
          <p className="second">Xong thì tải lại trang này.</p>
        </>
      )}
    </section>
  );
}

function System({ status, tasks }: { status: Status; tasks: Tasks | null }) {
  const { kill, collect, llm, day } = status;
  // the task's time carries its date; status.scan.last_ok is a bare clock
  const scanned = tasks?.tasks?.find((t) => t.id === "scan")?.at;
  const rounds = tasks?.rounds;
  const two = llm?.deep && llm.quick && llm.deep !== llm.quick;
  const rows: [string, string | number | null | undefined, string?][] = [
    ["Khóa lệnh KILL", kill === undefined ? null : kill ? "Đang bật" : "Tắt", kill ? "warn-text" : undefined],
    ["Quét giá gần nhất", scanned && when(scanned, day)],
    ["Thu thập gần nhất", collect && when(collect.at, day)],
    ["Nhà cung cấp AI", llm?.provider],
    [two ? "Model chính" : "Model", llm?.deep ?? llm?.quick],
    ...(two ? [["Model nhanh", llm.quick] as [string, string]] : []),
    ["Lượt tranh luận", rounds && (rounds.debate === rounds.risk ? rounds.debate : `Tranh luận ${rounds.debate}, rủi ro ${rounds.risk}`)],
  ];
  return (
    <section>
      <h2>Hệ thống</h2>
      {rows.map(([label, value, tone]) => (
        <div className="kv" key={label}><span className="second">{label}</span><span className={tone}>{value ?? "—"}</span></div>
      ))}
      <p className="muted">KILL chỉ xem được ở đây, không bật hay tắt được. Số lượt tranh luận đặt trong cấu hình.</p>
      <a className="btn" href="#/settings">Cài đặt</a>
    </section>
  );
}

function Analysed({ analyses, finished }: { analyses: Analyses | undefined; finished: boolean }) {
  return (
    <section>
      <h2>Phân tích AI hôm nay</h2>
      {analyses?.rows.length ? (
        <>
          {analyses.rows.map((r) => (
            <div className="kv" key={r.symbol}><b>{r.symbol}</b><span>{r.rating ?? "Chưa rõ"}</span></div>
          ))}
          <p className="muted">{leansText(analyses)}</p>
        </>
      ) : <p className="second">Chưa phân tích mã nào.</p>}
      {finished && <button type="button" className="btn" onClick={() => { window.location.hash = RUN; }}>Xem lại quá trình</button>}
    </section>
  );
}

export default function TasksScreen() {
  const { status, lost } = useStatus();
  const tasks = useTasks(`${status?.run?.id}:${status?.run?.status}`);
  const [hasKey, setHasKey] = useState(true);
  const { params, query } = useHashParams();
  const root = useRef<HTMLDivElement>(null);
  const section = params.get("section");
  const ready = status !== null;

  useEffect(() => {
    getLoginReady().then((r) => setHasKey(r.has_api_key)).catch(() => {});
  }, []);

  // Refreshes leave the deps alone, so a link highlights once.
  useEffect(() => {
    const target = CONTROL_SECTIONS.find((s) => s === section);
    if (!target) return;
    const el = root.current?.querySelector<HTMLElement>(`[data-section="${target}"]`);
    if (el) return highlight(el); // the cleanup drops the highlight on a new link and on unmount
  }, [query, ready]);

  if (!status) return <p>{lost ? "Không đọc được dữ liệu." : "Đang tải…"}</p>;
  const top = heading(status, lost);
  return (
    <div className="tasks" ref={root}>
      <div className="tasks-main">
        <div>
          <h1>{top.title}</h1>
          <p className="second">{top.sub}</p>
        </div>
        <section data-section="run" aria-labelledby="tasks-run">
          <h2 id="tasks-run">Chạy lệnh</h2>
          <Commands status={status} tasks={tasks} lost={lost} />
        </section>
        <section>
          <h2>Trạng thái tác vụ</h2>
          <table>
            <thead><tr><th scope="col">Tác vụ</th><th scope="col">Trạng thái</th><th scope="col">Ghi chú</th></tr></thead>
            <tbody>
              {tasks?.tasks?.map((t) => {
                const row = taskRow(t, status, hasKey);
                return (
                  <tr key={t.id}>
                    <td>{NAMES[t.id] ?? t.id}</td>
                    <td className={`task-${t.state}`}><StateIcon state={t.state} />{row.state}</td>
                    <td>{row.note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
        <section>
          <h2>Hoạt động hôm nay</h2>
          {tasks?.activity?.length
            ? tasks.activity.map((a, i) => (
              <div className="nk" key={i}><span className="muted">{a.at}</span><span>{activityText(a)}</span></div>
            ))
            : <p className="second">Chưa có hoạt động nào.</p>}
        </section>
      </div>
      <aside className="tasks-side">
        <Login status={status} hasKey={hasKey} section={section} linkKey={query} />
        <System status={status} tasks={tasks} />
        <Analysed analyses={tasks?.analyses}
          finished={status.run?.command === "research" && status.run.status === "done"
            && status.run.began?.slice(0, 10) === status.day} />
      </aside>
    </div>
  );
}
