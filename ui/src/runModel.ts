/** What the run screen says: the server gives the states, these put them into words. */
import type { Agent, Progress, RunStatus, StepState } from "./api";
import { debateRound, ROOMS, runStrip, STEP_NAMES } from "./statusText";
import { when } from "./tasksModel";

type Agents = Extract<Progress, { kind: "agents" }>;
export type ViewState = "waiting" | "running" | "done" | "skipped" | "error" | "stopped" | "not_run";

export const AGENT_NAMES: Record<string, string> = {
  market: "Thị trường", sentiment: "Tâm lý", news: "Tin tức", fundamentals: "Cơ bản", bull: "Phe mua", bear: "Phe bán",
  manager: "Chủ trì", trader: "Người lập", aggressive: "Mạo hiểm", conservative: "Thận trọng", neutral: "Trung lập",
  portfolio: "Quản lý",
};

/** HH:MM of the server's time, taken as written, with its date when it is not ``day``; an older server sends no day. */
const clock = (at: string | null | undefined, day?: string) => (at ? when(at, day ?? at.slice(0, 10)) : "—");

const inRoom = (progress: Agents, room: number) => progress.agents.slice(ROOMS[room][2], ROOMS[room][2] + ROOMS[room][3]);
const allDone = (agents: Agent[]) => agents.every((a) => a.state === "done");

function room(progress: Agents, i: number): { state: ViewState; label: string } {
  const agents = inRoom(progress, i);
  if (allDone(agents)) return { state: "done", label: "Xong" };
  if (progress.failed?.room === i) return { state: "error", label: "Lỗi" };
  if (agents.some((a) => a.state === "not_run")) return { state: "not_run", label: "Chưa chạy" };
  if (progress.room !== i) return { state: "waiting", label: "Chờ" };
  if (i === 1 && progress.rounds.debate > 1) {
    const round = debateRound(progress);
    return { state: "running", label: round ? `Lượt ${round.now}/${round.of}` : "Đang chốt" };
  }
  const done = agents.filter((a) => a.state === "done").length;
  return { state: "running", label: agents.length > 1 ? `Đang chạy, xong ${done}/${agents.length}` : "Đang chạy" };
}

export function roomViews(progress: Progress): { id: number; name: string; about: string; state: ViewState; label: string }[] {
  if (progress.kind !== "agents") return [];
  return ROOMS.map(([name, about], id) => ({ id, name, about, ...room(progress, id) }));
}

const NO_TEXT: Partial<Record<Agent["state"], string>> = {
  running: "Chưa có kết quả",
  error: "Không có kết quả. Nội dung lỗi ở phía trên.",
  stopped: "Không có kết quả, dừng khi phòng này gặp lỗi",
};

function agentLabel(a: Agent, ended: string | null | undefined, day?: string): string {
  switch (a.state) {
    case "running": return a.of > 1 ? `Đang làm lượt ${a.turn + 1}/${a.of}` : `Đang làm từ ${clock(a.started, day)}`;
    case "between": return `Xong lượt ${a.turn}/${a.of}, chờ lượt sau`;
    case "done": return `Xong lúc ${clock(a.ended, day)}`;
    case "error": return `Lỗi lúc ${clock(ended, day)}`;
    case "stopped": return `Đã dừng lúc ${clock(ended, day)}`;
    case "not_run": return "Chưa chạy";
    default: return "Chờ";
  }
}

/** One turn as plain words: the row already names the speaker, and markdown marks are not shown. */
export const plainTurn = (text: string) => text.trim()
  // on every line: a resumed run hands over several turns as one text
  .replace(/^[ \t]*(Bull|Bear|Aggressive|Conservative|Neutral) Analyst:\s*/gm, "")
  .replace(/\*\*([^*]+)\*\*/g, "$1")
  .replace(/^#{1,6}\s+/gm, "");

/** The agents of one room; ``ended`` is the run's, the time a broken or stopped agent stopped. */
export function agentViews(progress: Progress, roomId: number, ended?: string | null, day?: string):
  { id: string; name: string; state: ViewState; desk: ViewState; label: string; text: string; full: boolean }[] {
  if (progress.kind !== "agents") return [];
  return inRoom(progress, roomId).map((a) => {
    const turns = (a.turns ?? []).map(plainTurn);
    // a resumed run hands over several finished turns as one text, which then has no number
    const numbered = a.of > 1 && turns.length === a.turn;
    const text = turns.map((t, i) => (numbered ? `Lượt ${i + 1}/${a.of}. ${t}` : t)).join("\n\n");
    return {
      id: a.id, name: AGENT_NAMES[a.id] ?? a.id, state: a.state === "between" ? "waiting" : a.state,
      // as the prototype draws it: between turns the desk shows the turn done, the words say it waits
      desk: a.state === "between" ? "done" : a.state,
      label: agentLabel(a, ended, day), text: text || (NO_TEXT[a.state] ?? "—"), full: Boolean(text),
    };
  });
}

const STEP_LABELS: Record<StepState, (started: string, ended: string) => string> = {
  running: (started) => `Từ ${started}`,
  done: (_, ended) => `Xong lúc ${ended}`,
  error: (_, ended) => `Lỗi lúc ${ended}`,
  skipped: () => "Bỏ qua",
  not_run: () => "Chưa chạy",
  waiting: () => "Chờ",
};

export function stepViews(progress: Progress, day?: string): { id: string; name: string; ai: boolean; state: StepState; label: string }[] {
  if (progress.kind !== "steps") return [];
  return progress.steps.map((s) => ({
    id: s.id, name: STEP_NAMES[s.id] ?? s.id, ai: s.ai, state: s.state, label: STEP_LABELS[s.state](clock(s.started, day), clock(s.ended, day)),
  }));
}

export const symbolOf = (run: RunStatus) => run.ticker?.replace(/\.VN$/, "") ?? "";

function working(progress: Agents): string {
  const round = debateRound(progress);
  return [
    "4 agent đang phân tích cùng lúc",
    round ? `phe mua và phe bán đang tranh luận${round.of > 1 ? `, lượt ${round.now}/${round.of}` : ""}`
      : "đang chốt kết quả tranh luận",
    "đang lập phương án", "đang xét rủi ro", "đang chốt kết luận",
  ][progress.room ?? 0];
}

export function runHeading(run: RunStatus, day?: string): { title: string; sub: string } {
  const { status, progress, command } = run;
  const symbol = symbolOf(run);
  // an older server sends only the bare clocks
  const from = run.began ? clock(run.began, day) : run.started_at ?? "—";
  const to = run.ended ? clock(run.ended, day) : run.finished_at ?? "—";
  const agents = progress?.kind === "agents" ? progress : null;
  // the strip's words, without the place it adds
  const plain = runStrip({ ...run, progress: null })?.text ?? "Lệnh";

  if (status === "done") {
    if (agents) return {
      title: agents.rating ? `${symbol}: kết luận ${agents.rating}` : `${symbol}: đã xong, chưa đọc được kết luận`,
      sub: `Chạy từ ${from} đến ${to}. Đây là ý kiến của AI, không phải lệnh.`,
    };
    const missing = progress?.kind === "collect" ? progress.missing?.length : 0;
    const total = progress?.kind !== "collect" ? ""
      : missing ? `. Đã duyệt ${progress.total} mã, chưa lưu được đủ ${missing} mã` : `, đủ ${progress.total} mã`;
    return { title: plain, sub: `Chạy từ ${from} đến ${to}${total}.` };
  }
  if (status === "error") {
    const sub = `Bắt đầu ${from}, dừng lúc ${to}.`;
    if (agents && allDone(agents.agents)) return { title: `${symbol}: đã có kết luận nhưng lệnh dừng vì lỗi`, sub };
    const failed = agents?.failed;
    if (!failed) return { title: plain, sub };
    const where = failed.agent ? `agent ${AGENT_NAMES[failed.agent]}` : `phòng ${ROOMS[failed.room][0]}`;
    return {
      title: `${symbol}: dừng vì lỗi ở ${where}`,
      sub: failed.room < ROOMS.length - 1 ? `${sub} Các phòng sau chưa chạy.` : sub,
    };
  }
  const title = command !== "research" ? plain
    : agents && agents.room !== null ? `${symbol}: ${working(agents)}` : plain;
  return {
    title,
    sub: `Bắt đầu ${from}${run.elapsed_s == null ? "" : `, đã chạy ${Math.floor(run.elapsed_s / 60)} phút`}. Không hủy được. Rời màn này thì lệnh vẫn chạy.`,
  };
}

/** The line above the server's error text; "" when the text says enough. */
export function errorName({ progress, ended }: RunStatus, day?: string): string {
  if (progress?.kind !== "agents") return "";
  if (!progress.started) return "Không bắt đầu được";
  const { failed } = progress;
  if (!failed) return `Lệnh báo lỗi lúc ${clock(ended, day)}`;
  return failed.agent ? `Agent ${AGENT_NAMES[failed.agent]} báo lỗi lúc ${clock(ended, day)}`
    : `Phòng ${ROOMS[failed.room][0]} báo lỗi lúc ${clock(ended, day)}. Không xác định được agent nào lỗi.`;
}
