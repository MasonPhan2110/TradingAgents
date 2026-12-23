import { hashParams } from "./hashParams";

const REPORTS = "#/reports";

/** The menu's screens in order; the search offers the same. `short` is the phone menu's label; `phone: false` leaves it out there. */
export const NAV: { href: string; label: string; short: string; phone?: false }[] = [
  { href: "#/", label: "Hôm nay", short: "Hôm nay" },
  { href: "#/account", label: "Tài khoản", short: "Tài khoản" },
  { href: REPORTS, label: "Báo cáo", short: "Báo cáo" },
  { href: "#/results", label: "Kết quả", short: "Kết quả" },
  { href: "#/replay", label: "Backtest", short: "Backtest" },
  { href: "#/control", label: "Tác vụ và hệ thống", short: "Tác vụ" },
  { href: "#/settings", label: "Cài đặt", short: "Cài đặt", phone: false },
];

/** The menu item a hash belongs to; a chart, an empty or an unknown address is Hôm nay. */
export function activeHref(hash: string): string {
  const path = hash.split("?")[0];
  const base = path === "#/run" ? "#/control" : path;
  return NAV.some((i) => i.href === base) ? base : "#/";
}

const MOVED: Record<string, string> = { "#/status": "#/control", "#/alerts": "#/" };
const RESEARCH = `${REPORTS}?filter=research`;
/** Where each room of the removed office screen is shown now. */
const ROOMS = new Map([
  ["market", "#/?section=market"], ["strategy", "#/?section=plan"], ["trading", "#/?section=holdings"],
  ["risk", "#/?section=alerts"], ["account", "#/account"], ["analysts", RESEARCH], ["news", RESEARCH], ["debate", RESEARCH],
]);

/** Reports left the control screen; the params are passed on still encoded, so a name survives as written. */
function movedReports(hash: string): string | null {
  const params = hashParams(hash);
  if (params.get("section") !== "reports" && !params.has("report") && !params.has("filter")) return null;
  const rest = hash.slice(hash.indexOf("?") + 1).split("&").filter((p) => !p.startsWith("section=")).join("&");
  return rest ? `${REPORTS}?${rest}` : REPORTS;
}

/** The new address of an old one; null for an address still in use. */
export function redirectOf(hash: string): string | null {
  const base = hash.split("?")[0];
  if (base === "#/office") return ROOMS.get(hashParams(hash).get("room") ?? "") ?? "#/";
  if (base === "#/control") return movedReports(hash);
  return MOVED[base] ?? null;
}
