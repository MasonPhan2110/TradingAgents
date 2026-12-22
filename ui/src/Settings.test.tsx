import { readFileSync } from "node:fs";
import { render, screen, within } from "@testing-library/react";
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
