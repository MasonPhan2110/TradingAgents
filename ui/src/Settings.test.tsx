import { readFileSync } from "node:fs";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Setting, SettingGroup, SettingSource } from "./api";
import Settings from "./Settings";

const item = (name: string, source: SettingSource, over: Partial<Setting> = {}): Setting => ({
  name, source, description: `Mô tả ${name}`, secret: true,
  is_set: source !== "none", value: source === "none" ? "" : "••••abcd", ...over,
});

const GROUPS: SettingGroup[] = [
  { group: "Nhà cung cấp LLM", settings: [
    item("OPENAI_API_KEY", "store"), item("ANTHROPIC_API_KEY", "env"),
    item("GOOGLE_API_KEY", "dotenv", { value: "••••" }), item("XAI_API_KEY", "none"),
  ] },
  { group: "Nhóm rỗng", settings: [] },
  { group: "Khác", settings: [item("LOG_LEVEL", "store", { secret: false, value: "debug" })] },
];

const ok = (groups: SettingGroup[]) => new Response(JSON.stringify({ groups }), { status: 200 });
const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  fetchMock.mockReset().mockImplementation(async () => ok(GROUPS));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

const BANNER = "Giá trị lưu ở đây được mã hóa trên máy này. Khóa bí mật không bao giờ được gửi đầy đủ về trình duyệt, chỉ hiện dạng che.";

const frame = () => {
  const title = screen.getByRole("heading", { level: 1, name: "Cài đặt" });
  expect(title).toHaveAttribute("tabindex", "-1");
  expect(title.nextElementSibling).toHaveClass("banner");
  expect(title.nextElementSibling?.textContent).toBe(BANNER);
};

const row = (name: string) => screen.getByText(name, { selector: "code" }).closest("li") as HTMLElement;

const show = async () => {
  render(<Settings />);
  await screen.findByRole("heading", { level: 2, name: "Khác" });
};

test("shows a loading status, under the title and banner, while GET is pending (AC-9, AC-13)", () => {
  fetchMock.mockImplementation(() => new Promise(() => {}));
  render(<Settings />);
  frame();
  expect(screen.getByRole("status")).toHaveTextContent("Đang tải…");
  expect(fetchMock).toHaveBeenCalledWith("/api/settings");
});

test("one labelled panel per non-empty group, in the order of the response (AC-9)", async () => {
  await show();
  frame();
  const regions = screen.getAllByRole("region");
  expect(regions.map((r) => within(r).getByRole("heading", { level: 2 }).textContent)).toEqual(["Nhà cung cấp LLM", "Khác"]);
  expect(regions[0]).toHaveAccessibleName("Nhà cung cấp LLM");
  for (const r of regions) expect(r).toHaveClass("panel");
  expect(within(regions[0]).getAllByRole("listitem").map((li) => li.querySelector("code")?.textContent))
    .toEqual(["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "XAI_API_KEY"]);
  expect(screen.queryByText("Nhóm rỗng")).not.toBeInTheDocument();
  expect(screen.queryByText("Đang tải…")).not.toBeInTheDocument();
});

test("each row has its description, name and source badge (AC-10)", async () => {
  await show();
  for (const [name, source, text] of [
    ["OPENAI_API_KEY", "store", "Đã lưu mã hóa"], ["ANTHROPIC_API_KEY", "env", "Biến môi trường"],
    ["GOOGLE_API_KEY", "dotenv", ".env"], ["XAI_API_KEY", "none", "Chưa đặt"],
  ]) {
    const li = row(name);
    expect(within(li).getByText(`Mô tả ${name}`)).toBeInTheDocument();
    const badges = li.querySelectorAll(".source-badge");
    expect(badges).toHaveLength(1);
    expect(badges[0].textContent).toBe(text);
    expect(badges[0]).toHaveClass(`source-${source}`);
  }
});

test("shows masked and plain values as received, none when not set (AC-11)", async () => {
  await show();
  const value = (name: string) => row(name).querySelector(".settings-value")?.textContent;
  expect(value("OPENAI_API_KEY")).toBe("••••abcd");
  expect(value("GOOGLE_API_KEY")).toBe("••••");
  expect(value("LOG_LEVEL")).toBe("debug");
  expect(row("OPENAI_API_KEY")).toHaveTextContent("Giá trị (đã che): ••••abcd");
  expect(row("LOG_LEVEL")).toHaveTextContent("Giá trị: debug");
  expect(row("XAI_API_KEY").querySelector(".settings-value")).toBeNull();
  expect(row("XAI_API_KEY")).not.toHaveTextContent("Giá trị");
});

test("env and .env rows are read only and say how to make them editable (AC-14, AC-15, AC-16)", async () => {
  await show();
  for (const [name, hint] of [
    ["GOOGLE_API_KEY", "Chỉ đọc. Muốn sửa ở đây, hãy xóa dòng của cài đặt này khỏi file .env rồi khởi động lại tradingagents ui."],
    ["ANTHROPIC_API_KEY", "Chỉ đọc. Muốn sửa ở đây, hãy xóa biến môi trường này rồi khởi động lại tradingagents ui."],
  ]) {
    const li = row(name);
    expect(li).toHaveTextContent(hint);
    expect(within(li).getByText("tradingagents ui", { selector: "code" })).toBeInTheDocument();
    expect(li.querySelector("input, button, form")).toBeNull();
  }
  for (const name of ["OPENAI_API_KEY", "XAI_API_KEY", "LOG_LEVEL"]) expect(row(name)).not.toHaveTextContent("Chỉ đọc");
  expect(document.body.textContent).not.toContain("settings migrate");
});

test("every row has an empty status region from the start", async () => {
  await show();
  for (const li of screen.getAllByRole("listitem")) {
    expect(within(li).getByRole("status")).toBeEmptyDOMElement();
  }
});

test.each([
  ["no groups", [] as SettingGroup[]],
  ["only empty groups", [{ group: "Khác", settings: [] }]],
])("says when there is no setting: %s", async (_, groups) => {
  fetchMock.mockImplementation(async () => ok(groups));
  render(<Settings />);
  expect(await screen.findByText("Không có cài đặt nào.")).toBeInTheDocument();
  expect(screen.queryByRole("region")).not.toBeInTheDocument();
  frame();
});

test.each([
  ["an error status", async () => new Response("", { status: 500 }), "/api/settings: 500"],
  ["a network error", async (): Promise<Response> => { throw new TypeError("Failed to fetch"); }, "Failed to fetch"],
])("%s on the first GET shows an alert, and the retry button loads again (AC-12)", async (_, fail, message) => {
  fetchMock.mockImplementationOnce(fail);
  render(<Settings />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe(`Không đọc được cài đặt: ${message}`);
  expect(alert).toHaveClass("banner", "bad");
  const button = screen.getByRole("button", { name: "Thử lại" });
  expect(alert).not.toContainElement(button);
  expect(button).toHaveAttribute("type", "button");
  frame();

  let answer!: (r: Response) => void;
  fetchMock.mockImplementationOnce(() => new Promise<Response>((resolve) => { answer = resolve; }));
  button.focus();
  await userEvent.keyboard("{Enter}");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Đang tải…");
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  answer(ok(GROUPS));
  expect(await screen.findByRole("heading", { level: 2, name: "Khác" })).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

const SECRET = "sk-live-SUBMITTED-123";
const written = (over: object) => new Response(JSON.stringify({
  name: "OPENAI_API_KEY", source: "store", is_set: true, value: "••••-123", restart_required: false, ...over,
}), { status: 200 });

/** The next request waits until the test answers it. */
const hold = () => {
  let answer!: (r: Response) => void;
  fetchMock.mockImplementationOnce(() => new Promise<Response>((resolve) => { answer = resolve; }));
  return (r: Response) => act(async () => answer(r));
};

const field = (name: string) => row(name).querySelector("input") as HTMLInputElement;
const save = (name: string) => screen.getByRole("button", { name: `Lưu ${name}` });
const del = (name: string) => screen.getByRole("button", { name: `Xóa ${name}` });
const writes = () => fetchMock.mock.calls.filter(([, init]) => init?.method);

const expectNowhere = (value: string) => {
  expect(document.documentElement.outerHTML).not.toContain(value);
  for (const input of document.querySelectorAll("input")) expect(input.value).not.toContain(value);
};

test("store and none rows have a named form; secrets start empty, plain values start filled (AC-17, AC-18)", async () => {
  await show();
  for (const [name, placeholder] of [["OPENAI_API_KEY", "Nhập giá trị mới để thay"], ["XAI_API_KEY", "Nhập giá trị"]]) {
    const input = screen.getByLabelText(`Giá trị mới cho ${name}`);
    expect(input).toHaveAttribute("type", "password");
    expect(input).toHaveAttribute("autocomplete", "off");
    expect(input).not.toHaveAttribute("name");
    expect(input).toHaveAttribute("placeholder", placeholder);
    expect(input).toHaveValue("");
    expect(input).toHaveAccessibleDescription(`Mô tả ${name}`);
    expect(save(name)).toHaveAttribute("type", "submit");
    // nothing reveals a secret: only a stored one has a second button, to delete it
    expect(within(row(name)).getAllByRole("button"))
      .toEqual(name === "OPENAI_API_KEY" ? [save(name), del(name)] : [save(name)]);
  }
  const plain = screen.getByLabelText("Giá trị của LOG_LEVEL");
  expect(plain).toHaveAttribute("type", "text");
  expect(plain).toHaveAttribute("autocomplete", "off");
  expect(plain).toHaveValue("debug");
});

test("Lưu is disabled for a blank or unchanged input, and Enter then sends nothing (AC-19)", async () => {
  await show();
  for (const [name, typed] of [["OPENAI_API_KEY", "{Enter}"], ["XAI_API_KEY", "   {Enter}"], ["LOG_LEVEL", "{Enter}"]]) {
    expect(save(name)).toBeDisabled();
    await userEvent.type(field(name), typed);
    expect(save(name)).toBeDisabled();
  }
  await userEvent.clear(field("LOG_LEVEL"));
  expect(save("LOG_LEVEL")).toBeDisabled();
  await userEvent.type(field("LOG_LEVEL"), "debug{Enter}");
  expect(save("LOG_LEVEL")).toBeDisabled();
  expect(writes()).toHaveLength(0);
  await userEvent.type(field("LOG_LEVEL"), "2");
  expect(save("LOG_LEVEL")).toBeEnabled();
});

test.each([["the button", ""], ["Enter", "{Enter}"]])("saving a secret with %s sends one PUT and drops the value at once (AC-20 to AC-23)", async (_, enter) => {
  const stored = vi.spyOn(Storage.prototype, "setItem");
  const logs = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m));
  const url = window.location.href;
  await show();
  const answer = hold();
  await userEvent.type(field("OPENAI_API_KEY"), SECRET + enter);
  if (!enter) await userEvent.click(save("OPENAI_API_KEY"));

  expect(writes()).toEqual([["/api/settings/OPENAI_API_KEY", {
    method: "PUT",
    headers: { "X-TradingAgents-Settings": "1", "Content-Type": "application/json" },
    body: JSON.stringify({ value: SECRET }),
  }]]);
  expectNowhere(SECRET);
  expect(field("OPENAI_API_KEY")).toHaveValue("");
  expect(field("OPENAI_API_KEY")).toBeDisabled();
  expect(save("OPENAI_API_KEY")).toBeDisabled();
  expect(within(row("OPENAI_API_KEY")).getByRole("status")).toHaveTextContent("Đang lưu…");
  expect(field("XAI_API_KEY")).toBeEnabled();
  expect(field("LOG_LEVEL")).toBeEnabled();
  await userEvent.type(field("XAI_API_KEY"), "x");
  expect(save("XAI_API_KEY")).toBeEnabled();

  await answer(written({}));
  expect(within(row("OPENAI_API_KEY")).getByRole("status").textContent).toBe("Đã lưu giá trị mới.");
  expect(row("OPENAI_API_KEY").querySelector(".settings-value")?.textContent).toBe("••••-123");
  expect(field("OPENAI_API_KEY")).toBeEnabled();
  expect(field("OPENAI_API_KEY")).toHaveValue("");
  expect(writes()).toHaveLength(1);
  expect(fetchMock).toHaveBeenCalledTimes(2); // the list is not reloaded
  expectNowhere(SECRET);
  expect(stored).not.toHaveBeenCalled();
  for (const log of logs) expect(log).not.toHaveBeenCalled();
  expect(window.location.href).toBe(url);
  vi.restoreAllMocks();
});

test("a first save gives the row the new badge and value and keeps its description (AC-23)", async () => {
  await show();
  fetchMock.mockImplementationOnce(async () => written({ name: "XAI_API_KEY" }));
  await userEvent.type(field("XAI_API_KEY"), `${SECRET}{Enter}`);
  const li = row("XAI_API_KEY");
  expect(li.querySelector(".source-badge")?.textContent).toBe("Đã lưu mã hóa");
  expect(li).toHaveTextContent("Giá trị (đã che): ••••-123");
  expect(li).toHaveTextContent("Mô tả XAI_API_KEY");
  expect(field("XAI_API_KEY")).toHaveAttribute("type", "password");
  expect(field("XAI_API_KEY")).toHaveAttribute("placeholder", "Nhập giá trị mới để thay");
});

test("a non-secret's input takes the returned value after a save (AC-23)", async () => {
  await show();
  fetchMock.mockImplementationOnce(async () => written({ name: "LOG_LEVEL", value: "info" }));
  await userEvent.clear(field("LOG_LEVEL"));
  await userEvent.type(field("LOG_LEVEL"), " info {Enter}");
  expect(writes()[0][1]?.body).toBe(JSON.stringify({ value: " info " }));
  expect(field("LOG_LEVEL")).toHaveValue("info");
  expect(row("LOG_LEVEL")).toHaveTextContent("Giá trị: info");
  expect(save("LOG_LEVEL")).toBeDisabled();
});

test("a refused save shows the server's text in the row and leaves a secret empty (AC-21, AC-22)", async () => {
  await show();
  const answer = hold();
  await userEvent.type(field("OPENAI_API_KEY"), `${SECRET}{Enter}`);
  await answer(new Response(JSON.stringify({ detail: "<b>giá trị</b> không hợp lệ" }), { status: 400 }));
  const alert = within(row("OPENAI_API_KEY")).getByRole("alert");
  expect(alert.textContent).toBe("<b>giá trị</b> không hợp lệ");
  expect(alert).toHaveClass("banner", "bad");
  expect(field("OPENAI_API_KEY")).toHaveValue("");
  expect(field("OPENAI_API_KEY")).toBeEnabled();
  expect(field("OPENAI_API_KEY")).toHaveAccessibleDescription("Mô tả OPENAI_API_KEY <b>giá trị</b> không hợp lệ");
  expect(row("OPENAI_API_KEY")).toHaveTextContent("••••abcd");
  expect(within(row("OPENAI_API_KEY")).getByRole("status")).toBeEmptyDOMElement();
  expectNowhere(SECRET);
});

test("a failed non-secret save keeps the typed text, and the next save clears the error (AC-30)", async () => {
  await show();
  fetchMock.mockImplementationOnce(async () => new Response(JSON.stringify({ detail: "Sai" }), { status: 409 }));
  await userEvent.clear(field("LOG_LEVEL"));
  await userEvent.type(field("LOG_LEVEL"), "loud{Enter}");
  expect(within(row("LOG_LEVEL")).getByRole("alert").textContent).toBe("Sai");
  expect(field("LOG_LEVEL")).toHaveValue("loud");
  expect(row("LOG_LEVEL")).toHaveTextContent("Giá trị: debug");
  expect(save("LOG_LEVEL")).toBeEnabled();

  const answer = hold();
  await userEvent.click(save("LOG_LEVEL"));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  await answer(written({ name: "LOG_LEVEL", value: "loud" }));
  expect(within(row("LOG_LEVEL")).getByRole("status").textContent).toBe("Đã lưu giá trị mới.");
});

test("inputs and buttons show an accent focus ring (AC-35)", () => {
  expect(css).toMatch(/\.settings-screen button:focus-visible, \.settings-screen input:focus-visible \{ outline: 2px solid var\(--accent\)/);
});

// jsdom does no layout: read what the stylesheet says (vitest runs from ui/)
const sheet: string = readFileSync("src/styles.css", "utf8");
const block = sheet.slice(sheet.indexOf("/* Settings (t330) */")).split(/\n\/\* (?!Settings \(t330\))/)[0];
const css = block.replace(/\/\*[\s\S]*?\*\//g, "");

test("the settings rules take every colour from a theme variable (AC-33)", () => {
  expect(sheet).toContain("/* Settings (t330) */");
  expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgb|hsl)a?\(/i);
  const colours = [...css.matchAll(/(?<![\w-])(color|background|background-color|border-color|border-top|border|outline):\s*([^;}]+)/g)];
  expect(colours.length).toBeGreaterThan(5);
  for (const [decl, , value] of colours) {
    expect(`${decl}|${value.trim()}`).toMatch(/var\(--[\w-]+\)|\|(none|0|1px solid)$/);
  }
});

test("long text wraps and a row becomes one column below 600px (AC-34)", () => {
  expect(css).toMatch(/\.settings-row \{[^}]*grid-template-columns: minmax\(0, 1fr\) minmax\(0, 1fr\)[^}]*overflow-wrap: anywhere/);
  expect(css).toMatch(/@media \(max-width: 599\.98px\) \{\s*\.settings-row \{ grid-template-columns: minmax\(0, 1fr\); \}/);
  expect(css).not.toMatch(/text-overflow|overflow: hidden|display: none/);
});

test("an unset non-secret starts empty, and only spaces keep Lưu disabled (AC-18, AC-19)", async () => {
  fetchMock.mockImplementation(async () => ok([{ group: "Khác", settings: [item("BASE_URL", "none", { secret: false })] }]));
  await show();
  const input = screen.getByLabelText("Giá trị của BASE_URL");
  expect(input).toHaveAttribute("type", "text");
  expect(input).toHaveValue("");
  expect(input).toHaveAttribute("placeholder", "Nhập giá trị");
  expect(save("BASE_URL")).toBeDisabled();
  await userEvent.type(input, "   {Enter}");
  expect(save("BASE_URL")).toBeDisabled();
  expect(writes()).toHaveLength(0);
});

test("a pending non-secret save disables its row only and keeps the typed text (AC-20)", async () => {
  await show();
  const answer = hold();
  await userEvent.clear(field("LOG_LEVEL"));
  await userEvent.type(field("LOG_LEVEL"), "info{Enter}");
  expect(field("LOG_LEVEL")).toBeDisabled();
  expect(field("LOG_LEVEL")).toHaveValue("info");
  expect(save("LOG_LEVEL")).toBeDisabled();
  expect(field("OPENAI_API_KEY")).toBeEnabled();
  await userEvent.keyboard("{Enter}");
  expect(writes().map(([url, init]) => [url, init?.body])).toEqual([["/api/settings/LOG_LEVEL", JSON.stringify({ value: "info" })]]);
  await answer(written({ name: "LOG_LEVEL", value: "info" }));
  expect(field("LOG_LEVEL")).toBeEnabled();
});

test("a secret stays empty when the request itself fails (AC-21, AC-22)", async () => {
  await show();
  fetchMock.mockImplementationOnce(async () => { throw new TypeError(`Failed to fetch ${SECRET}`); });
  await userEvent.type(field("OPENAI_API_KEY"), `${SECRET}{Enter}`);
  expect(within(row("OPENAI_API_KEY")).getByRole("alert").textContent)
    .toBe("Không gửi được yêu cầu. Kiểm tra tradingagents ui còn chạy không.");
  expect(field("OPENAI_API_KEY")).toHaveValue("");
  expect(field("OPENAI_API_KEY")).toBeEnabled();
  expectNowhere(SECRET);
});

test("Tab goes from a row's input to its Lưu, then to the next editable row (UX-25)", async () => {
  await show();
  await userEvent.type(field("OPENAI_API_KEY"), "x");
  await userEvent.tab();
  expect(save("OPENAI_API_KEY")).toHaveFocus();
  await userEvent.tab();
  expect(del("OPENAI_API_KEY")).toHaveFocus();
  await userEvent.tab();
  expect(field("XAI_API_KEY")).toHaveFocus();
});

const DELETED = "Đã xóa giá trị đã lưu.";
const SAVED = "Đã lưu giá trị mới.";
const RESTART = "Khởi động lại tradingagents ui để thay đổi có hiệu lực.";
const cleared = (over: object = {}) => written({ source: "none", is_set: false, value: "", ...over });
const refused = (status: number, body: object) => new Response(JSON.stringify(body), { status });
const status = (name: string) => within(row(name)).getByRole("status");
const alertIn = (name: string) => within(row(name)).queryByRole("alert");
const confirmWith = (answer: boolean) => vi.spyOn(window, "confirm").mockReturnValue(answer);
/** What a browser does when the focused control gets disabled or removed; jsdom leaves a disabled one focused. */
const dropFocus = () => {
  const el = document.activeElement as HTMLInputElement;
  el.disabled = false;
  el.blur();
  el.disabled = true;
  expect(document.body).toHaveFocus();
};

afterEach(() => vi.restoreAllMocks());

test("Xóa is only on stored rows and stays enabled with a blank input (AC-24, AC-32)", async () => {
  await show();
  expect(screen.getAllByRole("button", { name: /^Xóa / }).map((b) => b.getAttribute("aria-label")))
    .toEqual(["Xóa OPENAI_API_KEY", "Xóa LOG_LEVEL"]);
  for (const name of ["OPENAI_API_KEY", "LOG_LEVEL"]) {
    expect(del(name)).toHaveAttribute("type", "button");
    expect(del(name)).toHaveTextContent(/^Xóa$/);
    expect(del(name)).toBeEnabled();
  }
  await userEvent.clear(field("LOG_LEVEL"));
  expect(del("LOG_LEVEL")).toBeEnabled();
});

test("declining the confirm sends nothing and keeps an earlier message (AC-25)", async () => {
  const confirm = confirmWith(false);
  await show();
  fetchMock.mockImplementationOnce(async () => written({ restart_required: true }));
  await userEvent.type(field("OPENAI_API_KEY"), "x{Enter}");
  const before = row("OPENAI_API_KEY").innerHTML;
  await userEvent.click(del("OPENAI_API_KEY"));
  expect(confirm).toHaveBeenCalledWith("Xóa giá trị đã lưu của OPENAI_API_KEY? Không thể hoàn tác.");
  expect(writes()).toHaveLength(1);
  expect(row("OPENAI_API_KEY").innerHTML).toBe(before);
});

test("accepting sends one DELETE with the header and the row becomes unset (AC-3, AC-26)", async () => {
  confirmWith(true);
  await show();
  const answer = hold();
  await userEvent.type(field("OPENAI_API_KEY"), "typed");
  await userEvent.click(del("OPENAI_API_KEY"));
  expect(writes()).toEqual([["/api/settings/OPENAI_API_KEY", {
    method: "DELETE", headers: { "X-TradingAgents-Settings": "1" }, body: undefined,
  }]]);
  expect(status("OPENAI_API_KEY").textContent).toBe("Đang xóa…");
  expect(field("OPENAI_API_KEY")).toBeDisabled();
  expect(save("OPENAI_API_KEY")).toBeDisabled();
  expect(del("OPENAI_API_KEY")).toBeDisabled();
  expect(field("LOG_LEVEL")).toBeEnabled();
  expect(del("LOG_LEVEL")).toBeEnabled();

  await answer(cleared());
  expect(status("OPENAI_API_KEY").textContent).toBe(DELETED);
  expect(row("OPENAI_API_KEY").querySelector(".source-badge")?.textContent).toBe("Chưa đặt");
  expect(row("OPENAI_API_KEY").querySelector(".settings-value")).toBeNull();
  expect(row("OPENAI_API_KEY")).toHaveTextContent("Mô tả OPENAI_API_KEY");
  expect(field("OPENAI_API_KEY")).toHaveValue("");
  expect(field("OPENAI_API_KEY")).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Xóa OPENAI_API_KEY" })).not.toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("a deleted non-secret empties its input (AC-26)", async () => {
  confirmWith(true);
  await show();
  fetchMock.mockImplementationOnce(async () => cleared({ name: "LOG_LEVEL" }));
  await userEvent.click(del("LOG_LEVEL"));
  expect(field("LOG_LEVEL")).toHaveValue("");
});

test.each([["env", "Biến môi trường"], ["dotenv", ".env"]])("a delete that leaves a %s value makes the row read only and focuses it (AC-26)", async (source, badge) => {
  confirmWith(true);
  await show();
  const answer = hold();
  await userEvent.click(del("OPENAI_API_KEY"));
  dropFocus();
  await answer(written({ source, value: "••••wxyz" }));
  const li = row("OPENAI_API_KEY");
  expect(li.querySelector("input, button, form")).toBeNull();
  expect(li.querySelector(".source-badge")?.textContent).toBe(badge);
  expect(li).toHaveTextContent("••••wxyz");
  expect(li).toHaveTextContent("Chỉ đọc");
  expect(status("OPENAI_API_KEY").textContent).toBe(DELETED);
  expect(li).toHaveAttribute("tabindex", "-1");
  expect(li).toHaveFocus();
});

test.each([[true], [false]])("restart_required %s after a save and after a delete (AC-27)", async (restart_required) => {
  confirmWith(true);
  await show();
  const check = (name: string, done: string) => {
    expect(status(name).textContent).toBe(restart_required ? done + RESTART : done);
    expect(status(name).querySelector(".banner")?.textContent ?? null).toBe(restart_required ? RESTART : null);
  };
  fetchMock.mockImplementationOnce(async () => written({ restart_required }));
  await userEvent.type(field("OPENAI_API_KEY"), "x{Enter}");
  check("OPENAI_API_KEY", SAVED);
  fetchMock.mockImplementationOnce(async () => cleared({ name: "LOG_LEVEL", restart_required }));
  await userEvent.click(del("LOG_LEVEL"));
  check("LOG_LEVEL", DELETED);
});

const FAILURES: [string, number, object, string][] = [
  ["400", 400, { detail: "<i>Giá trị</i> không hợp lệ" }, "<i>Giá trị</i> không hợp lệ"],
  ["403", 403, { detail: "Chỉ sửa được từ 127.0.0.1" }, "Chỉ sửa được từ 127.0.0.1"],
  ["403 without detail", 403, { error: "cloudflare access required" }, "Chỉ sửa được khi mở giao diện trên máy, 127.0.0.1"],
  ["404", 404, { detail: "Không có cài đặt này" }, "Không có cài đặt này"],
  ["409", 409, { detail: "Đang đặt ngoài kho" }, "Đang đặt ngoài kho"],
  ["503", 503, { detail: "Kho không dùng được" }, "Kho không dùng được"],
];

test.each(FAILURES)("a %s on save and on delete shows in that row, which keeps its value (AC-28)", async (_, code, body, message) => {
  confirmWith(true);
  await show();
  const check = () => {
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(alertIn("OPENAI_API_KEY")?.textContent).toBe(message);
    expect(alertIn("OPENAI_API_KEY")).toHaveClass("banner", "bad");
    expect(row("OPENAI_API_KEY").querySelector(".source-badge")?.textContent).toBe("Đã lưu mã hóa");
    expect(row("OPENAI_API_KEY")).toHaveTextContent("••••abcd");
    expect(status("OPENAI_API_KEY")).toBeEmptyDOMElement();
    expect(field("OPENAI_API_KEY")).toBeEnabled();
    expect(del("OPENAI_API_KEY")).toBeEnabled();
    expect(field("LOG_LEVEL")).toBeEnabled();
    expectNowhere(SECRET);
  };
  fetchMock.mockImplementationOnce(async () => refused(code, body));
  await userEvent.type(field("OPENAI_API_KEY"), `${SECRET}{Enter}`);
  check();
  fetchMock.mockImplementationOnce(async () => refused(code, body));
  await userEvent.click(del("OPENAI_API_KEY"));
  check();
});

test("a delete whose request fails shows a fixed text in the row (AC-29)", async () => {
  confirmWith(true);
  await show();
  fetchMock.mockImplementationOnce(async () => { throw new TypeError("Failed to fetch"); });
  await userEvent.click(del("OPENAI_API_KEY"));
  expect(alertIn("OPENAI_API_KEY")?.textContent).toBe("Không gửi được yêu cầu. Kiểm tra tradingagents ui còn chạy không.");
  expect(del("OPENAI_API_KEY")).toBeEnabled();
});

test("a new save or delete clears only its own row's messages (AC-31)", async () => {
  confirmWith(true);
  await show();
  fetchMock.mockImplementationOnce(async () => written({ name: "LOG_LEVEL", value: "info", restart_required: true }));
  await userEvent.clear(field("LOG_LEVEL"));
  await userEvent.type(field("LOG_LEVEL"), "info{Enter}");
  fetchMock.mockImplementationOnce(async () => refused(400, { detail: "Sai" }));
  await userEvent.type(field("OPENAI_API_KEY"), "x{Enter}");
  await userEvent.type(field("OPENAI_API_KEY"), "typing keeps it");
  expect(alertIn("OPENAI_API_KEY")?.textContent).toBe("Sai");

  let answer = hold();
  await userEvent.click(del("OPENAI_API_KEY"));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(status("LOG_LEVEL").textContent).toBe(SAVED + RESTART);
  await answer(refused(409, { detail: "Lỗi xóa" }));

  answer = hold();
  await userEvent.click(del("LOG_LEVEL"));
  expect(status("LOG_LEVEL").textContent).toBe("Đang xóa…");
  expect(alertIn("OPENAI_API_KEY")?.textContent).toBe("Lỗi xóa");
  await answer(cleared({ name: "LOG_LEVEL" }));
  expect(status("LOG_LEVEL").textContent).toBe(DELETED);
});

test.each([
  ["a save", "save", () => written({}), () => field("OPENAI_API_KEY")],
  ["a refused save", "save", () => refused(400, { detail: "Sai" }), () => field("OPENAI_API_KEY")],
  ["a delete", "delete", () => cleared(), () => field("OPENAI_API_KEY")],
  ["a refused delete", "delete", () => refused(400, { detail: "Sai" }), () => del("OPENAI_API_KEY")],
])("after %s the focus is given back (UX-24)", async (_, action, response, target) => {
  confirmWith(true);
  await show();
  const answer = hold();
  if (action === "save") await userEvent.type(field("OPENAI_API_KEY"), "x{Enter}");
  else await userEvent.click(del("OPENAI_API_KEY"));
  dropFocus();
  await answer(response());
  expect(target()).toHaveFocus();
});

test("the focus is left alone when the user has moved on (UX-24)", async () => {
  confirmWith(true);
  await show();
  const answer = hold();
  await userEvent.click(del("OPENAI_API_KEY"));
  field("XAI_API_KEY").focus();
  await answer(cleared());
  expect(field("XAI_API_KEY")).toHaveFocus();
});

test("a quick answer that leaves the focused Lưu disabled moves the focus to the input (UX-24)", async () => {
  await show();
  const answer = hold();
  await userEvent.type(field("OPENAI_API_KEY"), "x");
  await userEvent.click(save("OPENAI_API_KEY"));
  // put the focus on the now disabled button, as it is when the browser has not dropped it yet
  const button = save("OPENAI_API_KEY") as HTMLButtonElement;
  button.disabled = false;
  button.focus();
  button.disabled = true;
  expect(button).toHaveFocus();
  await answer(written({}));
  expect(field("OPENAI_API_KEY")).toHaveFocus();
});
