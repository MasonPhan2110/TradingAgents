import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

const css: string = readFileSync(`${__dirname}/styles.css`, "utf8");

/** The hex variables of one explicit theme block. */
const theme = (name: string) => {
  const body = css.match(new RegExp(`\\[data-theme="${name}"\\] \\{([^}]*)\\}`))![1];
  return Object.fromEntries([...body.matchAll(/--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6});/g)].map((m) => [m[1], m[2]]));
};

/** WCAG 2 relative luminance of #rrggbb. */
const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

const ratio = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

const vars: Record<string, Record<string, string>> = { dark: theme("dark"), light: theme("light") };
const INK = ["text", "text-2", "muted", "up", "down", "flat", "warn"];
const PAPER = ["bg", "panel", "panel-2", "warn-bg"];

test.each(["dark", "light"])("%s: every ink reads on every paper (4.5:1)", (theme) => {
  for (const ink of INK) for (const paper of PAPER)
    expect(ratio(vars[theme][ink], vars[theme][paper]), `${ink} on ${paper}`).toBeGreaterThanOrEqual(4.5);
});
