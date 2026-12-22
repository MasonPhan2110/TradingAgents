import { hashParams } from "./hashParams";

const REPORTS = "#/control?section=reports";

/** The menu's screens in order; the search offers the same. `short` is the phone menu's label, null when it is left out there. */
export const NAV: { href: string; label: string; short: string | null }[] = [
  { href: "#/", label: "Hôm nay", short: "Hôm nay" },
  { href: "#/account", label: "Tài khoản", short: "Tài khoản" },
  { href: REPORTS, label: "Báo cáo", short: "Báo cáo" },
  { href: "#/replay", label: "Backtest", short: "Backtest" },
  { href: "#/control", label: "Tác vụ và hệ thống", short: "Tác vụ" },
  { href: "#/office", label: "Văn phòng AI", short: null },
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
