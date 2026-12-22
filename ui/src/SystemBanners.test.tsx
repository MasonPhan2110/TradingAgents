import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { Status } from "./api";
import { status } from "./fixtures";
import type { StatusState } from "./status";
import SystemBanners from "./SystemBanners";

let state: StatusState;
vi.mock("./status", () => ({ useStatus: () => state }));
afterEach(cleanup);

const read = (over: Partial<Status> = {}, lost = false): StatusState =>
  ({ status: { ...status, ...over }, lost, lastOk: "10:44", refresh: vi.fn() });

test("nothing to say: only the live region, mounted before its first words", () => {
  state = read();
  render(<SystemBanners />);
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
});

test("a long banner is clamped to three lines", () => {
  const body = readFileSync("src/styles.css", "utf8").match(/\n\.banner-bar > span \{([^}]*)\}/)![1];
  expect(body).toMatch(/display:\s*-webkit-box/);
  expect(body).toMatch(/-webkit-box-orient:\s*vertical/);
  expect(body).toMatch(/-webkit-line-clamp:\s*3/);
  expect(body).toMatch(/overflow:\s*hidden/);
});

test("the report list fills the box on the control screen", () => {
  const body = readFileSync("src/styles.css", "utf8").match(/\n\.control-reports \.reports-list \{([^}]*)\}/)?.[1];
  expect(body).toMatch(/width:\s*auto/);
  expect(body).toMatch(/min-width:\s*0/);
});

test("lost offers a retry, announced politely and without taking the focus", () => {
  state = read({ kill: true }, true);
  render(<SystemBanners />);
  expect(screen.getByRole("status").querySelectorAll(".banner-bar")).toHaveLength(2);
  expect(document.body).toHaveFocus();
  expect(screen.queryByRole("link")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
  expect(state.refresh).toHaveBeenCalledTimes(1);
});

test("a scan problem links to the tasks screen", () => {
  state = read({ scan: { ...status.scan, red: true, in_session: true, failures: 3 } });
  render(<SystemBanners />);
  expect(screen.getByRole("status")).toHaveTextContent("Quét giá lỗi 3 lần liên tiếp");
  expect(screen.getByRole("link", { name: "Xem tác vụ" })).toHaveAttribute("href", "#/control?section=run");
});
