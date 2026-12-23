import { readFileSync } from "node:fs";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import OfficeFloor from "./OfficeFloor";
import type { AgentState } from "./api";
import { agentViews, roomViews } from "./runModel";
import { agentsProgress } from "./runFixtures";

const draw = (states: AgentState[], over: Parameters<typeof agentsProgress>[1] = {}, onSelect = vi.fn()) => {
  const progress = agentsProgress(states, over);
  const rooms = roomViews(progress);
  return render(<OfficeFloor rooms={rooms} agents={rooms.flatMap((r) => agentViews(progress, r.id))} symbol="HPG"
    selected={0} onSelect={onSelect} />);
};
const DONE4: AgentState[] = ["done", "done", "done", "done"];
const folder = () => document.querySelector<HTMLElement>(".hoso")!;

test("five room buttons name their state, and choosing one says which", () => {
  const onSelect = vi.fn();
  draw(["running", "running", "done", "running"], {}, onSelect);
  expect(screen.getAllByRole("button")).toHaveLength(5);
  expect(screen.getByRole("button", { name: /^Phân tích.*Đang chạy, xong 1\/4$/ })).toHaveAttribute("aria-pressed", "true");
  const debate = screen.getByRole("button", { name: /^Tranh luận.*Chờ$/ });
  expect(debate).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(debate);
  expect(onSelect).toHaveBeenCalledWith(1);
});

test("twelve desks carry their agent's state, out of the reading order", () => {
  draw([...DONE4, "stopped", "error", ...Array<AgentState>(6).fill("not_run")], { room: 1, failed: { room: 1, agent: "bear" } });
  const desks = Array.from(document.querySelectorAll(".san .g"), (g) => g.getAttribute("class")!.slice(2));
  expect(desks).toEqual(["done", "done", "done", "done", "stopped", "error", ...Array(6).fill("not_run")]);
  expect(document.querySelector("svg.floor")).toHaveAttribute("aria-hidden", "true");
  const floors = Array.from(document.querySelectorAll(".p"), (g) => g.getAttribute("class")!.slice(2));
  expect(floors).toEqual(["done", "error", "not_run", "not_run", "not_run"]);
  expect(folder().style.left).toBe("41.46%");
});

test("a debater between turns is drawn as done, at the desk and by name", () => {
  draw([...DONE4, "between", "running"], { room: 1, rounds: 2, turns: { 4: 1 } });
  expect(document.querySelectorAll(".san .g")[4]).toHaveClass("done");
  expect(document.querySelectorAll(".ten-ghe")[4]).toHaveClass("done");
});

test.each<[string, AgentState[], number, string, number]>([
  ["in the first room the folder waits in the middle", ["running"], 0, "15.15%", 0],
  ["it goes to the first agent at work", [...DONE4, "done", "running"], 1, "41.46%", 1],
  ["between turns it waits at the room's first seat", [...DONE4, "between", "between"], 1, "35.33%", 1],
  ["at the end it is with the last desk", Array<AgentState>(12).fill("done"), 4, "91.35%", 4],
])("%s", (_, states, room, left, walked) => {
  draw(states, { room });
  expect(folder().style.left).toBe(left);
  expect(folder()).toHaveTextContent("HPG");
  expect(document.querySelectorAll(".walked")).toHaveLength(walked);
});

test("the drawing gives way to the room list at 1120px and moves only for who allows it", () => {
  const css: string = readFileSync("src/styles.css", "utf8");
  expect(css).toMatch(/\.run \.doc \{ display: none; \}/);
  expect(css).toMatch(/@container \(max-width: 1120px\) \{[^@]*\.san \{ display: none; \}[^@]*\.run \.doc \{ display: block; \}/);
  expect(css).toMatch(/@media \(prefers-reduced-motion: no-preference\) \{[^@]*\.hoso \{ transition/);
});
