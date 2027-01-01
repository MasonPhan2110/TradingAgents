import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import AlertBar from "./AlertBar";
import { NewsProvider, useNews } from "./news";
import type { Alert, Overview } from "./api";
import { overview, tile } from "./fixtures";

vi.mock("./status", () => ({ useStatus: () => ({ status: null }) }));

const alert = (more: Partial<Alert> = {}): Alert => ({
  at: "10:42", level: "watch", symbol: "TCB", kind: "stop", message: "m", ...more,
});
const data = (alerts: Alert[]): Overview => ({
  ...overview, now: "2026-11-06T10:42:30+07:00", alerts,
  tiles: ["TCB", "ACB", "VCB", "SSI"].map((symbol) => tile({ symbol, held: symbol !== "ACB", todo: symbol === "ACB" ? "buy" : "sell" })),
});

afterEach(() => { cleanup(); window.location.hash = ""; });

test("orders action alerts before newer watch and info alerts", () => {
  let take!: (value: Overview) => void;
  function Source() {
    take = useNews().take;
    return null;
  }
  render(<NewsProvider><Source /><AlertBar /></NewsProvider>);
  act(() => take(data([])));
  act(() => take(data([
    alert({ symbol: "VCB", level: "watch", at: "10:40" }),
    alert({ symbol: "ACB", level: "info", kind: "in_zone", at: "10:42" }),
    alert({ symbol: "TCB", level: "action", at: "10:30" }),
  ])));
  const links = screen.getAllByRole("link").filter((link) => link.className !== "alert-more");
  expect(links.map((link) => link.textContent)).toEqual(["TCB", "ACB", "VCB"]);
});

test("links only the listing code and limits the announcement to three in the same order", () => {
  let take!: (value: Overview) => void;
  function Source() {
    take = useNews().take;
    return null;
  }
  render(<NewsProvider><Source /><AlertBar /></NewsProvider>);
  act(() => take(data([])));
  act(() => take(data([
    alert({ symbol: "VCB", level: "watch", at: "10:40" }),
    alert({ symbol: "ACB", level: "info", kind: "in_zone", at: "10:42" }),
    alert({ symbol: "TCB", level: "action", at: "10:30" }),
    alert({ symbol: "SSI", level: "watch", at: "10:41" }),
  ])));
  expect(screen.getByRole("link", { name: "TCB" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /TCB dưới/ })).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent(
    "Cảnh báo mới: TCB dưới cắt lỗ, cần quyết định trong hôm nay, lúc 10:30; ACB vừa vào vùng mua lúc 10:42; SSI vừa xuống dưới cắt lỗ lúc 10:41 và 1 cảnh báo khác",
  );
});
