/** The settings page's nav entry and user guide (t330 AC-6, AC-39). */
// @ts-ignore: no @types/node in this project
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { NAV } from "./nav";

// vitest runs from ui/
const guide: string = readFileSync("../HUONG_DAN.md", "utf8");
/** The text from `head` to the next heading of the same or a higher level. */
const section = (head: string) => {
  const start = guide.indexOf(head);
  expect(start, head).toBeGreaterThanOrEqual(0);
  const rest = guide.slice(start + head.length);
  const end = rest.search(head.startsWith("### ") ? /\n###? / : /\n## /);
  return end < 0 ? rest : rest.slice(0, end);
};

test("AC-6: the settings page is the menu's last item", () => {
  expect(NAV.at(-1)).toEqual({ href: "#/settings", label: "Cài đặt", short: "Cài đặt", phone: false });
});

test("AC-39: the guide's menu table names the settings page", () => {
  expect(section("### Khung trang")).toContain("| Cài đặt | `#/settings` | không có; mở từ màn Tác vụ");
});

test.each([
  ["the route", "`#/settings`"],
  ["the environment source", "| `Biến môi trường` |"],
  ["the .env source", "| `.env` |"],
  ["the stored source", "| `Đã lưu mã hóa` |"],
  ["the unset source", "| `Chưa đặt` |"],
  ["read-only rows", "**Dòng chỉ đọc**"],
  ["local writes only", "Chỉ ghi được khi mở giao diện trên máy, 127.0.0.1"],
  ["the restart note", "cần khởi động lại"],
])("AC-39: section 3m describes %s", (_, text) => {
  expect(section("## 3m. Giao diện web")).toContain(text);
});

test("AC-39: section 3n no longer promises later editing from the web", () => {
  const store = section("## 3n. Kho cài đặt mã hóa");
  expect(store).not.toContain("sau này");
  expect(store).toContain("màn Cài đặt");
});
