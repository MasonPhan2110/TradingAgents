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

test("AC-6: the system group is the third and last, with the settings page alone", () => {
  expect(NAV).toHaveLength(3);
  expect(NAV[1].label).toBe("GIAO DỊCH");
  expect(NAV[2]).toEqual({
    label: "HỆ THỐNG", title: "Hệ thống", items: [{ href: "#/settings", label: "Cài đặt" }],
  });
});

test("AC-39: the sidebar item of the guide names the group and its page", () => {
  const sidebar = section("### Khung trang").split("\n").find((l) => l.startsWith("- **Sidebar**"));
  expect(sidebar).toContain('`HỆ THỐNG` gồm "Cài đặt" (`#/settings`)');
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
