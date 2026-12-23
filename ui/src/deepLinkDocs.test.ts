/** The user guide must list every deep link (t39 AC-37, UX-29); a few boundaries of the shared reader. */
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { CONTROL_SECTIONS, DASHBOARD_SECTIONS, hashParams } from "./hashParams";

// vitest runs from ui/
const guide: string = readFileSync("../HUONG_DAN.md", "utf8");
const start = guide.indexOf("## 3m. Giao diện web");
// table cells escape "|"
const web = guide.slice(start, guide.indexOf("\n## ", start + 1)).replace(/\\\|/g, "|");

test.each([
  "#/reports?report=…",
  "#/reports?filter=all|morning|evening|ranking|research",
  "#/control?section=run|login",
  "#/?section=holdings|alerts|market|plan",
  "#/?symbol=…",
  "Tham số sai hoặc không tồn tại sẽ bị bỏ qua, màn mở như bình thường.",
])("the web UI section of HUONG_DAN.md says %j", (text) => {
  expect(start).toBeGreaterThanOrEqual(0);
  expect(web).toContain(text);
});

test.each([
  ["#/office", "#/"], ["#/office?room=market", "#/?section=market"], ["#/office?room=strategy", "#/?section=plan"],
  ["#/office?room=trading", "#/?section=holdings"], ["#/office?room=risk", "#/?section=alerts"],
  ["#/office?room=account", "#/account"], ["#/office?room=analysts|news|debate", "#/reports?filter=research"],
  ["#/control?section=reports", "#/reports"], ["#/control?report=…", "#/reports?report=…"], ["#/control?filter=…", "#/reports?filter=…"],
])("the guide says the old address %s now opens %s", (from, to) => {
  expect(web).toContain(`| \`${from}\` | \`${to}\` |`);
});

test("the documented sections are the ones the code knows", () => {
  expect(CONTROL_SECTIONS).toEqual(["run", "login"]);
  expect(DASHBOARD_SECTIONS).toEqual(["holdings", "alerts", "market", "plan"]);
});

test("only the first ? starts the params", () => {
  expect(hashParams("#/reports?report=a?b").get("report")).toBe("a?b");
});

test("a broken value leaves the other params readable (AC-5)", () => {
  expect(hashParams("#/?symbol=%E0%A4%A&section=alerts").get("section")).toBe("alerts");
});

test("the highlight animations run once", () => {
  const css: string = readFileSync("src/styles.css", "utf8");
  const uses = css.match(/animation:[^;}]*deep-pulse[^;}]*/g) ?? [];
  expect(uses).toHaveLength(1);
  for (const use of uses) expect(use).not.toMatch(/infinite/);
});

test("a deep-link target is outlined, pulses once and stands still under reduced motion", () => {
  const css: string = readFileSync("src/styles.css", "utf8");
  expect(css).toMatch(/\.deep-target \{[^}]*outline: 2px solid var\(--accent\)[^}]*animation: deep-pulse 2s ease-out/);
  expect(css).toMatch(/\.today-row\.deep-target \{ outline-offset: -2px/);
  expect(css).toMatch(/\[data-section\], \[data-symbol\] \{ scroll-margin-top: var\(--sp-4\)/);
  expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\.deep-target \{ animation: none; transition: none;/);
});
