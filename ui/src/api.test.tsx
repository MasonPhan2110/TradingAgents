import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { useOverview, getChart, getSettings, putSetting, deleteSetting } from "./api";
import { chartData } from "./fixtures";

class FakeES {
  static CLOSED = 2;
  static all: FakeES[] = [];
  readyState = 1;
  closed = false;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  listeners: Record<string, (e: MessageEvent) => void> = {};
  constructor(public url: string) { FakeES.all.push(this); }
  addEventListener(name: string, fn: (e: MessageEvent) => void) { this.listeners[name] = fn; }
  close() { this.closed = true; this.readyState = 2; }
  push(o: unknown) { this.listeners.overview({ data: JSON.stringify(o) } as MessageEvent); }
}

const ov = (day: string) => ({ day }) as never;
let resolvers: ((v: unknown) => void)[] = [];

beforeEach(() => {
  FakeES.all = [];
  resolvers = [];
  vi.stubGlobal("EventSource", FakeES);
  vi.stubGlobal("fetch", vi.fn(() => new Promise((res) => {
    resolvers.push((o) => res({ ok: true, status: 200, json: async () => o }));
  })));
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

test("a push replaces data and clears the error", async () => {
  const { result } = renderHook(() => useOverview());
  const es = FakeES.all[0];
  act(() => es.onerror!());
  expect(result.current.error).not.toBeNull();
  act(() => es.push(ov("push")));
  expect(result.current.data).toEqual(ov("push"));
  expect(result.current.error).toBeNull();
});

test("a slow first GET does not overwrite a later push", async () => {
  const { result } = renderHook(() => useOverview());
  act(() => FakeES.all[0].push(ov("push")));
  await act(async () => { resolvers[0](ov("stale")); });
  expect(result.current.data).toEqual(ov("push"));
});

test("a closed stream reconnects after 5 s; unmount closes it", () => {
  vi.useFakeTimers();
  const { unmount } = renderHook(() => useOverview());
  const es = FakeES.all[0];
  es.readyState = FakeES.CLOSED;
  act(() => es.onerror!());
  expect(es.closed).toBe(true);
  expect(FakeES.all).toHaveLength(1);
  act(() => { vi.advanceTimersByTime(5000); });
  expect(FakeES.all).toHaveLength(2);
  unmount();
  expect(FakeES.all[1].closed).toBe(true);
});

test("getChart fetches chart data", async () => {
  let fetchMock = vi.fn(() => Promise.resolve({
    ok: true,
    status: 200,
    json: async () => chartData,
  }));
  vi.stubGlobal("fetch", fetchMock);
  const data = await getChart("TCB");
  expect(data.symbol).toBe("TCB");
  expect(data.candles.length).toBeGreaterThan(0);
  vi.unstubAllGlobals();
});

const answer = (status: number, body: unknown) => ({ ok: status < 300, status, json: async () => body });
const notJSON = (status: number) => ({
  ok: status < 300, status, json: async () => { throw new SyntaxError("Unexpected token '<'"); },
});
const stubFetch = (response: unknown) => {
  const mock = vi.fn((..._args: unknown[]) => Promise.resolve(response));
  vi.stubGlobal("fetch", mock);
  return mock;
};
const written = { name: "OPENAI_API_KEY", source: "store", is_set: true, value: "••••cret", restart_required: true };
const writes = [
  ["PUT", () => putSetting("OPENAI_API_KEY", "sk-topsecret")],
  ["DELETE", () => deleteSetting("OPENAI_API_KEY")],
] as const;

test("getSettings GETs /api/settings and resolves to the body", async () => {
  const body = { groups: [] };
  const mock = stubFetch(answer(200, body));
  await expect(getSettings()).resolves.toBe(body);
  expect(mock.mock.calls).toEqual([["/api/settings"]]);
});

test("putSetting sends the header and the value in the body only", async () => {
  const mock = stubFetch(answer(200, written));
  await expect(putSetting("OPENAI_API_KEY", "sk-topsecret")).resolves.toEqual(written);
  expect(mock.mock.calls).toEqual([["/api/settings/OPENAI_API_KEY", {
    method: "PUT",
    headers: { "X-TradingAgents-Settings": "1", "Content-Type": "application/json" },
    body: JSON.stringify({ value: "sk-topsecret" }),
  }]]);
});

test("putSetting with an empty value is still a PUT", async () => {
  const mock = stubFetch(answer(200, written));
  await putSetting("A", "");
  expect(mock.mock.calls[0][1]).toMatchObject({ method: "PUT", body: '{"value":""}' });
});

test("deleteSetting sends the header and no body", async () => {
  const mock = stubFetch(answer(200, written));
  await expect(deleteSetting("OPENAI_API_KEY")).resolves.toEqual(written);
  expect(mock.mock.calls).toEqual([["/api/settings/OPENAI_API_KEY", {
    method: "DELETE", headers: { "X-TradingAgents-Settings": "1" }, body: undefined,
  }]]);
});

test("the setting name is encoded in the path", async () => {
  const mock = stubFetch(answer(200, written));
  await putSetting("a/b ?", "v");
  await deleteSetting("a/b ?");
  expect(mock.mock.calls.map((c) => c[0])).toEqual(["/api/settings/a%2Fb%20%3F", "/api/settings/a%2Fb%20%3F"]);
});

test.each(writes)("%s rejects with exactly the server's detail", async (_method, write) => {
  for (const status of [400, 403, 404, 409, 503]) {
    stubFetch(answer(status, { detail: `<b>refused ${status}</b>` }));
    await expect(write()).rejects.toStrictEqual(new Error(`<b>refused ${status}</b>`));
  }
});

test.each(writes)("%s without a string detail rejects with the client's text", async (_method, write) => {
  const local = "Chỉ sửa được khi mở giao diện trên máy, 127.0.0.1";
  const cases: [unknown, string][] = [
    [answer(403, { error: "cloudflare access required" }), local],
    [notJSON(403), local],
    [answer(422, { detail: [{ input: "sk-topsecret" }] }), "Máy chủ báo lỗi 422."],
    [notJSON(502), "Máy chủ báo lỗi 502."],
    [answer(500, null), "Máy chủ báo lỗi 500."],
  ];
  for (const [response, message] of cases) {
    stubFetch(response);
    await expect(write()).rejects.toStrictEqual(new Error(message));
  }
});

test.each(writes)("%s hides the browser's own exception text", async (_method, write) => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch sk-topsecret"))));
  await expect(write()).rejects.toStrictEqual(
    new Error("Không gửi được yêu cầu. Kiểm tra tradingagents ui còn chạy không."));
  stubFetch(notJSON(200));
  await expect(write()).rejects.toStrictEqual(
    new Error("Không đọc được trả lời của máy chủ. Tải lại trang để xem giá trị hiện tại."));
});
