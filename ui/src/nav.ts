import { hashParams } from "./hashParams";

const REPORTS = "#/control?section=reports";

/** The menu's screens in order; the search offers the same. `short` is the phone menu's label. */
export const NAV: { href: string; label: string; short: string }[] = [
  { href: "#/", label: "Hôm nay", short: "Hôm nay" },
  { href: "#/account", label: "Tài khoản", short: "Tài khoản" },
  { href: REPORTS, label: "Báo cáo", short: "Báo cáo" },
  { href: "#/replay", label: "Backtest", short: "Backtest" },
  { href: "#/control", label: "Tác vụ và hệ thống", short: "Tác vụ" },
  { href: "#/settings", label: "Cài đặt", short: "Cài đặt" },
];

/** The menu item a hash belongs to; a chart, an empty or an unknown address is Hôm nay. */
export function activeHref(hash: string): string {
  const base = hash.split("?")[0];
  if (base === "#/control") {
    const params = hashParams(hash);
    return params.get("section") === "reports" || params.has("report") || params.has("filter") ? REPORTS : base;
  }
  return NAV.some((i) => i.href === base) ? base : "#/";
}

const MOVED: Record<string, string> = { "#/status": "#/control", "#/alerts": "#/", "#/reports": "#/control?section=reports" };
const RESEARCH = "#/control?filter=research";
/** Where each room of the removed office screen is shown now. */
const ROOMS = new Map([
  ["market", "#/?section=market"], ["strategy", "#/?section=plan"], ["trading", "#/?section=holdings"],
  ["risk", "#/?section=alerts"], ["account", "#/account"], ["analysts", RESEARCH], ["news", RESEARCH], ["debate", RESEARCH],
]);

/** The new address of an old one; null for an address still in use. */
export function redirectOf(hash: string): string | null {
  const base = hash.split("?")[0];
  if (base === "#/office") return ROOMS.get(hashParams(hash).get("room") ?? "") ?? "#/";
  return MOVED[base] ?? null;
}
