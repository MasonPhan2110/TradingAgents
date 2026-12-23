import { render, screen, fireEvent, waitFor, act, cleanup, within } from "@testing-library/react";
import { beforeEach, afterEach, describe, test, expect, vi } from "vitest";
import Reports from "./Reports";
import * as api from "./api";
import { StatusProvider } from "./status";
import type { Status, RunStatus, Report } from "./api";

const app = () => <StatusProvider><Reports /></StatusProvider>;

vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return {
    ...real,
    getJSON: vi.fn(), getRun: vi.fn(), getRunLog: vi.fn(), getReports: vi.fn(), getReportContent: vi.fn(),
    getReportTree: vi.fn(), getReportFull: vi.fn(), getReportFile: vi.fn(), getLoginReady: vi.fn(),
  };
});

const STATUS: Status = {
  scan: { running: true },
  tcbs: { signed_in: true, expired: false, expires_at: "2026-11-13T10:00", seconds_left: 86400 },
  docgraph: { configured: false, url: null },
  collect: null,
};
const IDLE_RUN: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };
const m = (f: unknown) => f as ReturnType<typeof vi.fn>;
const REPORTS: Report[] = [
  { filename: "a.md", name: "a.md", type: "morning", date: "12/11", ticker: null, basket: "VN30", is_dir: false },
  { filename: "b.md", name: "b.md", type: "ranking", date: "11/11", ticker: null, basket: "HOSE", is_dir: false },
];
let scroll: ReturnType<typeof vi.fn>;

function setup(hash: string, status: Status = STATUS, reports: Report[] | Error = REPORTS) {
  window.location.hash = hash;
  m(api.getJSON).mockResolvedValue(status);
  m(api.getRun).mockResolvedValue(IDLE_RUN);
  m(api.getRunLog).mockResolvedValue({ lines: [], total: 0 });
  m(api.getLoginReady).mockResolvedValue({ has_api_key: true });
  if (reports instanceof Error) m(api.getReports).mockRejectedValue(reports);
  else m(api.getReports).mockResolvedValue(reports);
  m(api.getReportContent).mockResolvedValue({ content: "# Nội dung" });
  return render(app());
}
const chip = (name: string) => within(document.querySelector(".reports-filters") as HTMLElement).getByRole("button", { name });

describe("report deep links", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll as unknown as typeof Element.prototype.scrollIntoView;
  });
  afterEach(() => { cleanup(); vi.useRealTimers(); window.location.hash = ""; });

  test("AC-8 report opens and loads its content, row revealed (t38), no focus", async () => {
    setup("#/reports?report=b.md");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("b.md"));
    expect(await screen.findByText("Nội dung")).toBeInTheDocument();
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(1));
    expect(document.activeElement).toBe(document.body);
  });

  test("AC-8 directory report loads tree and full", async () => {
    m(api.getReportTree).mockResolvedValue([]);
    m(api.getReportFull).mockResolvedValue({ content: "full" });
    setup("#/reports?report=d", STATUS, [{ ...REPORTS[0], name: "d", is_dir: true }]);
    await waitFor(() => expect(api.getReportTree).toHaveBeenCalledWith("d"));
    expect(api.getReportFull).toHaveBeenCalledWith("d");
  });

  test.each(["#/reports?report=nope", "#/reports?report=", "#/reports"])("AC-9 %s selects nothing", async (h) => {
    setup(h);
    await screen.findByText("VN30");
    expect(api.getReportContent).not.toHaveBeenCalled();
    expect(screen.getByText("Chọn một báo cáo để đọc.")).toBeInTheDocument();
    expect(document.querySelector(".banner")).toBeNull();
  });

  test("AC-9 reports list error selects nothing", async () => {
    setup("#/reports?report=a.md", STATUS, new Error("x"));
    await screen.findByText("Không đọc được danh sách báo cáo.");
    expect(screen.queryByText("Không có báo cáo.")).toBeNull();
    expect(api.getReportContent).not.toHaveBeenCalled();
  });

  test("AC-10/19 refreshes do not reselect, re-filter or re-highlight", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setup("#/reports?report=b.md&filter=ranking");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(1));
    fireEvent.click(chip("Morning"));
    fireEvent.click(await screen.findByText("VN30")); // the user picks a.md; then another
    fireEvent.click(chip("Ranking"));
    fireEvent.click(await screen.findByText("HOSE")); // b.md selected by the user
    m(api.getReportContent).mockClear();
    const calls = m(api.getJSON).mock.calls.length;
    await act(async () => { await vi.advanceTimersByTimeAsync(31_000); });
    expect(m(api.getJSON).mock.calls.length).toBeGreaterThan(calls);
    expect(api.getReportContent).not.toHaveBeenCalled();
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(chip("Ranking").className).toContain("chip-active");
  });

  test("AC-11 filter preselects chip and list", async () => {
    setup("#/reports?filter=ranking");
    await screen.findByText("HOSE");
    expect(chip("Ranking").className).toContain("chip-active");
    expect(screen.queryByText("VN30")).toBeNull();
    expect(scroll).not.toHaveBeenCalled();
  });

  test.each(["foo", "", "Morning"])("AC-12 invalid filter %j keeps all", async (v) => {
    setup(`#/reports?filter=${v}`);
    await screen.findByText("VN30");
    expect(chip("Tất cả").className).toContain("chip-active");
    expect(screen.getByText("HOSE")).toBeInTheDocument();
  });

  test("AC-13 chips still clickable", async () => {
    setup("#/reports?filter=ranking");
    await screen.findByText("HOSE");
    fireEvent.click(chip("Morning"));
    expect(chip("Morning").className).toContain("chip-active");
    expect(chip("Ranking").className).not.toContain("chip-active");
    expect(screen.getByText("VN30")).toBeInTheDocument();
  });

  test("AC-35 unknown params leave the screen as before", async () => {
    setup("#/reports?foo=bar");
    await screen.findByText("VN30");
    expect(scroll).not.toHaveBeenCalled();
    expect(api.getReportContent).not.toHaveBeenCalled();
    expect(chip("Tất cả").className).toContain("chip-active");
  });

  test("AC-36 hashchange to another report selects it", async () => {
    setup("#/reports?report=a.md");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("a.md"));
    act(() => { window.location.hash = "#/reports?report=b.md"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("b.md"));
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(2));
  });

  test("a report link with a filter applies both; a bad filter does not break the report", async () => {
    setup("#/reports?report=a.md&filter=ranking");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("a.md"));
    expect(chip("Ranking").className).toContain("chip-active");
    cleanup();
    setup("#/reports?report=a.md&filter=zzz");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("a.md"));
    expect(chip("Tất cả").className).toContain("chip-active");
  });
});
