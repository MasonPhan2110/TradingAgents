/** The account screen's words, order and positions, from the server's numbers.
 * Not "account.ts": on a case-insensitive disk "./Account" (the screen) would then resolve to it. */
import type { Account, AccountRow, Overview } from "./api";
import { pct, share, signed, stamp, tone, vnd } from "./format";
import { dayLabel, few } from "./today";

export type Moves = { all: number; own: Record<string, number> };
export type SortKey = "stop" | "zone" | "weight";
export type Figure = { name: string; value: string; note: string; tone: string };

export function moveQuery(m: Moves): string {
  const p = new URLSearchParams({ all: String(m.all) });
  for (const [symbol, v] of Object.entries(m.own)) p.set(`pct.${symbol}`, String(v));
  return p.toString();
}

export const moveOf = (m: Moves, symbol: string) => m.own[symbol] ?? m.all;
export const uniform = (m: Moves) => Object.values(m.own).every((v) => v === m.all);
export const unpriced = (a: Account) => a.rows.filter((r) => r.price == null);

export const stopGap = (r: AccountRow) => (r.price && r.stop != null ? (r.price - r.stop) / r.price : null);
export const zoneGap = (r: AccountRow) => (r.price && r.zone ? Math.max(0, (r.price - r.zone[1]) / r.price) : null);

/** Smaller comes first: the heaviest listing has the smallest of its negated weights. */
const ORDER: Record<SortKey, (r: AccountRow) => number | null> = {
  stop: stopGap,
  zone: zoneGap,
  // by value, which orders as the weight does and is known without the cash
  weight: (r) => (r.value == null ? null : -r.value),
};

export function sortRows(rows: AccountRow[], key: SortKey): AccountRow[] {
  const of = (r: AccountRow) => ORDER[key](r) ?? Number.MAX_VALUE;
  return [...rows].sort((a, b) => of(a) - of(b) || a.symbol.localeCompare(b.symbol));
}

export function accountTitle(a: Account, day: string, plan: Overview["plan"]): { title: string; sub: string } {
  if (!a.source) return { title: "Chưa có số tài khoản", sub: "Đăng nhập TCBS để đọc." };
  if (!a.rows.length) {
    const title = a.capital == null ? "Chưa giữ mã nào, chưa đọc được tiền mặt" : `Tổng tài sản ${vnd(a.capital)}, chưa giữ mã nào`;
    return { title, sub: "" };
  }
  const missing = unpriced(a);
  if (missing.length) {
    return {
      title: `Thiếu giá ${few(missing.map((r) => r.symbol))}, tổng chưa đầy đủ`,
      sub: `Các tổng bên dưới chưa gồm ${missing.map((r) => `${vnd(r.shares)} cp ${r.symbol}`).join(", ")}.`,
    };
  }
  if (a.cash == null || a.capital == null) {
    return { title: `Cổ phiếu ${vnd(a.stocks)}, chưa đọc được tiền mặt`, sub: "Chưa tính được tổng tài sản và tỷ trọng." };
  }
  const label = dayLabel({ day, account: a });
  const result = a.day == null ? "" : `, ${label[0].toLowerCase()}${label.slice(1)} ${signed(a.day)}`;
  const read = a.as_of?.slice(0, 10);
  const noDay = a.day == null ? [] : dayLeft(a);
  const sub = [
    read && read !== day ? `Số của ${stamp(read)}.` : "",
    noDay.length ? `Kết quả ngày chưa gồm ${few(noDay.map((r) => r.symbol))}.` : "",
    a.stocks != null && a.capital ? `Cổ phiếu chiếm ${share(a.stocks / a.capital)} vốn.` : "",
    plan?.exposure_pct != null && plan.target_pct != null
      ? `Kế hoạch lúc này ${share(plan.exposure_pct / 100, 0)}, tối đa ${share(plan.target_pct / 100, 0)}.` : "",
  ];
  return { title: `Tổng tài sản ${vnd(a.capital)}${result}`, sub: sub.filter(Boolean).join(" ") };
}

/** The listings the day total leaves out; without a total, those without a price. */
export const dayLeft = (a: Account) => (a.day == null ? unpriced(a) : a.rows.filter((r) => r.day == null));

/** With no gain known on any listing the server's totals of 0 are sums of nothing. */
export const knownGains = (a: Account): Account =>
  a.rows.length && a.rows.every((r) => r.unrealized == null) ? { ...a, unrealized: null, if_sold: null } : a;

/** ``a`` is the account at the assumed prices. */
export function assumedTitle(a: Account, m: Moves): { title: string; sub: string } {
  const gain = knownGains(a).unrealized;
  const result = gain == null ? "" : gain < 0 ? `: lỗ chưa chốt ${vnd(-gain)}` : `: lãi chưa chốt ${vnd(gain)}`;
  const move = `${m.all < 0 ? "giảm" : "tăng"} ${Math.abs(m.all).toLocaleString("vi-VN")}%`;
  const title = !uniform(m) ? `Theo giá giả định${result}`
    : m.all ? `Nếu cả danh mục ${move}${result}`
    : "Kéo để giả định giá";
  const under = a.rows.filter((r) => r.price != null && r.stop != null && r.price < r.stop).map((r) => r.symbol);
  const noStop = a.rows.filter((r) => r.stop == null).map((r) => r.symbol);
  if (noStop.length && noStop.length === a.rows.length) return { title, sub: "Chưa mã nào có mức cắt lỗ." };
  const checked = under.length
    ? `${under.length} mã ở dưới mức cắt lỗ: ${few(under)}.`
    : "Không mã nào ở dưới mức cắt lỗ.";
  return { title, sub: noStop.length ? `${checked} ${few(noStop)} chưa có mức cắt lỗ.` : checked };
}

/** "chưa gồm FPT" for the listings a total leaves out, after the figure's own note. */
export const noted = (note: string, left: AccountRow[]) =>
  [note, left.length ? `chưa gồm ${few(left.map((r) => r.symbol))}` : ""].filter(Boolean).join(", ");

const figure = (name: string, value: string, note = "", colour = ""): Figure => ({ name, value, note, tone: colour });

export function figures(account: Account, day: string): Figure[] {
  const a = knownGains(account);
  const missing = unpriced(a);
  const noGain = a.rows.filter((r) => r.unrealized == null);
  // a share of an incomplete capital would be wrong
  const ofCapital = (v: number | null | undefined) =>
    !missing.length && v != null && a.capital ? `${share(v / a.capital)} vốn` : "";
  return [
    figure(dayLabel({ day, account: a }), signed(a.day), noted("", dayLeft(a)), tone(a.day)),
    figure("Lãi/lỗ chưa chốt", signed(a.unrealized), noted(pct(a.unrealized_pct), noGain), tone(a.unrealized)),
    figure("Nếu bán hết", signed(a.if_sold), noted("đã trừ phí và thuế", noGain), tone(a.if_sold)),
    figure("Tổng tài sản", vnd(a.capital), noted("", missing)),
    figure("Cổ phiếu", vnd(a.stocks), noted(ofCapital(a.stocks), missing)),
    figure("Tiền mặt", vnd(a.cash), ofCapital(a.cash)),
  ];
}

export function assumedFigures(account: Account, moved: Account): Figure[] {
  const [real, assumed] = [account, moved].map(knownGains);
  const noGain = assumed.rows.filter((r) => r.unrealized == null);
  return [
    figure("Tổng tài sản", vnd(assumed.capital), `thật ${vnd(real.capital)}`),
    figure("Thay đổi", signed(assumed.change), "so với số thật", tone(assumed.change)),
    figure("Lãi/lỗ chưa chốt", signed(assumed.unrealized), noted(`thật ${signed(real.unrealized)}`, noGain), tone(assumed.unrealized)),
    figure("Nếu bán hết", signed(assumed.if_sold), noted(`thật ${signed(real.if_sold)}`, noGain), tone(assumed.if_sold)),
    figure("Cổ phiếu", vnd(assumed.stocks), `thật ${vnd(real.stocks)}`),
    figure("Tiền mặt", vnd(assumed.cash), "không đổi"),
  ];
}

/** The scale of one listing: −13% to +11% around its price, the same for every listing. */
export function scaleX(v: number, price: number): { x: number; off: "" | "‹" | "›" } {
  // rounded, so a level exactly at an end is not counted as beyond it
  const x = Math.round((((v - price) / price) * 100 + 13) / 24 * 1e8) / 1e6;
  return { x: Math.min(100, Math.max(0, x)), off: x < 0 ? "‹" : x > 100 ? "›" : "" };
}
