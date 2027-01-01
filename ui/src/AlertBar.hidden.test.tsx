import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import AlertBar from "./AlertBar";
import { NewsProvider, useNews } from "./news";
import type { Alert, Overview } from "./api";
import { overview, tile } from "./fixtures";

// UX-6 / design 2.2: what was missed follows the same rule as what arrives while connected

const alert = (more: Partial<Alert> = {}): Alert => ({
  at: "09:30", level: "watch", symbol: "TCB", kind: "stop", message: "m", ...more,
});
const data = (alerts: Alert[], now = "10:00"): Overview => ({
  ...overview, now: `2026-11-06T${now}:30+07:00`, alerts,
  tiles: [tile({ symbol: "TCB", held: true, todo: "sell" })],
});
function Feed({ value }: { value: Overview }) {
  const { take } = useNews();
  return <button onClick={() => take(value)}>take</button>;
}
const app = (value: Overview) => <NewsProvider><Feed value={value} /><AlertBar /></NewsProvider>;
const run = (...values: Overview[]) => {
  const view = render(app(values[0]));
  for (const value of values) {
    view.rerender(app(value));
    fireEvent.click(screen.getByRole("button", { name: "take" }));
  }
};
const bar = () => screen.queryByRole("region", { name: "Cảnh báo mới" });
const missed = (more: Partial<Alert>) => alert({ at: "10:42", active: false, ...more });

afterEach(cleanup);

test("a known active alert of the same level hides a missed one that ranks after it by kind", () => {
  const top = alert({ kind: "stop" });
  run(data([top]), data([top, missed({ kind: "move" })], "10:50"));
  expect(bar()).toBeNull();
});

test("a known active alert hides every missed one that ranks after it", () => {
  const top = alert({ level: "action" });
  run(data([top]), data([top, missed({ kind: "move" }), missed({ kind: "near_stop" })], "10:50"));
  expect(bar()).toBeNull();
});

test("an alert first hidden, known and still active, hides a missed one after the top one is over", () => {
  const top = alert({ level: "action" });
  const next = alert({ kind: "near_stop" });
  run(data([top, next]), data([{ ...top, active: false }, next, missed({ kind: "move" })], "10:50"));
  expect(bar()).toBeNull();
});

test("a missed alert more serious than the known active one joins the bar", () => {
  const low = alert({ kind: "move" });
  run(data([low]), data([low, missed({ level: "action" })], "10:50"));
  expect(bar()).toHaveTextContent("TCB dưới cắt lỗ, cần quyết định trong hôm nay, lúc 10:42");
});

test("a known buy alert that the row does not show hides nothing", () => {
  // the listing is to be sold, so the row never says "in_zone"
  const zone = alert({ kind: "in_zone", level: "action" });
  run(data([zone]), data([zone, missed({ kind: "move" })], "10:50"));
  expect(bar()).toHaveTextContent("TCB vừa biến động mạnh lúc 10:42");
});
