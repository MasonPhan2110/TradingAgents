import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import AlertBar from "./AlertBar";
import { NewsProvider, textOf, useNews } from "./news";
import type { Alert, Overview } from "./api";
import { overview, tile } from "./fixtures";

vi.mock("./status", () => ({ useStatus: () => ({ status: null }) }));

const alert = (more: Partial<Alert> = {}): Alert => ({
  at: "10:42", level: "watch", symbol: "HPG", kind: "stop", message: "m", ...more,
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test.each([
  [alert(), "HPG vừa xuống dưới cắt lỗ lúc 10:42"],
  [alert({ level: "action" }), "HPG dưới cắt lỗ, cần quyết định trong hôm nay, lúc 10:42"],
  [alert({ kind: "near_stop" }), "HPG vừa tới gần cắt lỗ lúc 10:42"],
  [alert({ kind: "take_profit" }), "HPG vừa tới mức chốt lời lúc 10:42"],
  [alert({ kind: "floor" }), "HPG vừa xuống sát sàn lúc 10:42"],
  [alert({ kind: "ceiling" }), "HPG vừa lên sát trần lúc 10:42"],
  [alert({ kind: "move" }), "HPG vừa biến động mạnh lúc 10:42"],
  [alert({ kind: "in_zone" }), "HPG vừa vào vùng mua lúc 10:42"],
  [alert({ kind: "buy_under_stop" }), "HPG vừa xuống dưới cắt lỗ của kế hoạch lúc 10:42"],
  [alert({ kind: "sell_pressure" }), "HPG bị bán mạnh gần cắt lỗ lúc 10:42"],
  [alert({ kind: "bid_dry" }), "HPG bên mua cạn gần sàn lúc 10:42"],
  [alert({ kind: "no_quote" }), "HPG không đọc được giá lúc 10:42"],
  [alert({ symbol: "VNINDEX", kind: "cross_cut" }), "VNINDEX vượt ngưỡng giảm tỷ trọng lúc 10:42"],
  [alert({ symbol: "VNINDEX", kind: "fall" }), "VNINDEX vừa giảm mạnh lúc 10:42"],
])("design 2.2: the words of %o", (a, words) => {
  expect(textOf(a)).toBe(words);
});

test("UX-4: at 760 px and below only the first alert is shown, then the count of the others", () => {
  const matchMedia = vi.fn((query: string) => ({ matches: query === "(max-width: 760px)" }));
  vi.stubGlobal("matchMedia", matchMedia);
  const data = (alerts: Alert[]): Overview => ({ ...overview, now: "2026-11-06T10:42:30+07:00", alerts,
    tiles: ["HPG", "SSI", "ACB"].map((symbol) => tile({ symbol, held: true, todo: "sell" })) });
  let take: (o: Overview) => void = () => {};
  function Feed() {
    take = useNews().take;
    return null;
  }
  render(<NewsProvider><Feed /><AlertBar /></NewsProvider>);
  act(() => take(data([])));
  act(() => take(data([alert(), alert({ symbol: "SSI" }), alert({ symbol: "ACB" })])));
  expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["#/?symbol=HPG", "#/?section=alerts"]);
  expect(screen.getByRole("link", { name: "và 2 cảnh báo khác" })).toBeInTheDocument();
});
