import { act, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, beforeEach, describe, test, expect, vi } from "vitest";
import Reports, { ReportsView } from "./Reports";
import type { Status, RunStatus, Report, TreeNode } from "./api";
import { StatusProvider } from "./status";

const STATUS: Status = {
  scan: { running: true },
  tcbs: { signed_in: true, expired: false, expires_at: "2026-11-13T10:00", seconds_left: 86400 },
  docgraph: { configured: false, url: null },
  collect: null,
};
const IDLE_RUN: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };

test("reports show report content when selected", () => {
  render(<ReportsView reports={[]} reportContent="# Hello" />);
  expect(screen.getByText("Hello")).toBeInTheDocument();
});

test("reports show report list with filter chips", () => {
  const reports: Report[] = [{ filename: "f.md", name: "f.md", type: "morning", date: "12/11", ticker: null, basket: "VN30", is_dir: false }];
  render(<ReportsView reports={reports} />);
  expect(screen.getByText("VN30")).toBeInTheDocument();
  expect(screen.getByText("Tất cả")).toBeInTheDocument();
});

test("reports show tree when directory report selected", () => {
  const tree: TreeNode[] = [
    { type: "file", name: "_index.md", path: "_index.md" },
    { type: "dir", name: "1_holdings", path: "1_holdings", children: [
      { type: "file", name: "TCB.md", path: "1_holdings/TCB.md" },
      { type: "file", name: "HDB.md", path: "1_holdings/HDB.md" },
    ]},
  ];
  render(<ReportsView reports={[]} reportTree={tree} reportContent="# Index" />);
  expect(screen.getByText("TCB.md")).toBeInTheDocument();
  expect(screen.getByText("HDB.md")).toBeInTheDocument();
});

test("reports show flat content for old md report", () => {
  render(<ReportsView reports={[]} reportTree={undefined} reportContent="# Old" />);
  expect(screen.queryByText("TCB.md")).not.toBeInTheDocument();
  expect(document.querySelector(".markdown-body")).toBeInTheDocument();
});

test("clicking tree file calls onSelectFile", () => {
  const onSelectFile = vi.fn();
  const tree: TreeNode[] = [
    { type: "dir", name: "1_holdings", path: "1_holdings", children: [
      { type: "file", name: "TCB.md", path: "1_holdings/TCB.md" },
    ]},
  ];
  render(<ReportsView reports={[]} reportTree={tree} onSelectFile={onSelectFile} />);
  fireEvent.click(screen.getByText("TCB.md"));
  expect(onSelectFile).toHaveBeenCalledWith("1_holdings/TCB.md");
});

describe("opening a report from #/reports?report=<name>", () => {
  const report = (name: string, over: Partial<Report> = {}): Report =>
    ({ filename: name, name, type: "morning", date: "06/11", ticker: name, basket: null, is_dir: false, ...over });
  const SPACED = "VN30 basket/2026-11-06 10-00.md";
  const LIST = [report("a.md"), report(SPACED, { type: "research" }), report("dir_run", { is_dir: true })];
  const IDLE_TEXT = "Chọn một báo cáo để đọc.";

  let reportList: Report[];
  let status: Status;
  let runStatus: RunStatus;
  let holdList: boolean;
  let releaseList: () => void;
  let urls: string[];
  const scroll = vi.fn();

  const body = (url: string): unknown => {
    if (url === "/api/status") return status;
    if (url === "/api/run") return runStatus;
    if (url === "/api/reports") return reportList;
    if (url.startsWith("/api/run")) return { lines: [], total: 0 };
    if (url.endsWith("/tree")) return [{ type: "file", name: "_index.md", path: "_index.md" }];
    if (url.endsWith("/_index.md")) return { content: "File index" };
    if (url.startsWith("/api/reports/")) return { content: `Body of ${decodeURIComponent(url.split("/")[3])}` };
    return { has_api_key: true };
  };

  beforeEach(() => {
    reportList = LIST;
    status = STATUS;
    runStatus = IDLE_RUN;
    holdList = false;
    urls = [];
    scroll.mockClear();
    Element.prototype.scrollIntoView = scroll;
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      urls.push(url);
      const res = { ok: true, status: 200, json: () => Promise.resolve(body(url)) } as Response;
      if (url === "/api/reports" && holdList) return new Promise<Response>((ok) => { releaseList = () => ok(res); });
      return Promise.resolve(res);
    }));
  });
  afterEach(() => {
    delete (Element.prototype as Partial<Element>).scrollIntoView;
    vi.useRealTimers();
    vi.unstubAllGlobals();
    window.location.hash = "";
  });

  const open = async (hash: string) => {
    window.location.hash = hash;
    render(<StatusProvider><Reports /></StatusProvider>);
    await act(async () => {});
  };
  const go = (hash: string) => act(async () => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  const markedRows = () => [...document.querySelectorAll(".report-item-active, .report-item[aria-current]")];
  const row = (name: string) => screen.getByText(name).closest(".report-item") as HTMLElement;
  const expectSelected = (name: string) => {
    expect(markedRows()).toEqual([row(name)]);
    expect(row(name)).toHaveClass("report-item-active");
    expect(row(name)).toHaveAttribute("aria-current", "true");
  };

  test("selects a listed report, loads it, marks and reveals its row without moving focus", async () => {
    await open("#/reports?report=a.md");
    expect(await screen.findByText("Body of a.md")).toBeInTheDocument();
    expectSelected("a.md");
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith({ block: "nearest" });
    expect(scroll.mock.contexts[0]).toBe(row("a.md"));
    expect(document.activeElement).toBe(document.body);
    expect(document.querySelector("[aria-live]")).toBeNull();
    expect(screen.getByRole("button", { name: "Tất cả" })).toHaveClass("chip-active");
  });

  test("waits for the report list before selecting", async () => {
    holdList = true;
    await open("#/reports?report=a.md");
    expect(screen.getByText(IDLE_TEXT)).toBeInTheDocument();
    expect(urls.filter((u) => u.startsWith("/api/reports/"))).toEqual([]);
    await act(async () => { releaseList(); });
    expect(await screen.findByText("Body of a.md")).toBeInTheDocument();
    expectSelected("a.md");
  });

  test("decodes a name with spaces and '/'", async () => {
    await open(`#/reports?report=${encodeURIComponent(SPACED)}`);
    expect(window.location.hash).toContain("%20");
    expect(window.location.hash).toContain("%2F");
    expect(await screen.findByText(`Body of ${SPACED}`)).toBeInTheDocument();
    expectSelected(SPACED);
  });

  test("a directory report opens its tree and full view", async () => {
    await open("#/reports?report=dir_run");
    expect(await screen.findByText("Body of dir_run")).toBeInTheDocument();
    expect(screen.getByText("_index.md")).toBeInTheDocument();
    expect(urls).toContain("/api/reports/dir_run/full");
    expectSelected("dir_run");
  });

  test.each(["#/reports?report=missing.md", "#/reports?report=", "#/reports?report=%E0", "#/reports"])(
    "%s selects nothing and shows no error", async (hash) => {
      await open(hash);
      expect(screen.getByText("a.md")).toBeInTheDocument();
      expect(markedRows()).toEqual([]);
      expect(screen.getByText(IDLE_TEXT)).toBeInTheDocument();
      expect(document.querySelector(".banner")).toBeNull();
      expect(urls.filter((u) => u.startsWith("/api/reports/"))).toEqual([]);
      expect(scroll).not.toHaveBeenCalled();
    });

  test("works where scrollIntoView does not exist", async () => {
    delete (Element.prototype as Partial<Element>).scrollIntoView;
    await open("#/reports?report=a.md");
    expect(await screen.findByText("Body of a.md")).toBeInTheDocument();
  });

  test("a hash change selects the new report; plain #/reports and clicks keep things as they are", async () => {
    await open("#/reports?report=a.md");
    await go("#/reports?report=dir_run");
    expect(await screen.findByText("Body of dir_run")).toBeInTheDocument();
    expectSelected("dir_run");
    await go("#/reports");
    expectSelected("dir_run");
    expect(screen.getByText("Body of dir_run")).toBeInTheDocument();
    await go("#/reports?report=a.md");
    expectSelected("a.md");
    fireEvent.click(row(SPACED));
    expect(await screen.findByText(`Body of ${SPACED}`)).toBeInTheDocument();
    expectSelected(SPACED);
    expect(window.location.hash).toBe("#/reports?report=a.md");
  });

  test("a finished run reloads the list, so the link to its new report selects it", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
    status = { ...STATUS, run: { ...IDLE_RUN, status: "running", command: "morning" } };
    await open("#/reports?report=new.md");
    expect(markedRows()).toEqual([]);
    reportList = [...LIST, report("new.md")];
    status = { ...STATUS, run: { ...IDLE_RUN, status: "done", command: "morning", report: "new.md" } };
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(urls.filter((u) => u === "/api/reports")).toHaveLength(2);
    expectSelected("new.md");
  });

  const fakeTimers = () => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  const finishRun = async (name: string) => {
    reportList = [...LIST, report(name)];
    status = { ...STATUS, run: { ...IDLE_RUN, status: "done", command: "morning", report: name } };
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  };
  const contentReads = () => urls.filter((u) => u.startsWith("/api/reports/"));

  test("a reload of the list leaves the open file of a directory report as it is", async () => {
    fakeTimers();
    await open("#/reports?report=dir_run");
    await act(async () => { fireEvent.click(screen.getByText("_index.md")); });
    expect(screen.getByText("File index")).toBeInTheDocument();
    const before = contentReads().length;
    await finishRun("new.md");
    expect(row("new.md")).toBeInTheDocument();
    expect(screen.getByText("File index")).toBeInTheDocument();
    expect(contentReads()).toHaveLength(before);
  });

  test("opening after a run has finished reads the list once and the report once", async () => {
    status = { ...STATUS, run: { ...IDLE_RUN, status: "done", command: "morning", report: "a.md" } };
    await open("#/reports?report=a.md");
    expect(screen.getByText("Body of a.md")).toBeInTheDocument();
    expect(urls.filter((u) => u === "/api/reports")).toHaveLength(1);
    expect(contentReads()).toEqual(["/api/reports/a.md"]);
  });

  test("picking a row drops the pending link, so a later reload does not jump to it", async () => {
    fakeTimers();
    await open("#/reports?report=new.md");
    await act(async () => { fireEvent.click(row("a.md")); });
    await finishRun("new.md");
    expect(row("new.md")).toBeInTheDocument();
    expectSelected("a.md");
  });

  test("the list says it is loading, and 'none' only once a loaded list is empty", async () => {
    holdList = true;
    reportList = [];
    await open("#/reports");
    expect(screen.getByText("Đang tải…")).toBeInTheDocument();
    expect(screen.queryByText("Không có báo cáo.")).toBeNull();
    await act(async () => { releaseList(); });
    expect(screen.getByText("Không có báo cáo.")).toBeInTheDocument();
    expect(screen.queryByText("Đang tải…")).toBeNull();
  });
});
