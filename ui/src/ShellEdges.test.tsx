import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, test, expect, vi } from "vitest";
import html from "../index.html?raw";
import PageSearch from "./PageSearch";

beforeEach(() => { window.location.hash = "#/"; });
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("AC-13: K alone or with Alt does not take the focus", () => {
  render(<><input aria-label="other" /><PageSearch /></>);
  const other = screen.getByLabelText("other");
  other.focus();
  for (const mod of [{}, { ctrlKey: true, altKey: true }]) {
    expect(fireEvent.keyDown(other, { key: "k", ...mod })).toBe(true);
    expect(other).toHaveFocus();
  }
});

test("AC-15: with storage blocked the head script still applies dark", () => {
  vi.stubGlobal("localStorage", { getItem: () => { throw new Error("blocked"); } });
  document.documentElement.removeAttribute("data-theme");
  new Function(/<script>([\s\S]*?)<\/script>/.exec(html)![1])();
  expect(document.documentElement).toHaveAttribute("data-theme", "dark");
});
