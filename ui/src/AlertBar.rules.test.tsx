import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import AlertBar from "./AlertBar";
import { NewsProvider, useNews } from "./news";
import type { Alert, Overview, Status } from "./api";
import { overview, status, tile } from "./fixtures";
import { TodayView } from "./TodayScreen";

const alert = (more: Partial<Alert> = {}): Alert => ({
  at: "13:14", level: "watch", symbol: "TCB", kind: "stop", message: "m", ...more,
});
const data = (alerts: Alert[], now = "13:14"): Overview => ({
  ...overview, now: `2026-11-06T${now}:30+07:00`, alerts,
  tiles: ["TCB", "HDB", "FPT", "GAS"].map((symbol) => tile({ symbol, held: true, todo: "sell" })),
});
function Feed({ value }: { value: Overview }) {
  const { take } = useNews();
  return <button onClick={() => take(value)}>take</button>;
}
const app = (value: Overview) => <NewsProvider><Feed value={value} /><AlertBar /></NewsProvider>;
/** The first value is the page's first data; each later one is a push. */
const run = (...values: Overview[]) => {
  const view = render(app(values[0]));
  const step = (value: Overview) => {
    view.rerender(app(value));
    fireEvent.click(screen.getByRole("button", { name: "take" }));
  };
  values.forEach(step);
  return { step };
};
const bar = () => screen.queryByRole("region", { name: "Cảnh báo mới" });

afterEach(() => { cleanup(); window.location.hash = ""; });

test("UX-33: the announcement starts with 'Cảnh báo mới: '", () => {
  run(data([]), data([alert()]));
  expect(screen.getByRole("status").textContent).toBe("Cảnh báo mới: TCB vừa xuống dưới cắt lỗ lúc 13:14");
});

test("UX-4: a listing appears once, with its most serious alert", () => {
  const stop = alert({ level: "action" });
  run(data([]), data([stop]), data([{ ...stop, active: false }, alert({ kind: "move", level: "info" })]));
  expect(bar()).toHaveTextContent("TCB dưới cắt lỗ");
});

test("UX-4: 'Hành động' first, then the newest by the alert's own time", () => {
  run(data([]), data([alert({ symbol: "HDB", at: "13:14" })]),
    data([alert({ symbol: "HDB", at: "13:14" }), alert({ symbol: "FPT", at: "13:13" })]));
  expect(bar()!.textContent!.indexOf("HDB")).toBeLessThan(bar()!.textContent!.indexOf("FPT"));
});

test("UX-6: an alert inactive on first load and back the same day raises no bar", () => {
  run(data([alert({ active: false })]), data([alert()]));
  expect(bar()).toBeNull();
});

test("UX-6: an alert hidden on first load and shown later raises no bar", () => {
  const top = alert({ level: "action" });
  const hidden = alert({ kind: "move", level: "info" });
  run(data([top, hidden]), data([{ ...top, active: false }, hidden]));
  expect(bar()).toBeNull();
});

test("UX-7: an alert raised 10 minutes ago, while nothing was received, joins the bar", () => {
  run(data([], "13:00"), data([alert({ at: "13:04" })], "13:14"));
  expect(bar()).toHaveTextContent("lúc 13:04");
});

test("UX-7: a missed inactive listing alert joins without a new mark", () => {
  function Mark() {
    return <output>{String(useNews().isNew("TCB", "stop", "watch"))}</output>;
  }
  const page = (o: Overview) => <NewsProvider><Feed value={o} /><AlertBar /><Mark /></NewsProvider>;
  const view = render(page(data([], "13:00")));
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  view.rerender(page(data([alert({ at: "13:04", active: false })], "13:14")));
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  expect(bar()).toHaveTextContent("lúc 13:04");
  expect(view.container.querySelector("output")).toHaveTextContent("false");
});

test("UX-7: a missed inactive index alert joins after the page was asleep", () => {
  run(data([]), data([alert({ symbol: "VNINDEX", kind: "fall", level: "action", at: "09:20", active: false })], "10:00"));
  expect(bar()).toHaveTextContent("VNINDEX vừa giảm mạnh lúc 09:20");
});

test("UX-7: an alert already known and over does not hide one missed later on the same listing", () => {
  const known = alert({ kind: "move", level: "action", at: "09:30" });
  const missed = alert({ kind: "stop", level: "watch", at: "10:42", active: false });
  run(data([known]), data([{ ...known, active: false }, missed], "10:50"));
  expect(bar()).toHaveTextContent("TCB vừa xuống dưới cắt lỗ lúc 10:42");
});

test("UX-7: a known index alert still active does not hide another missed on the same index", () => {
  const known = alert({ symbol: "VNINDEX", kind: "cross_cut", level: "action", at: "09:20" });
  const missed = alert({ symbol: "VNINDEX", kind: "fall", level: "action", at: "10:42", active: false });
  run(data([known]), data([known, missed], "10:50"));
  expect(bar()).toHaveTextContent("VNINDEX vừa giảm mạnh lúc 10:42");
});

test("UX-7: an alert already known and over does not hide one missed later on the same listing", () => {
  const earlier = alert({ at: "09:30", kind: "move", level: "action", active: false });
  run(data([earlier], "10:00"), data([alert({ at: "10:42", active: false }), earlier], "10:50"));
  expect(bar()).toHaveTextContent("lúc 10:42");
});

test("UX-7: a known index alert still active does not hide another missed on the same index", () => {
  const known = alert({ symbol: "VNINDEX", kind: "cross_cut", level: "action", at: "09:20" });
  const missed = alert({ symbol: "VNINDEX", kind: "fall", level: "action", at: "10:42", active: false });
  run(data([known], "10:00"), data([missed, known], "10:50"));
  expect(bar()).toHaveTextContent("VNINDEX vừa giảm mạnh lúc 10:42");
});

// while connected this alert would not join: the row is held by the more serious one all along
test("UX-6: a missed alert behind a known, still active, more serious one raises no bar", () => {
  const top = alert({ kind: "stop", level: "action", at: "09:30" });
  const hidden = alert({ kind: "move", level: "watch", at: "10:42", active: false });
  run(data([top], "10:00"), data([hidden, top], "10:50"));
  expect(bar()).toBeNull();
});

test("UX-5: pressing a listing again, with the address already there, is heard again", async () => {
  run(data([]), data([alert()]));
  window.location.hash = "#/?symbol=TCB";
  await new Promise((r) => setTimeout(r, 20));
  let heard = 0;
  const on = () => { heard++; };
  window.addEventListener("hashchange", on);
  fireEvent.click(screen.getByRole("link", { name: /TCB/ }));
  await new Promise((r) => setTimeout(r, 20));
  window.removeEventListener("hashchange", on);
  expect(heard).toBe(1);
});

test("design 5: after 'Đóng' the focus goes to #main", () => {
  const view = render(<NewsProvider><Feed value={data([])} /><AlertBar /><main id="main" tabIndex={-1} /></NewsProvider>);
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  view.rerender(<NewsProvider><Feed value={data([alert()])} /><AlertBar /><main id="main" tabIndex={-1} /></NewsProvider>);
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  screen.getByRole("button", { name: /Đóng/ }).focus();
  fireEvent.click(screen.getByRole("button", { name: /Đóng/ }));
  expect(document.activeElement?.id).toBe("main");
});

test("design 5: the button's accessible name is 'Đóng cảnh báo mới'", () => {
  run(data([]), data([alert()]));
  expect(screen.getByRole("button", { name: "Đóng cảnh báo mới" })).toHaveTextContent("Đóng");
});

test("AC-46: a push that raises the bar keeps the open alert list, its filter and the focus", () => {
  const before = data([alert({ symbol: "HDB", at: "10:00" })]);
  const after = data([...before.alerts, alert()]);
  const page = (o: Overview) => (
    <NewsProvider><Feed value={o} /><AlertBar /><TodayView overview={o} status={status as Status} /></NewsProvider>
  );
  const view = render(page(before));
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  fireEvent.click(screen.getByRole("button", { name: /cảnh báo hôm nay/ }));
  const filter = screen.getByRole("button", { name: /^Theo dõi \(/ });
  fireEvent.click(filter);
  filter.focus();
  view.rerender(page(after));
  // a push takes no click: feed the data without moving the focus
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  expect(bar()).not.toBeNull();
  expect(screen.getByRole("button", { name: "Ẩn cảnh báo" })).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("button", { name: /^Theo dõi \(/ })).toBe(filter);
  expect(filter).toHaveAttribute("aria-pressed", "true");
  expect(document.activeElement).toBe(filter);
});

test("UX-3: a new day empties the bar", () => {
  const { step } = run(data([]), data([alert()]));
  step({ ...data([]), day: "2026-11-09", now: "2026-11-09T09:00:00+07:00" });
  expect(bar()).toBeNull();
});

test("design 3.5: a listing no longer held or planned keeps its text without a link", () => {
  const { step } = run(data([]), data([alert()]));
  step({ ...data([alert()]), tiles: [] });
  expect(bar()).toHaveTextContent("TCB vừa xuống dưới cắt lỗ");
  expect(screen.queryByRole("link", { name: /TCB/ })).toBeNull();
});

test("design 2.3: closing the bar does not end the 60-second 'new' mark", () => {
  function Mark() {
    return <output>{String(useNews().isNew("TCB", "stop", "watch"))}</output>;
  }
  const page = (o: Overview) => <NewsProvider><Feed value={o} /><AlertBar /><Mark /></NewsProvider>;
  const view = render(page(data([])));
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  view.rerender(page(data([alert()])));
  fireEvent.click(screen.getByRole("button", { name: "take" }));
  expect(view.container.querySelector("output")).toHaveTextContent("true");
  fireEvent.click(screen.getByRole("button", { name: /Đóng/ }));
  expect(view.container.querySelector("output")).toHaveTextContent("true");
});

test("design 2.2: a new index alert joins the bar while an older one of that index is still active", () => {
  const older = alert({ symbol: "VNINDEX", kind: "cross_cut", level: "action", at: "10:00" });
  const fresh = alert({ symbol: "VNINDEX", kind: "fall", level: "action", at: "13:14" });
  // the server lists the newest first
  run(data([older]), data([fresh, older]));
  expect(bar()).toHaveTextContent("VNINDEX vừa giảm mạnh lúc 13:14");
});

test("design 2.4: a push does not take the focus from outside the bar after a bar link was once focused", () => {
  const page = (o: Overview) => <NewsProvider><Feed value={o} /><AlertBar /><button>dòng HPG</button></NewsProvider>;
  const view = render(page(data([])));
  const push = (o: Overview) => {
    view.rerender(page(o));
    fireEvent.click(screen.getByRole("button", { name: "take" }));
  };
  push(data([]));
  push(data([alert()]));
  screen.getByRole("link", { name: /TCB/ }).focus();
  const row = screen.getByRole("button", { name: "dòng HPG" });
  row.focus();
  // the same listing gets a more serious alert, which replaces its link in the bar
  push(data([alert({ level: "action" }), alert()]));
  expect(document.activeElement).toBe(row);
});

test("UX-7: after a night asleep, the alerts already raised on the new day join the bar", () => {
  const next: Overview = {
    ...data([alert({ at: "09:20" })]), day: "2026-11-09", now: "2026-11-09T10:00:00+07:00",
  };
  run(data([]), next);
  expect(bar()).toHaveTextContent("lúc 09:20");
});

test("UX-16: the bar's code makes no sound and no browser notification", async () => {
  const sources = import.meta.glob("./{news,AlertBar}.tsx", { query: "?raw", import: "default", eager: true });
  expect(Object.keys(sources)).toHaveLength(2);
  expect(Object.values(sources).join("")).not.toMatch(/new Audio|Notification|AudioContext/);
});
