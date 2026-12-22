import { readFileSync } from "node:fs";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";
import { tile } from "./fixtures";
import Ruler, { rulerX } from "./Ruler";

afterEach(cleanup);

const full = tile({ price: 66000, stop: 67000, zone: [68500, 67500], cost: 70100 });
const mark = (name: string) => document.querySelector<HTMLElement>(`.ruler-${name}`)!;

test("one scale for every row: 1.5% under the stop to 13% over it", () => {
  expect(rulerX(100, 100)).toBeCloseTo(10.34, 1);
  expect(rulerX(98.5, 100)).toBeCloseTo(0);
  expect(rulerX(113, 100)).toBeCloseTo(100);
});

test("a screen reader hears every level", () => {
  render(<Ruler tile={full} />);
  expect(screen.getByRole("img")).toHaveAccessibleName("Giá 66.000, cắt lỗ 67.000, vùng mua 67.500–68.500, giá vốn 70.100");
});

test("a missing level is left out, never NaN", () => {
  render(<Ruler tile={tile({ price: null, stop: 67000 })} />);
  expect(screen.getByRole("img")).toHaveAccessibleName("Cắt lỗ 67.000");
  expect(mark("price")).toBeNull();
  expect(mark("cost")).toBeNull();
  expect(mark("zone")).toBeNull();
  expect(document.body.innerHTML).not.toContain("NaN");
});

test.each([null, 0])("without a stop (%s) there is no ruler", (stop) => {
  render(<Ruler tile={tile({ stop })} />);
  expect(screen.getByText("Chưa có mức cắt lỗ")).toBeInTheDocument();
  expect(screen.queryByRole("img")).toBeNull();
});

test("the zone's label starts no further left than the stop's ends", () => {
  render(<Ruler tile={full} />);
  const text = document.querySelector<HTMLElement>(".ruler-zone-text")!;
  // the stop's "67.000" (6 characters) plus half of "67.500–68.500" (13), then a gap
  expect(text.style.getPropertyValue("--clear")).toBe("calc(12.5ch + 8px)");
  expect(parseFloat(text.style.getPropertyValue("--mid"))).toBeGreaterThanOrEqual(36);
  const css: string = readFileSync(`${__dirname}/styles.css`, "utf8");
  expect(css).toMatch(/\.ruler-zone-text \{[^}]*left: max\(var\(--mid\), var\(--clear\)\)/);
});

describe("points off the scale stand at the edge with an arrow", () => {
  test("far above and far below", () => {
    render(<Ruler tile={tile({ price: 90000, stop: 67000, cost: 50000 })} />);
    expect(mark("price").style.left).toBe("100%");
    expect(mark("price")).toHaveTextContent("›");
    // drawn as the arrow itself: inside the filled dot it would be the dot's own colour
    expect(mark("price")).toHaveClass("off");
    // an arrow is drawn inwards from its edge, or the track would cut it off
    expect(mark("price")).toHaveClass("right");
    expect(mark("cost")).toHaveClass("left");
    expect(mark("cost").style.left).toBe("0%");
    expect(mark("cost")).toHaveTextContent("‹");
  });
  test("a point on the edge is not off the scale", () => {
    render(<Ruler tile={tile({ price: 11300, stop: 10000 })} />);
    expect(mark("price").textContent).toBe("");
  });
  test("a zone wholly above the scale stays visible", () => {
    render(<Ruler tile={tile({ price: 10000, stop: 10000, zone: [12000, 13000] })} />);
    expect(mark("zone")).toHaveTextContent("›");
    expect(parseFloat(mark("zone").style.width)).toBeGreaterThan(0);
  });
});
