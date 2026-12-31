import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import type { Alert, Overview, Tile } from "./api";
import { overview, tile } from "./fixtures";
import Today, { TodayView } from "./TodayScreen";
import { headline, reason, rowAlert } from "./today";

const a = (kind: string, symbol = "TCB", level: Alert["level"] = "watch"): Alert =>
  ({ at: "13:14", level, symbol, kind, message: `tin ${kind}`, active: true });
const t = (more: Partial<Tile> = {}) => tile({ symbol: "TCB", held: true, todo: null, price: 60000, stop: 55000, ...more });
const o = (more: Partial<Overview> = {}): Overview => ({ ...overview, tiles: [t()], alerts: [], ...more });

describe("money-flow alert presentation", () => {
  test("orders flow kinds and excludes inactive alerts", () => {
    expect(rowAlert(t(), [a("sell_pressure"), a("bid_dry")])?.kind).toBe("bid_dry");
    expect(rowAlert(t(), [a("sell_pressure", "TCB", "watch"), { ...a("bid_dry"), active: false }])?.kind)
      .toBe("sell_pressure");
  });

  test("puts both flow reasons in the requested order and says stop distance once", () => {
    const text = reason(t(), a("sell_pressure"), false, "13:14", [a("sell_pressure"), a("bid_dry")]);
    expect(text).toBe("Bên mua đang cạn khi giá gần sàn. Bên bán đang áp đảo trong 30 phút qua. Cách mức cắt lỗ 5.000 đồng (8,3%).");
    expect(text.match(/Cách mức cắt lỗ/g)).toHaveLength(1);
  });

  test("flow-only alerts are urgent and headline words name them", () => {
    const data = o({ tiles: [t({ symbol: "TCB" }), t({ symbol: "ACB", held: false })], alerts: [a("sell_pressure"), a("bid_dry", "ACB")] });
    expect(headline(data).title).toContain("TCB bị bán mạnh gần cắt lỗ");
    expect(headline(data).title).toContain("ACB bên mua cạn gần sàn");
  });

  test("foreign selling remains only in the alert list", () => {
    const data = o({ alerts: [a("foreign_sell")] });
    expect(headline(data).title).toBe("Chưa có gì cần xem ngay");
  });
});

describe("Today flow missing line", () => {
  test("shows the server sentence after the alerts control in session", () => {
    render(<TodayView overview={o({ alerts: [a("sell_pressure")], flow_missing: "Thiếu số liệu: chưa xét được lực bán 30 phút qua của TCB." })} status={null} />);
    const alerts = document.querySelector<HTMLElement>('[data-section="alerts"]')!;
    expect(within(alerts).getByText("Thiếu số liệu: chưa xét được lực bán 30 phút qua của TCB.")).toHaveClass("muted");
    expect(alerts.querySelector("button")?.nextElementSibling?.textContent).toContain("Thiếu số liệu");
  });

  test("does not show a missing line outside the session or for an old server", () => {
    const { rerender } = render(<TodayView overview={o({ phase: "after", flow_missing: "Thiếu số liệu" })} status={null} />);
    expect(screen.queryByText("Thiếu số liệu")).toBeNull();
    rerender(<TodayView overview={o()} status={null} />);
    expect(screen.queryByText("Thiếu số liệu")).toBeNull();
  });
});
