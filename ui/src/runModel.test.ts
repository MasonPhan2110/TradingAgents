import { describe, expect, test } from "vitest";
import type { Agent, AgentState, Progress, RunStatus } from "./api";
import { agentViews, errorName, plainTurn, roomViews, runHeading, stepViews } from "./runModel";
import { agentsProgress, runOf, stepsProgress } from "./runFixtures";

const labels = (p: Progress) => roomViews(p).map((r) => r.label);
const DONE4: AgentState[] = ["done", "done", "done", "done"];

describe("rooms", () => {
  test("the analysts run together and are counted", () => {
    const p = agentsProgress(["running", "running", "done", "running"]);
    expect(labels(p)).toEqual(["Đang chạy, xong 1/4", "Chờ", "Chờ", "Chờ", "Chờ"]);
  });

  test("two debate rounds name the round, then the closing", () => {
    const first = agentsProgress([...DONE4, "between", "running", "waiting"], { room: 1, rounds: 2, turns: { 4: 1 } });
    expect(labels(first)[1]).toBe("Lượt 1/2");
    const second = agentsProgress([...DONE4, "running", "between", "waiting"], { room: 1, rounds: 2, turns: { 4: 1, 5: 1 } });
    expect(labels(second)[1]).toBe("Lượt 2/2");
    const closing = agentsProgress([...DONE4, "done", "done", "running"], { room: 1, rounds: 2, turns: { 4: 2, 5: 2 } });
    expect(labels(closing)[1]).toBe("Đang chốt");
  });

  test("one round says how many are done", () => {
    expect(labels(agentsProgress([...DONE4, "done", "running", "waiting"], { room: 1 }))[1]).toBe("Đang chạy, xong 1/3");
  });

  test("a failed room, the ones before and after it", () => {
    const p = agentsProgress([...DONE4, "stopped", "error", ...Array<AgentState>(6).fill("not_run")],
      { room: 1, failed: { room: 1, agent: "bear" } });
    expect(labels(p)).toEqual(["Xong", "Lỗi", "Chưa chạy", "Chưa chạy", "Chưa chạy"]);
  });

  test("nothing is marked when the run never started", () => {
    const rooms = roomViews(agentsProgress(Array<AgentState>(12).fill("not_run"), { started: false }));
    expect(rooms.map((r) => r.state)).toEqual(Array(5).fill("not_run"));
  });
});

describe("agent text", () => {
  test("the graph's speaker prefix and light markdown go, the words stay", () => {
    for (const who of ["Bull", "Bear", "Aggressive", "Conservative", "Neutral"])
      expect(plainTurn(`${who} Analyst: giá tăng`)).toBe("giá tăng");
    expect(plainTurn("Bull Analyst: ## Luận điểm\n**Lãi** tăng 2 * 3\n#5 giữ, <b>x</b>"))
      .toBe("Luận điểm\nLãi tăng 2 * 3\n#5 giữ, <b>x</b>");
    expect(plainTurn("Theo Bear Analyst: giá giảm")).toBe("Theo Bear Analyst: giá giảm");
    // a resumed run hands over several turns as one text
    expect(plainTurn("\nBull Analyst: một\n\nBull Analyst: hai\n  Bull Analyst: ba")).toBe("một\n\nhai\nba");
  });

  test("turns are cleaned before they are numbered, and a debater between turns sits at a done desk", () => {
    const p = agentsProgress([...DONE4, "between", "running"],
      { room: 1, rounds: 2, turns: { 4: 1 }, texts: { 4: ["Bull Analyst: **mua**"] } });
    const [bull, bear] = agentViews(p, 1);
    expect(bull).toMatchObject({ text: "Lượt 1/2. mua", state: "waiting", desk: "done", label: "Xong lượt 1/2, chờ lượt sau" });
    expect(bear.desk).toBe("running");
  });
});

describe("agents", () => {
  const agent = (p: Progress, room: number, i = 0) => agentViews(p, room, "2026-11-06T10:44:00")[i];

  test("every state has its words", () => {
    const p = agentsProgress(["running", "done", "error", "stopped"]);
    expect(agentViews(p, 0, "2026-11-06T10:44:00").map((a) => [a.label, a.text])).toEqual([
      ["Đang làm từ 10:31", "Chưa có kết quả"], ["Xong lúc 10:35", "—"],
      ["Lỗi lúc 10:44", "Không có kết quả. Nội dung lỗi ở phía trên."],
      ["Đã dừng lúc 10:44", "Không có kết quả, dừng khi phòng này gặp lỗi"],
    ]);
  });

  test("rounds are numbered only when every round has its own text", () => {
    const p = agentsProgress([...DONE4, "between"], { room: 1, rounds: 2, turns: { 4: 1 }, texts: { 4: ["một"] } });
    expect(agent(p, 1)).toMatchObject({ label: "Xong lượt 1/2, chờ lượt sau", text: "Lượt 1/2. một", full: true, state: "waiting" });
    const two = agentsProgress([...DONE4, "done"], { room: 1, rounds: 2, turns: { 4: 2 }, texts: { 4: ["một", "hai"] } });
    expect(agent(two, 1).text).toBe("Lượt 1/2. một\n\nLượt 2/2. hai");
    // a resumed run delivers the finished turns as one block
    const resumed = agentsProgress([...DONE4, "running"], { room: 1, rounds: 3, turns: { 4: 2 }, texts: { 4: ["một và hai"] } });
    expect(agent(resumed, 1)).toMatchObject({ text: "một và hai", label: "Đang làm lượt 3/3" });
  });
});

describe("heading and error", () => {
  const research = (progress: Progress, more: Partial<RunStatus> = {}) =>
    runOf({ command: "research", ticker: "HPG.VN", progress, ...more });
  const failed = (progress: Progress) =>
    research(progress, { status: "error", error: "boom", ended: "2026-11-06T10:44:00" });

  test("running names the room, and the round of a debate", () => {
    expect(runHeading(research(agentsProgress(["running", "running", "running", "running"])))).toEqual({
      title: "HPG: 4 agent đang phân tích cùng lúc",
      sub: "Bắt đầu 10:31, đã chạy 3 phút. Không hủy được. Rời màn này thì lệnh vẫn chạy.",
    });
    const debate = agentsProgress([...DONE4, "running"], { room: 1, rounds: 2 });
    expect(runHeading(research(debate)).title).toBe("HPG: phe mua và phe bán đang tranh luận, lượt 1/2");
    const closing = agentsProgress([...DONE4, "done", "done", "running"], { room: 1 });
    expect(runHeading(research(closing)).title).toBe("HPG: đang chốt kết quả tranh luận");
    expect(runHeading(research(agentsProgress([], { started: false }))).title).toBe("Đang phân tích HPG");
  });

  test("done with a rating, and without one", () => {
    const all = Array<AgentState>(12).fill("done");
    const done = (rating: string | null) =>
      research(agentsProgress(all, { room: 4, rating }), { status: "done", ended: "2026-11-06T10:46:00" });
    expect(runHeading(done("Hold"))).toEqual({
      title: "HPG: kết luận Hold", sub: "Chạy từ 10:31 đến 10:46. Đây là ý kiến của AI, không phải lệnh.",
    });
    expect(runHeading(done(null)).title).toBe("HPG: đã xong, chưa đọc được kết luận");
  });

  test("an analyst failure names the room only", () => {
    const run = failed(agentsProgress(["done", "stopped"], { failed: { room: 0, agent: null } }));
    expect(runHeading(run).title).toBe("HPG: dừng vì lỗi ở phòng Phân tích");
    expect(runHeading(run).sub).toBe("Bắt đầu 10:31, dừng lúc 10:44. Các phòng sau chưa chạy.");
    expect(errorName(run)).toBe("Phòng Phân tích báo lỗi lúc 10:44. Không xác định được agent nào lỗi.");
  });

  test("a later failure names the agent", () => {
    const run = failed(agentsProgress([...DONE4, "error"], { room: 1, failed: { room: 1, agent: "bull" } }));
    expect(runHeading(run).title).toBe("HPG: dừng vì lỗi ở agent Phe mua");
    expect(errorName(run)).toBe("Agent Phe mua báo lỗi lúc 10:44");
  });

  test("a failure before any agent ran", () => {
    const run = failed(agentsProgress(Array<AgentState>(12).fill("not_run"), { started: false }));
    expect(errorName(run)).toBe("Không bắt đầu được");
    expect(runHeading(run)).toEqual({ title: "Phân tích HPG đã dừng vì lỗi", sub: "Bắt đầu 10:31, dừng lúc 10:44." });
  });

  test("a failure after all twelve are done blames no agent", () => {
    const run = failed(agentsProgress(Array<AgentState>(12).fill("done"), { room: 4, rating: "Hold" }));
    expect(runHeading(run).title).toBe("HPG: đã có kết luận nhưng lệnh dừng vì lỗi");
    expect(errorName(run)).toBe("Lệnh báo lỗi lúc 10:44");
    expect(roomViews(run.progress!).map((r) => r.label)).toEqual(Array(5).fill("Xong"));
  });

  test("steps: the skipped one says so", () => {
    const progress = stepsProgress("morning", ["done", "done", "done", "skipped", "running", "waiting"]);
    expect(stepViews(progress).map((s) => [s.name, s.label])).toEqual([
      ["Đọc kế hoạch", "Xong lúc 10:35"], ["Đọc thị trường thế giới", "Xong lúc 10:35"], ["Đọc tin qua đêm", "Xong lúc 10:35"],
      ["Phân tích tin", "Bỏ qua"], ["Đánh giá danh mục", "Từ 10:31"], ["Viết báo cáo", "Chờ"],
    ]);
    expect(runHeading(runOf({ command: "morning", progress })).title).toBe("Đang chạy báo cáo sáng");
  });

  test("a collection that finished names its total", () => {
    const progress: Progress = { kind: "collect", symbol: "VNM", index: 28, done: 28, total: 28, stopped: null };
    expect(runHeading(runOf({ command: "collect", progress, status: "done", ended: "2026-11-06T10:46:00" }))).toEqual({
      title: "Thu thập dữ liệu đã xong", sub: "Chạy từ 10:31 đến 10:46, đủ 28 mã.",
    });
    expect(runHeading(runOf({ command: "collect", progress: { ...progress, missing: ["HPG", "VNM"] }, status: "done",
      ended: "2026-11-06T10:46:00" })).sub).toBe("Chạy từ 10:31 đến 10:46. Đã duyệt 28 mã, chưa lưu được đủ 2 mã.");
  });

  test("times of a run from an earlier day carry the date", () => {
    const next = "2026-11-07";
    const run = failed(agentsProgress(["done", "stopped", "running"], { failed: { room: 0, agent: null } }));
    expect(runHeading(run, next).sub).toBe("Bắt đầu 06/11 10:31, dừng lúc 06/11 10:44. Các phòng sau chưa chạy.");
    expect(runHeading(run, "2026-11-06").sub).toBe("Bắt đầu 10:31, dừng lúc 10:44. Các phòng sau chưa chạy.");
    expect(errorName(run, next)).toMatch(/^Phòng Phân tích báo lỗi lúc 06\/11 10:44\./);
    expect(agentViews(run.progress!, 0, run.ended, next).slice(0, 3).map((a) => a.label))
      .toEqual(["Xong lúc 06/11 10:35", "Đã dừng lúc 06/11 10:44", "Đang làm từ 06/11 10:31"]);
    const steps = stepsProgress("morning", ["done", "error", "running", "waiting", "waiting", "waiting"]);
    expect(stepViews(steps, next).map((s) => s.label).slice(0, 3))
      .toEqual(["Xong lúc 06/11 10:35", "Lỗi lúc 06/11 10:35", "Từ 06/11 10:31"]);
  });
});

describe("ranking", () => {
  const rank = (more: Partial<RunStatus>) => runOf({ command: "rank", ...more });

  test("the nine steps in the server's order, named and marked where they call a model", () => {
    const steps = stepViews(stepsProgress("rank", Array(9).fill("waiting")));
    expect(steps.map((s) => [s.name, s.ai])).toEqual([
      ["Đọc tài khoản và tổng kết xếp hạng cũ", true], ["Lọc cổ phiếu trong rổ", false],
      ["Phân tích vĩ mô và ngành", true], ["Quan điểm thị trường", true], ["Viết thẻ từng mã", true],
      ["Đọc lại phân tích cũ", false], ["Hội đồng tranh luận", true], ["Quyết định của CIO", true],
      ["Viết báo cáo", false],
    ]);
  });

  test("the other routines keep their names", () => {
    const names = (c: "morning" | "evening") => stepViews(stepsProgress(c, Array(6).fill("waiting"))).map((s) => s.name);
    expect(names("morning")).toEqual(["Đọc kế hoạch", "Đọc thị trường thế giới", "Đọc tin qua đêm", "Phân tích tin",
      "Đánh giá danh mục", "Viết báo cáo"]);
    expect(names("evening")).toEqual(["Lọc cổ phiếu trong rổ", "Tính độ rộng và điều kiện kích hoạt",
      "Đọc chỉ số và kế hoạch", "Đánh giá danh mục", "Khớp tài khoản giả lập", "Viết báo cáo"]);
  });

  test.each([
    ["running", "Đang xếp hạng lại"], ["done", "Xếp hạng lại đã xong"], ["error", "Xếp hạng lại đã dừng vì lỗi"],
  ] as const)("the title of a %s ranking", (status, title) => {
    expect(runHeading(rank({ status, ended: "2026-11-06T10:44:00" })).title).toBe(title);
  });
});
