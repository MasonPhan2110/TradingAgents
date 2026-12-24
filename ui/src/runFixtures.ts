/** Made-up runs for the run screen's tests. */
import type { AgentState, Progress, RunStatus, StepState } from "./api";

const AGENTS = ["market", "sentiment", "news", "fundamentals", "bull", "bear", "manager",
  "trader", "aggressive", "conservative", "neutral", "portfolio"];
const at = (clock: string) => `2026-11-06T${clock}:00`;

type Over = {
  room?: number; rounds?: number; started?: boolean; rating?: string | null;
  failed?: { room: number; agent: string | null }; turns?: Record<number, number>; texts?: Record<number, string[]>;
};

export function agentsProgress(states: AgentState[], over: Over = {}): Extract<Progress, { kind: "agents" }> {
  const { rounds = 1, started = true } = over;
  return {
    kind: "agents", started, room: started ? over.room ?? 0 : null, rounds: { debate: rounds, risk: rounds },
    failed: over.failed ?? null, rating: over.rating ?? null,
    agents: AGENTS.map((id, i) => {
      const state = states[i] ?? "waiting";
      return {
        id, state, started: state === "waiting" || state === "not_run" ? null : at("10:31"),
        ended: state === "done" ? at("10:35") : null, turn: over.turns?.[i] ?? 0,
        of: [4, 5, 8, 9, 10].includes(i) ? rounds : 1, turns: over.texts?.[i] ?? [],
      };
    }),
  };
}

const STEPS = {
  morning: ["plan", "world", "news", "news_ai", "holdings", "report"],
  evening: ["screen", "breadth", "indices", "holdings", "paper", "report"],
  rank: ["settle", "screen", "context", "stance", "cards", "recall", "debate", "cio", "report"],
};
const AI = {
  morning: ["news_ai", "holdings"], evening: ["news_ai", "holdings"],
  rank: ["settle", "context", "stance", "cards", "debate", "cio"],
};

export function stepsProgress(command: "morning" | "evening" | "rank", states: StepState[]): Progress {
  return {
    kind: "steps",
    steps: STEPS[command].map((id, i) => ({
      id, ai: AI[command].includes(id), state: states[i],
      started: states[i] === "waiting" ? null : at("10:31"),
      ended: states[i] === "done" || states[i] === "error" ? at("10:35") : null,
    })),
  };
}

export const runOf = (more: Partial<RunStatus> = {}): RunStatus => ({
  status: "running", command: "research", ticker: null, started_at: "10:31", finished_at: null, error: null, report: null,
  id: 1, began: at("10:31"), ended: null, elapsed_s: 200, progress: null, ...more,
});
