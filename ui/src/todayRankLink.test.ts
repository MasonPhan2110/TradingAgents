import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";

const read = (name: string): string => readFileSync(`${__dirname}/${name}`, "utf8");
const css = read("styles.css");
const sources = (readdirSync(__dirname, { recursive: true }) as string[])
  .filter((f) => /\.(tsx?|css)$/.test(f) && !/\.test\.tsx?$/.test(f));

test("the terminal ranking command and its constant are gone from the interface", () => {
  for (const file of sources) {
    expect(read(file), file).not.toContain("RANK_COMMAND");
    expect(read(file), file).not.toContain("tradingagents rank");
  }
  for (const file of ["TodaySide.tsx", "TodayScreen.tsx"]) expect(read(file), file).not.toContain("CopyCommand");
});

test("the copy box keeps its styles, and the first steps lose theirs", () => {
  expect(css).not.toContain(".steps .command");
  expect(css).toMatch(/^\.command \{/m);
  expect(css).toMatch(/^\.command code \{/m);
  expect(css).toMatch(/^\.command \.btn \{/m);
});

test("a link name that wraps in the side column is centred and kept off the border", () => {
  expect(css).toContain(".today-side .btn { padding-block: var(--sp-1); text-align: center; }");
});
