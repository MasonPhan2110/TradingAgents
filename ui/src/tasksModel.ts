/** What the tasks screen says: the server decides the states, these only put them into words. */
import type { Activity, Analyses, RunStatus, Status, Task, Tasks } from "./api";
import { minutesText, trouble } from "./statusText";

export type CommandId = "research" | "morning" | "evening" | "collect" | "rank";

const COMMANDS: Record<string, string> = {
  morning: "báo cáo sáng", evening: "báo cáo chiều", collect: "thu thập dữ liệu", rank: "xếp hạng lại",
};
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const what = (command: string | null | undefined, symbol: string | null | undefined) =>
  command === "research" ? `phân tích ${symbol ?? "một mã"}` : COMMANDS[command ?? ""] ?? "lệnh";

export const isRunning = (run: RunStatus | null | undefined) => run?.status === "running" || run?.status === "started";
export const signedOut = ({ tcbs }: Status) => tcbs.expired || !tcbs.signed_in;
export const validCode = (code: string) => /^[A-Z0-9]{3}(\.VN)?$/.test(code.trim().toUpperCase());

/** ``at`` as HH:MM, with its date when it is not ``day``; the server's clock is taken as written. */
export function when(at: string, day: string | undefined): string {
  const date = at.slice(0, 10) === day ? "" : `${at.slice(8, 10)}/${at.slice(5, 7)} `;
  return date + at.slice(11, 16);
}

export function heading(status: Status, lost: boolean): { title: string; sub: string } {
  const { tcbs, run } = status;
  const fault = trouble({ status, lost, lastOk: null, refresh: () => {} });
  const listingsServed = Boolean(status.scan.fast?.running !== false && (status.scan.fast?.listings?.served ?? 0) > 0);
  const running = isRunning(run);
  const title = fault === "lost" ? "Mất kết nối tới TradingAgents"
    : fault === "failing" ? `Quét giá lỗi ${status.scan.failures} lần liên tiếp`
    : tcbs.expired ? (listingsServed ? "TCBS đã hết hạn, tài khoản đang giữ số cũ" : "TCBS đã hết hạn, đang dừng quét giá")
    : !tcbs.signed_in ? "Chưa đăng nhập TCBS"
    : running ? `Đang chạy ${what(run!.command, run!.ticker?.split(".")[0])}`
    : tcbs.seconds_left !== null && tcbs.seconds_left < 3600
      ? `TCBS sắp hết hạn, còn ${minutesText(Math.floor(tcbs.seconds_left / 60))}`
    : "Hệ thống sẵn sàng, không có lệnh đang chạy";
  const sub = tcbs.expired ? (listingsServed ? "Đọc tài khoản, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập." : "Quét giá, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.")
    : signedOut(status) ? "Quét giá, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập."
    : running ? "Các lệnh khác chờ tới khi lệnh này xong."
    : "Mỗi lúc chỉ chạy một lệnh. Lệnh đã chạy thì không hủy được.";
  return { title, sub };
}

/** The part of the ranking's note that the list stresses. */
const RANK_COST = "Gọi model AI, tốn tiền, là lệnh tốn nhất, thường 20–40 phút.";

const NOTES: Record<CommandId, string> = {
  research: "Gọi model AI, tốn tiền",
  morning: "Gọi model AI, tốn tiền. Cần TCBS còn đăng nhập.",
  evening: "Gọi model AI, tốn tiền. Cần TCBS còn đăng nhập.",
  collect: "Không gọi model AI",
  rank: `${RANK_COST} Cần TCBS còn đăng nhập.`,
};

/** Whether a command's button is locked, and the line under it that says why or what it costs. */
export function commandRow(id: CommandId, status: Status, tasks: Tasks | null, code: string, lost: boolean):
  { locked: boolean; note: string; warn: boolean; cost?: string } {
  const locked = (note: string, warn = false) => ({ locked: true, note, warn });
  if (lost) return locked("Mất kết nối, chưa chạy được lệnh");
  if (id === "collect" && tasks?.collect_allowed === false) return locked("Chạy được sau 15:00");
  if ((id === "morning" || id === "evening" || id === "rank") && signedOut(status)) return locked("Bị chặn, cần đăng nhập TCBS", true);
  if (isRunning(status.run)) return locked("Chờ lệnh đang chạy xong. Mỗi lúc chỉ chạy một lệnh.");
  if (id === "research" && !validCode(code)) return locked("Nhập đủ 3 ký tự");
  return { locked: false, note: NOTES[id], warn: false, ...(id === "rank" && { cost: RANK_COST }) };
}

/** What the question says after "Chạy bây giờ?"; ``again`` is for running a failed command once more. */
export function confirmText(command: string | null | undefined, again = false): string {
  const who = command === "research" ? "12 agent" : command === "rank" ? "Xếp hạng lại" : "Báo cáo";
  const rerun = again ? " Chạy lại là gọi lại từ đầu." : "";
  const plan = command === "rank" ? " Kế hoạch hiện tại sẽ được thay khi chạy xong." : "";
  return `${who} gọi model AI nên tốn tiền.${rerun} Đã chạy thì không hủy được.${plan}`;
}

const STATES: Record<Task["state"], string> = {
  ready: "Sẵn sàng", running: "Đang chạy", blocked: "Bị chặn", off: "Tắt", waiting: "Chờ hết phiên",
};

function scanNote(task: Task, status: Status, at: string | null): string {
  if (task.state === "off") return "—";
  if (task.state === "blocked") {
    if (signedOut(status) || !task.failures) return "Cần đăng nhập TCBS";
    const last = status.scan.last_try;
    return `Lỗi ${task.failures} lần liên tiếp${last ? `, lần cuối ${last}` : ""}`;
  }
  if (task.phase === "none") return "Không có phiên";
  if (task.phase === "after") return "Hết phiên";
  if (task.phase === "before") return "Bắt đầu lúc 09:00";
  const fast = status.scan.fast;
  const served = fast && fast.running !== false && (fast.listings?.served ?? 0) > 0;
  return `${served ? "Giá mỗi 5 giây, tài khoản mỗi 2 phút" : "Mỗi 2 phút"}${at ? `, gần nhất ${at}` : ""}`;
}

export function taskRow(task: Task, status: Status, hasKey = true): { state: string; note: string } {
  const state = STATES[task.state] ?? "—";
  const at = task.at ? when(task.at, status.day) : null;
  const note = (): string => {
    if (task.id === "scan") return scanNote(task, status, at);
    if (task.id === "docgraph" || task.state === "off") return "—";
    if (task.id === "tcbs") {
      if (task.state !== "blocked") return at ? `Hết hạn lúc ${at}` : "—";
      return hasKey ? "Cần Smart OTP" : "Cần chạy lệnh trong terminal";
    }
    if (task.state === "running") return at ? `Từ ${at}` : "—";
    if (task.state === "blocked") return "Cần đăng nhập TCBS";
    if (task.id === "research") {
      return task.symbol && at ? `${task.symbol} ${task.error ? "lỗi" : "xong"} lúc ${at}` : "Mỗi lần một mã";
    }
    if (task.error) return `Lần chạy gần nhất lỗi: ${task.error}`;
    if (task.id === "collect") return at ? `Gần nhất ${at}` : "Chưa thu thập lần nào";
    return "Cần TCBS còn đăng nhập";
  };
  return { state, note: note() };
}

const SAVED: Record<string, string> = {
  morning: "báo cáo sáng", evening: "báo cáo chiều", ranking: "bản xếp hạng", research: "báo cáo phân tích",
};

export function activityText(item: Activity): string {
  const run = what(item.command, item.symbol);
  switch (item.kind) {
    case "run_start": return `Bắt đầu ${run}`;
    case "run_error": return `${capital(run)} dừng vì lỗi`;
    case "run_done":
      if (item.command !== "research") return `${capital(run)} xong`;
      return `${capital(run)} xong, ${item.rating ? `kết luận ${item.rating}` : "chưa đọc được kết luận"}`;
    case "report": {
      const symbol = item.type === "research" && item.symbol ? ` ${item.symbol}` : "";
      return `Đã lưu ${SAVED[item.type ?? ""] ?? "báo cáo"}${symbol}`;
    }
    case "collect": return `Thu thập dữ liệu xong, ${item.symbols} mã`;
    case "alert": {
      // "VN-Index" keeps its capital; a sentence loses it after the colon
      const message = (item.alert?.message ?? "").replace(/^\p{Lu}(?!\p{Lu})/u, (c) => c.toLowerCase());
      return `Cảnh báo ${item.alert?.symbol}: ${message}`;
    }
    default: return "";
  }
}

export function leansText({ buy, hold, sell, unknown }: Analyses): string {
  return `Nghiêng mua ${buy}, trung lập ${hold}, nghiêng bán ${sell}${unknown ? `, chưa rõ ${unknown}` : ""}`;
}
