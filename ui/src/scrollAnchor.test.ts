import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

const css: string = readFileSync(`${__dirname}/styles.css`, "utf8");

// An element stuck to the screen does not move when the page above it grows. A browser that picks it as its scroll
// anchor then corrects nothing, and what is being read jumps when the alert bar appears or goes.
test("nothing stuck to the screen can be the scroll anchor", () => {
  const rules = [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .map(([, selector, body]) => ({ selector: selector.trim(), body }));
  const excluded = rules.filter((r) => /overflow-anchor:\s*none/.test(r.body)).flatMap((r) => r.selector.split(/,\s*/));
  const stuck = rules.filter((r) => /position:\s*sticky/.test(r.body) && /(^|;|\s)top:/.test(r.body)).map((r) => r.selector);
  expect(stuck.length).toBeGreaterThan(3);
  // the rail is excluded as a whole, with what sticks inside it
  expect(stuck.map((s) => (s === ".rail-inner" ? ".rail" : s)).filter((s) => !excluded.includes(s))).toEqual([]);
  // and the page itself keeps the browser's anchoring
  expect(excluded.filter((s) => /^(html|body|:root|\.shell|\.main-col|\.content|\*)$/.test(s))).toEqual([]);
});
