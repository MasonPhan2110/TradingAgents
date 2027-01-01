import type { FastStatus, Progress, RunStatus, ScanStatus, Status, Tcbs } from "./api";
import type { StatusState } from "./status";

export type Part = { text: string; warn: boolean; link?: { href: string; label: string } };
export type Trouble = "lost" | "failing" | "stale" | null;

const WEEKDAYS = ["Chủ Nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];
const PHASES = { none: "không có phiên", before: "trước phiên", open: "trong phiên", after: "sau phiên" };
const LOGIN = "#/control?section=login";
const TASKS = "#/control?section=run";

export const fastServing = (fast?: FastStatus) => Boolean(
  fast?.running !== false && ((fast?.listings?.served ?? 0) + (fast?.indices?.served ?? 0) > 0),
);
const fallbackCounts = (fast?: FastStatus) => ({
  listings: Math.max(0, (fast?.listings?.total ?? 0) - (fast?.listings?.served ?? 0)),
  indices: Math.max(0, (fast?.indices?.total ?? 0) - (fast?.indices?.served ?? 0)),
});
const countText = (fast?: FastStatus) => {
  const { listings, indices } = fallbackCounts(fast);
  const parts = [listings ? `${listings} mã` : "", indices ? `${indices} chỉ số` : ""].filter(Boolean);
  return parts.length ? `, ${parts.join(" và ")} cập nhật mỗi 2 phút` : "";
};

/** Outside the session the scan loop is idle, so its count of failures would never clear. */
const failing = (scan?: ScanStatus) => Boolean(scan?.red && scan.in_session);

/** Why the numbers on screen may be old, worst first. */
export function trouble({ status, lost }: StatusState): Trouble {
  if (lost) return "lost";
  if (fastServing(status?.scan.fast)) return null;
  if (failing(status?.scan)) return "failing";
  if (status?.scan.stale && status.price?.kind === "live") return "stale";
  return null;
}

export function dayText({ day, phase }: Status): string | null {
  if (!day || !phase) return null;
  const [y, m, d] = day.split("-");
  const date = `${WEEKDAYS[new Date(day).getUTCDay()]} ${d}/${m}/${y}`;
  const words = PHASES[phase]; // a newer server may send a phase this page does not know
  return words ? `${date}, ${words}` : date;
}

export function priceText({ price, scan }: Status, t: Trouble): Part | null {
  const fast = scan.fast;
  if (fastServing(fast) && fast?.at) {
    if (t && price?.kind === "live") return { text: `Số cũ, quét lúc ${price.at}`, warn: true };
    return { text: `Giá đang khớp, cập nhật lúc ${fast.at}${countText(fast)}`, warn: false };
  }
  if (price === undefined) return null;
  if (price === null) return { text: "Chưa quét giá lần nào", warn: false };
  if (price.kind === "close") {
    const [, m, d] = price.at.split("-");
    return { text: `Giá đóng cửa ${d}/${m}`, warn: false };
  }
  if (price.kind === "last") return { text: `Giá quét cuối phiên ${price.at}`, warn: false };
  return t ? { text: `Số cũ, quét lúc ${price.at}`, warn: true }
    : { text: `Giá đang khớp, quét lúc ${price.at}`, warn: false };
}

export const minutesText = (m: number) => (m ? `${m} phút` : "dưới 1 phút");

/** The time left on the sign-in, from its seconds. */
export function timeLeft(seconds: number): string {
  const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60);
  return h ? `${h} giờ ${m} phút` : minutesText(m);
}

export function tcbsText({ signed_in, expired, expires_at, seconds_left: left }: Tcbs): Part {
  const again = { href: LOGIN, label: "Đăng nhập lại" };
  // expires_at is Hanoi time from the server: take its clock as written
  if (expired) return { text: `TCBS đã hết hạn lúc ${expires_at?.slice(11, 16)}`, warn: true, link: again };
  if (!signed_in) return { text: "TCBS chưa đăng nhập", warn: true, link: { href: LOGIN, label: "Đăng nhập" } };
  if (left === null) return { text: "TCBS chưa rõ hạn", warn: true, link: again };
  const rest = timeLeft(left);
  return left >= 3600 ? { text: `TCBS còn ${rest}`, warn: false } : { text: `TCBS còn ${rest}`, warn: true, link: again };
}

export type Banner = { id: "kill" | "lost" | "failing" | "stale"; text: string; action: "retry" | "tasks" | null };

/** The system banners, in the order they are shown. */
export function banners(s: StatusState): Banner[] {
  const { status, lost, lastOk } = s;
  const found: Banner[] = [];
  if (status?.kill) found.push({ id: "kill", text: "Khóa lệnh KILL đang bật. Chỉ tắt được ngoài giao diện này.", action: null });
  if (lost) {
    const since = lastOk ? ` từ ${lastOk}. Mọi màn đang giữ số cũ` : "";
    found.push({ id: "lost", text: `Mất kết nối tới TradingAgents${since}.`, action: "retry" });
  }
  if (status && failing(status.scan)) {
    const { failures, last_try, error } = status.scan;
    if (!lost && fastServing(status.scan.fast)) {
      const since = status.scan.last_ok ?? status.price?.at ?? last_try;
      const suffix = countText(status.scan.fast).replace(/^, /, ", trừ ").replace(/ cập nhật mỗi 2 phút$/, ".");
      found.push({ id: "failing", action: "tasks",
        text: `Tài khoản và lệnh khớp là số lúc ${since}, giá vẫn cập nhật${suffix || "."} Quét lỗi ${failures} lần liên tiếp, lần cuối lúc ${last_try}${error ? `: ${error}` : "."}` });
    } else {
      found.push({ id: "failing", action: "tasks",
        text: `Quét giá lỗi ${failures} lần liên tiếp, lần cuối lúc ${last_try}${error ? `: ${error}` : "."}` });
    }
  }
  // its time is the price's: scan.last_ok may be yesterday's
  if (!lost && !failing(status?.scan) && status?.scan.stale && status.price?.kind === "live") {
    if (status && fastServing(status.scan.fast)) {
      const since = status.scan.last_ok ?? status.price?.at;
      const suffix = countText(status.scan.fast).replace(/^, /, ", trừ ").replace(/ cập nhật mỗi 2 phút$/, ".");
      found.push({ id: "stale", action: "tasks",
        text: `Tài khoản và lệnh khớp là số lúc ${since}, giá vẫn cập nhật${suffix || "."} Bình thường đọc mỗi 2 phút.` });
    } else if (status?.scan.fast) found.push({ id: "stale", action: "tasks",
      text: `Số liệu đã cũ. Lần quét gần nhất lúc ${status.price?.at}, bình thường giá cập nhật mỗi 5 giây, tài khoản mỗi 2 phút.` });
    else found.push({ id: "stale", action: "tasks",
      text: `Số liệu đã cũ. Lần quét gần nhất lúc ${status?.price?.at}, bình thường quét mỗi 2 phút.` });
  }
  return found;
}

export type Strip = { state: "running" | "done" | "error"; text: string; href: string };

/** The five rooms: name, what happens there, first agent and how many; the order is the server's. */
export const ROOMS: [name: string, about: string, first: number, count: number][] = [
  ["Phân tích", "Bốn agent đọc dữ liệu cùng lúc, mỗi agent một góc nhìn. Xong cả bốn mới sang Tranh luận.", 0, 4],
  ["Tranh luận", "Phe mua nói trước, phe bán phản biện, rồi người chủ trì chốt.", 4, 3],
  ["Phương án", "Biến kết quả tranh luận thành phương án cụ thể.", 7, 1],
  ["Rủi ro", "Ba mức chấp nhận rủi ro lần lượt xét phương án.", 8, 3],
  ["Kết luận", "Đọc toàn bộ hồ sơ và đưa ra kết luận cuối.", 11, 1],
];

export const STEP_NAMES: Record<string, string> = {
  plan: "Đọc kế hoạch", world: "Đọc thị trường thế giới", news: "Đọc tin qua đêm", news_ai: "Phân tích tin",
  holdings: "Đánh giá danh mục", report: "Viết báo cáo", screen: "Lọc cổ phiếu trong rổ",
  breadth: "Tính độ rộng và điều kiện kích hoạt", indices: "Đọc chỉ số và kế hoạch", paper: "Khớp tài khoản giả lập",
  settle: "Đọc tài khoản và tổng kết xếp hạng cũ", context: "Phân tích vĩ mô và ngành", stance: "Quan điểm thị trường",
  cards: "Viết thẻ từng mã", recall: "Đọc lại phân tích cũ", debate: "Hội đồng tranh luận", cio: "Quyết định của CIO",
};

/** The debate round under way as "1/2" (the bear speaks last in each); null once both sides have finished. */
export function debateRound(progress: Extract<Progress, { kind: "agents" }>): { now: number; of: number } | null {
  const [bull, bear] = [progress.agents[4], progress.agents[5]];
  if (bull.state === "done" && bear.state === "done") return null;
  return { now: Math.min(progress.rounds.debate, bear.turn + 1), of: progress.rounds.debate };
}

/** Where a running command has got to, as the end of the strip's sentence. */
function position(progress: Progress | null | undefined): string {
  if (progress?.kind === "agents" && progress.room !== null) {
    const round = progress.room === 1 && progress.rounds.debate > 1 ? debateRound(progress) : null;
    return `, phòng ${ROOMS[progress.room][0]}${round ? `, lượt ${round.now}/${round.of}` : ""}`;
  }
  if (progress?.kind === "steps") {
    const at = progress.steps.findIndex((s) => s.state === "running");
    return at < 0 ? "" : `, bước ${at + 1}/${progress.steps.length}: ${STEP_NAMES[progress.steps[at].id]}`;
  }
  return progress?.kind === "collect" && progress.symbol ? `, ${progress.symbol} (${progress.index}/${progress.total})` : "";
}

const RUNS = new Map<string, (ticker?: string | null) => Record<Strip["state"], string>>([
  ["research", (t) => ({ running: `Đang phân tích ${t || "một mã"}`, done: t ? `Đã phân tích xong ${t}` : "Đã phân tích xong",
    error: `Phân tích ${t || "mã"} đã dừng vì lỗi` })],
  ["morning", () => ({ running: "Đang chạy báo cáo sáng", done: "Báo cáo sáng đã xong", error: "Báo cáo sáng đã dừng vì lỗi" })],
  ["evening", () => ({ running: "Đang chạy báo cáo chiều", done: "Báo cáo chiều đã xong", error: "Báo cáo chiều đã dừng vì lỗi" })],
  ["collect", () => ({ running: "Đang thu thập dữ liệu", done: "Thu thập dữ liệu đã xong", error: "Thu thập dữ liệu đã dừng vì lỗi" })],
  ["rank", () => ({ running: "Đang xếp hạng lại", done: "Xếp hạng lại đã xong", error: "Xếp hạng lại đã dừng vì lỗi" })],
]);

/** What the run strip says; null when idle or the command is unknown. */
export function runStrip({ status, command, ticker, progress }: RunStatus): Strip | null {
  const words = RUNS.get(command ?? "");
  if (!words || status === "idle") return null;
  const state = status === "started" ? "running" : status;
  let text = words(ticker?.replace(/\.VN$/, ""))[state];
  if (state === "running") text += position(progress);
  else if (state === "done" && progress?.kind === "agents" && progress.rating) text += `, kết luận ${progress.rating}`;
  return { state, text, href: "#/run" };
}
