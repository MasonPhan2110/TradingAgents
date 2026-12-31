/** The "Hôm nay" screen's words: groups, headline and the sentence per listing, from the server's numbers. */
import type { Alert, Overview, TileData, Tile } from "./api";
import { pct, share, stamp, vnd } from "./format";

export type GroupId = "urgent" | "open" | "wait" | "hold" | "watch" | "all";
export type Group = { id: GroupId; title: string; note: string; tiles: Tile[] };

/** Keep the last row order inside each group while prices alone are changing. */
export function keepOrder<G extends { id: string; tiles: Tile[] }>(previous: G[], next: G[]): G[] {
  return next.map((group) => {
    const old = previous.find((candidate) => candidate.id === group.id);
    if (!old) return group;
    const bySymbol = new Map(group.tiles.map((tile) => [tile.symbol, tile]));
    const ordered = old.tiles.map((tile) => bySymbol.get(tile.symbol)).filter((tile): tile is Tile => !!tile);
    const seen = new Set(ordered.map((tile) => tile.symbol));
    return { ...group, tiles: [...ordered, ...group.tiles.filter((tile) => !seen.has(tile.symbol))] };
  });
}

export const actionVi: Record<string, string> = { buy: "mua", add: "mua thêm", hold: "giữ", trim: "giảm bớt", sell: "bán" };

const RANK = { action: 0, watch: 1, info: 2 };
/** The price alerts, each with the words the headline puts after its symbol. */
const SAYS: Record<string, string> = {
  stop: "dưới cắt lỗ", near_stop: "gần cắt lỗ", take_profit: "tới mức chốt lời", floor: "sát sàn", ceiling: "sát trần",
  move: "biến động mạnh", in_zone: "trong vùng mua", buy_under_stop: "dưới cắt lỗ của kế hoạch", no_quote: "không đọc được giá",
  sell_pressure: "bị bán mạnh gần cắt lỗ", bid_dry: "bên mua cạn gần sàn",
};
const WORK = ["sell", "trim", "buy"];
/** Which kind holds a row among alerts of one level; a kind left out comes last. */
const FIRST: Record<string, number> = {
  stop: 0, take_profit: 1, floor: 1, ceiling: 1, near_stop: 2, buy_under_stop: 3, bid_dry: 4, sell_pressure: 5, move: 6,
};
const after = (a: Alert, b: Alert) =>
  RANK[a.level] - RANK[b.level] || (FIRST[a.kind] ?? 7) - (FIRST[b.kind] ?? 7) || b.at.localeCompare(a.at);
/** HOSE's closing auction, "HH:MM" in Hanoi. */
const ATC = { from: "14:30", to: "14:45" };

/** What is due for a listing now: with KILL on a buy is not work, it waits. */
const dueOf = (t: TileData, kill: boolean) => (kill && t.todo === "buy" ? "wait" : t.todo);
const isWork = (t: TileData, kill: boolean) => WORK.includes(dueOf(t, kill) ?? "");

export function rowAlert(t: TileData, alerts: Alert[], kill = false): Alert | null {
  let worst: Alert | null = null;
  for (const a of alerts) {
    if (a.symbol !== t.symbol || a.active === false || !(a.kind in SAYS)) continue;
    // a listing short of money, waiting for its tranche or held back by KILL is not to be looked at now
    if ((a.kind === "in_zone" || a.kind === "buy_under_stop") && dueOf(t, kill) !== "buy") continue;
    if (!worst || after(a, worst) < 0) worst = a;
  }
  return worst;
}

const heaviest = (a: Tile, b: Tile) => (b.weight ?? 0) - (a.weight ?? 0) || a.symbol.localeCompare(b.symbol);
const orderOf = (symbols: readonly string[]) => new Map(symbols.map((symbol, i) => [symbol, i]));
const ordered = <T extends { symbol: string }>(items: T[], symbols: readonly string[], fallback: (a: T, b: T) => number): T[] => {
  const rank = orderOf(symbols);
  return [...items].sort((a, b) => (rank.get(a.symbol) ?? Number.MAX_SAFE_INTEGER) - (rank.get(b.symbol) ?? Number.MAX_SAFE_INTEGER)
    || fallback(a, b));
};
// a server older than the page sends no phase: its alerts count as in the session
const inSession = (o: Overview) => (o.phase ?? "open") === "open";
const work = (o: Overview, kill: boolean, symbols: readonly string[] = []) => {
  const tiles = o.tiles.filter((t) => isWork(t, kill));
  return symbols.length ? ordered(tiles, symbols, heaviest) : tiles.sort(heaviest);
};

function urgent(o: Overview, kill: boolean, symbols: readonly string[] = []): { t: Tile; a: Alert }[] {
  if (!inSession(o)) return [];
  const found = o.tiles.flatMap((t) => {
    const a = rowAlert(t, o.alerts, kill);
    return a ? [{ t, a }] : [];
  });
  const rank = orderOf(symbols);
  return found.sort((x, y) => RANK[x.a.level] - RANK[y.a.level]
    || (rank.get(x.t.symbol) ?? Number.MAX_SAFE_INTEGER) - (rank.get(y.t.symbol) ?? Number.MAX_SAFE_INTEGER)
    || heaviest(x.t, y.t));
}

export function groups(o: Overview, kill = false): Group[] {
  const group = (id: GroupId, title: string, note: string, tiles: Tile[]): Group => ({ id, title, note, tiles });
  if (o.tiles.some((t) => t.todo === undefined))
    return [group("all", "Danh mục và kế hoạch", "", [...o.tiles].sort(heaviest))];
  const top = urgent(o, kill).map((u) => u.t);
  const rest = o.tiles.filter((t) => !top.includes(t)).sort(heaviest);
  const idle = rest.filter((t) => !t.todo);
  const planned = !!o.plan?.stance;
  const before = o.phase === "before" || o.phase === "none";
  return [
    group("urgent", "Cần xem bây giờ", "Xếp theo mức cảnh báo, rồi theo tỷ trọng", top),
    group("open", before ? "Việc theo kế hoạch" : "Kế hoạch còn mở", "Có việc cần làm theo kế hoạch",
      rest.filter((t) => isWork(t, kill))),
    group("wait", "Chờ điều kiện", "Mua khi đủ điều kiện hoặc đủ tiền", rest.filter((t) => dueOf(t, kill) === "wait")),
    group("hold", planned ? "Chỉ giữ" : "Đang giữ",
      planned ? "Không có việc theo kế hoạch" : "Chưa có việc vì chưa có kế hoạch", idle.filter((t) => t.held)),
    group("watch", "Theo dõi", "Có trong kế hoạch, chưa nắm giữ", idle.filter((t) => !t.held)),
  ].filter((g) => g.tiles.length);
}

/** At most three names, then how many are left. */
export const few = (items: string[]) =>
  items.length > 3 ? `${items.slice(0, 3).join(", ")} và ${items.length - 3} mã khác` : items.join(", ");

export const previousWorkday = (day: string) => {
  const d = new Date(`${day}T00:00:00Z`);
  do d.setUTCDate(d.getUTCDate() - 1);
  while (d.getUTCDay() % 6 === 0);
  return d.toISOString().slice(0, 10);
};

export function dayLabel(o: Pick<Overview, "day" | "account">): string {
  const { source, as_of, ref_as_of } = o.account;
  const day = as_of?.slice(0, 10);
  if (!source || !day || (source !== "close" && day === o.day)) return "Hôm nay";
  if (ref_as_of && ref_as_of !== previousWorkday(day)) return `Từ ${stamp(ref_as_of)} tới ${stamp(day)}`;
  return day === o.day ? "Hôm nay" : `Phiên ${stamp(day)}`;
}

export function isEmpty(o: Overview): boolean {
  return !o.account.source && !o.plan && !o.price && !o.scan.last_ok && !Object.keys(o.indices).length;
}

/** "Hôm nay lãi 265.000", or null without an account's day result. */
function dayResult(o: Overview): string | null {
  const v = o.account.day;
  if (!o.account.source || v == null) return null;
  const n = Math.round(v);
  return `${dayLabel(o)} ${n > 0 ? `lãi ${vnd(n)}` : n < 0 ? `lỗ ${vnd(-n)}` : "không đổi"}`;
}

function afterClose(o: Overview): { title: string; sub: string } {
  // a scan's price is stamped with its time only, and is today's
  const today = !!o.price && (o.price.at === o.day || !o.price.at.includes("-"));
  const pending = "Chạy báo cáo chiều để có giá đóng cửa.";
  if (!today) return { title: "Chưa có số của hôm nay", sub: pending };
  const result = dayResult(o);
  const noVerdict = result ? `${result}, chưa có kết luận theo giá đóng cửa` : "Chưa có kết luận theo giá đóng cửa";
  if (o.price?.kind !== "close") return { title: noVerdict, sub: pending };
  const { source, as_of } = o.account;
  const noAccount = "Báo cáo chiều chạy không có tài khoản TCBS.";
  // today's book, but the evening was written without it: a day result, no verdict on the close
  if (source && source !== "close" && as_of?.startsWith(o.day)) return { title: noVerdict, sub: noAccount };
  if (source !== "close" || as_of !== o.day)
    return { title: "Đã có giá đóng cửa, chưa đọc được tài khoản", sub: noAccount };
  const under = o.tiles.filter((t) => t.held && t.price != null && t.session_stop != null && t.price <= t.session_stop)
    .sort(heaviest).map((t) => t.symbol);
  const verdict = under.length
    ? `${under.length} mã đóng cửa dưới cắt lỗ: ${few(under)}`
    : "không mã nào đóng cửa dưới cắt lỗ";
  return { title: result ? `${result}, ${verdict}` : verdict[0].toUpperCase() + verdict.slice(1), sub: "" };
}

export function headline(o: Overview, kill = false, symbols: readonly string[] = []): { title: string; sub: string } {
  if (isEmpty(o)) return { title: "Chưa có dữ liệu", sub: "" };
  if (o.phase === "none") return { title: "Hôm nay không có phiên", sub: "Số dưới đây là của phiên gần nhất." };
  if (o.phase === "after") return afterClose(o);
  const due = work(o, kill, symbols);
  if (o.phase === "before") {
    const names = due.map((t) => `${t.symbol} ${actionVi[t.todo!]}`);
    const title = due.length ? `Kế hoạch hôm nay có ${due.length} việc: ${few(names)}` : "Kế hoạch hôm nay không có việc mới";
    return { title, sub: "Phiên mở lúc 9:00." };
  }
  const top = urgent(o, kill, symbols);
  // every alert, not only the row's: a later action alert must not hide the stop to decide on before ATC
  const stopped = symbols.length ? ordered(o.tiles, symbols, heaviest) : [...o.tiles].sort(heaviest);
  const stops = stopped.map((t) => t.symbol).filter((s) => o.alerts.some(
    (a) => a.symbol === s && a.kind === "stop" && a.level === "action" && a.active !== false));
  // `now` is Hanoi time as written
  const time = o.now.slice(11, 16);
  const atc = time >= ATC.to ? { title: "chờ giá đóng cửa", sub: "" }
    : time >= ATC.from ? { title: "đang là phiên ATC", sub: `Phiên ATC tới ${ATC.to}.` }
    : { title: "quyết định trước phiên ATC", sub: `Phiên ATC bắt đầu lúc ${ATC.from}.` };
  const sub = [
    stops.length ? atc.sub : "",
    due.length ? `Kế hoạch còn ${due.length} việc.` : "",
    o.fills_today ? `Hôm nay khớp ${o.fills_today} lần.` : "",
  ].filter(Boolean).join(" ");
  const index = o.alerts.find((a) => a.active !== false && a.level === "action"
    && (a.symbol === "VNINDEX" || a.symbol === "VN30") && (a.kind === "cross_cut" || a.kind === "fall"));
  let title = "Chưa có gì cần xem ngay";
  if (stops.length) title = `${few(stops)} dưới cắt lỗ: ${atc.title}`;
  else if (index?.kind === "cross_cut") title = `${index.symbol} đang vượt ngưỡng giảm tỷ trọng, chỉ tính khi đóng cửa`;
  else if (index) {
    const change = o.indices[index.symbol]?.change;
    title = `${index.symbol} giảm ${change == null ? "từ 3%" : share(change)} trong ngày`;
  } else if (top.length) title = `Cần xem ${top.length} mã: ${few(top.map((u) => `${u.t.symbol} ${SAYS[u.a.kind]}`))}`;
  return { title, sub };
}

/** "Đang dưới mức cắt lỗ 300 đồng (0,5%)." or "Cách mức …", from the price now; null without both numbers. */
function toStop({ price, stop }: TileData): string | null {
  if (price == null || stop == null || !price) return null;
  if (price === stop) return "Đang ở đúng mức cắt lỗ.";
  const where = price < stop ? "Đang dưới" : "Cách";
  return `${where} mức cắt lỗ ${vnd(Math.abs(price - stop))} đồng (${share(Math.abs(price - stop) / price)}).`;
}

// `zone` is the server's plausible two levels, as the scan reads them; `entry_zone` is the plan's raw list
const zoneOf = ({ zone }: TileData) => (zone && zone.length > 1 ? { low: Math.min(...zone), high: Math.max(...zone) } : null);
const range = (z: { low: number; high: number }) => `${vnd(z.low)}–${vnd(z.high)}`;
/** Where the price is now against the buy zone. */
function zoneText(t: TileData): string {
  const zone = zoneOf(t);
  if (!zone) return "";
  const where = t.price == null || (t.price >= zone.low && t.price <= zone.high) ? "Trong"
    : t.price > zone.high ? "Giá trên" : "Giá dưới";
  return `${where} vùng mua ${range(zone)}.`;
}
const UNDER_PLAN = "Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo.";

/** What is left to do about a stop crossed late in the session. */
const lateStop = (time: string) =>
  time >= ATC.to ? "Chờ giá đóng cửa."
    : time >= ATC.from ? `Đang là phiên ATC, tới ${ATC.to}.`
    : `Quyết định trước phiên ATC ${ATC.from}.`;

function alertText(t: TileData, a: Alert, time: string): string {
  const late = a.level === "action";
  switch (a.kind) {
    case "stop": {
      const gap = toStop(t) ?? "Đang dưới mức cắt lỗ.";
      // the alert may be older than the price: back above the stop, only the distance is said
      if (gap.startsWith("Cách")) return gap;
      return `${gap} ${late ? lateStop(time)
        : "Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15."}`;
    }
    case "near_stop": {
      const gap = toStop(t) ?? "Gần mức cắt lỗ.";
      if (!gap.startsWith("Cách") || t.at_stop == null) return gap;
      return `${gap} Nếu đóng cửa ở mức đó, ${t.at_stop < 0 ? "lỗ" : "lãi"} ${vnd(Math.abs(t.at_stop))}.`;
    }
    case "take_profit": {
      if (a.holds !== false || t.price == null || t.take_profit == null || !t.price)
        return t.take_profit == null ? "Đã tới mức chốt lời." : `Đã tới mức chốt lời ${vnd(t.take_profit)}.`;
      const gap = Math.abs(t.take_profit - t.price);
      return `Cách mức chốt lời ${vnd(gap)} đồng (${share(gap / t.price)}).`;
    }
    case "floor": return a.holds === false ? "Giá vừa rời vùng sát sàn." : "Giá sát sàn, có thể không bán được.";
    case "ceiling": return a.holds === false ? "Giá vừa rời vùng sát trần." : "Giá sát trần.";
    case "move": {
      const change = t.price != null && t.ref ? pct(t.price / t.ref - 1, 1) : "mạnh";
      return `Biến động ${change} trong ngày.${late ? " Cần tìm nguyên nhân." : ""}`;
    }
    case "in_zone": return zoneText(t) || "Trong vùng mua.";
    case "buy_under_stop": return UNDER_PLAN;
    case "no_quote": return "Không đọc được giá.";
    default: return "";
  }
}

const MEASURE: Record<string, string> = {
  above_ma50: "số mã trên MA50", above_ma200: "số mã trên MA200", up_20d: "số mã tăng trong 20 phiên",
};
const num = (v: number) => v.toLocaleString("vi-VN");

function waitingText(w: TileData["waiting_for"]): string {
  if (!w) return "Chờ điều kiện.";
  if (w.kind === "stop") return UNDER_PLAN;
  if (w.kind === "cash") return "Chưa đủ tiền mặt để mua.";
  const down = (direction: string) => (direction === "below" ? " trở xuống" : "");
  const rules: { text: string; sessions: number }[] = [];
  if (w.price)
    rules.push({
      text: `${w.price.index} đóng cửa từ ${num(w.price.level)}${down(w.price.direction) || " trở lên"}`,
      sessions: w.price.sessions ?? 1,
    });
  for (const r of w.breadth ?? []) {
    const text = r.measure !== "foreign_net" ? `từ ${num(r.level)}% ${MEASURE[r.measure] ?? r.measure}${down(r.direction)}`
      : r.level === 0 ? `khối ngoại ${r.direction === "below" ? "bán" : "mua"} ròng`
      : `khối ngoại từ ${num(r.level)}% khối lượng${down(r.direction)}`;
    rules.push({ text, sessions: r.sessions ?? 1 });
  }
  if (!rules.length) {
    const text = (w.text ?? "").replace(/\.\s*$/, "");
    return text ? `Chờ đợt ${w.tranche}: ${text}.` : `Chờ đợt ${w.tranche}.`;
  }
  const inARow = (n: number) => (n > 1 ? `, ${n} phiên liên tiếp` : "");
  const same = rules.every((r) => r.sessions === rules[0].sessions);
  const said = rules.map((r) => r.text + (same ? "" : inARow(r.sessions))).join(" và ");
  return `Chờ đợt ${w.tranche}: ${said}${same ? inARow(rules[0].sessions) : ""}.`;
}

function planText(t: TileData, alert: Alert | null, kill: boolean, stopDistanceSaid = false): string {
  const review = t.review;
  const order = t.order ? ` Theo báo cáo sáng: ${actionVi[t.order.side]} ${vnd(t.order.shares)} cổ phiếu.` : "";
  if (t.todo === "buy" && kill) return "KILL đang bật, không mua mới.";
  // the alert has said not to buy: nothing after it may say to, whatever the stop in force is
  const warned = alert?.kind === "buy_under_stop";
  // the plan's own level, not a review's lower one; an older server only sends the stop in force
  const planStop = t.plan_stop === undefined ? t.stop : t.plan_stop;
  const under = t.price != null && planStop != null && t.price <= planStop;
  if (t.todo === "buy" && (warned || under)) return warned ? "" : UNDER_PLAN;
  switch (t.todo) {
    case "sell": {
      // no target either means there is no plan to be off: the server sends 0 for a holding off the plan
      if (!t.action && t.target == null && review?.action === "sell") return `Lần xem lại ${stamp(review.day)} ghi bán.${order}`;
      if (!t.action) {
        const other = review && review.action !== "sell"
          ? ` Lần xem lại ${stamp(review.day)} ghi ${actionVi[review.action] ?? review.action}.` : "";
        return `Không có trong kế hoạch, cần bán.${other}${order}`;
      }
      const seen = review?.action === "sell" ? `Lần xem lại ${stamp(review.day)} ghi bán.` : "Cần bán.";
      return `${seen} Kế hoạch ghi ${actionVi[t.action] ?? t.action}.${order}`;
    }
    case "trim": {
      const why = t.weight != null && t.target != null
        ? `Tỷ trọng ${share(t.weight)}, mục tiêu ${share(t.target)}: cần bán bớt.` : "Cần bán bớt.";
      return why + order;
    }
    case "buy": {
      const why = !t.held ? (t.target != null ? `Mục tiêu ${share(t.target)}: cần mua.` : "Cần mua.")
        : t.weight != null && t.target != null
          ? `Tỷ trọng ${share(t.weight)}, mục tiêu ${share(t.target)}: cần mua thêm.` : "Cần mua thêm.";
      const where = alert?.kind === "in_zone" || t.price == null ? "" : zoneText(t);
      return why + (where && ` ${where}`) + order;
    }
    case "wait": {
      // the sentence is said once: by the alert, by the reason for waiting, or added after it
      if (t.waiting_for?.kind === "stop") {
        const planStop = t.plan_stop === undefined ? t.stop : t.plan_stop;
        if (!warned && t.price != null && planStop != null && t.price > planStop)
          return "Giá vừa lên lại trên mức cắt lỗ của kế hoạch, chờ đủ 2 phút mới tính là cần mua.";
        return warned ? "" : UNDER_PLAN;
      }
      return waitingText(t.waiting_for) + (under && !warned ? ` ${UNDER_PLAN}` : "");
    }
  }
  if (!t.held) return t.action ? "Trong kế hoạch, chưa có việc." : "Không có trong kế hoạch và chưa nắm giữ.";
  // a stop alert has already said the distance
  if (stopDistanceSaid || alert?.kind === "stop" || alert?.kind === "near_stop") return "";
  if (t.stop == null) return "Chưa có mức cắt lỗ.";
  return toStop(t) ?? (alert?.kind === "no_quote" ? "" : "Không đọc được giá.");
}

/** Why a listing is where it is: its alert, then what the plan says, both from the price now. */
export function reason(t: TileData, alert: Alert | null, kill: boolean, time = "", activeAlerts: Alert[] = []): string {
  if (t.todo === undefined) return "";     // a server older than the page
  const alerts = (activeAlerts.length ? activeAlerts : alert ? [alert] : [])
    .filter((a) => a.symbol === t.symbol && a.active !== false);
  const bidDry = alerts.find((a) => a.kind === "bid_dry");
  const selling = alerts.some((a) => a.kind === "sell_pressure");
  const flowAlert = alert?.kind === "bid_dry" || alert?.kind === "sell_pressure";
  const primary = alert && !flowAlert ? alertText(t, alert, time) : "";
  const bid = bidDry ? (alert?.kind === "floor" ? "Bên mua đang cạn." : "Bên mua đang cạn khi giá gần sàn.") : "";
  const sell = selling ? "Bên bán đang áp đảo trong 30 phút qua." : "";
  const distance = selling && alert?.kind !== "stop" && alert?.kind !== "near_stop" ? toStop(t) ?? "" : "";
  const stopDistanceSaid = !!distance || alert?.kind === "stop" || alert?.kind === "near_stop";
  return [primary, bid, sell, distance, planText(t, alert, kill, stopDistanceSaid)].filter(Boolean).join(" ");
}

/** Changes when the order is to be computed again: a slow scan ended, or a group or a row's alert changed. */
export function orderKey(o: Overview, list: Group[], kill = false): string {
  const row = (t: Tile) => {
    const alert = rowAlert(t, o.alerts, kill);
    return `${t.symbol}:${alert?.kind ?? ""}:${alert?.level ?? ""}`;
  };
  return `${o.scan.last_ok ?? ""}|${list.map((g) => `${g.id}:${g.tiles.map(row).sort().join(",")}`).join("|")}`;
}
