import { useEffect, useRef, useState } from "react";
import { getRun, getRunLog, type RunLog, type RunStatus } from "./api";
import { useStatus } from "./status";
import { isRunning } from "./tasksModel";

const RUN_MS = 2_000;
const HANG_MS = 10_000;

/** One command and its start; an older server has no id or began, so the clock and the name tell its runs apart. */
export const runKey = (run: RunStatus) => `${run.id}:${run.began ?? run.started_at}:${run.command}:${run.ticker}`;

/** The current command and every log line of it, asked every 2 s until it has ended. */
export function useRun(): { run: RunStatus | null; log: RunLog["lines"]; lost: boolean } {
  const { status } = useStatus();
  // the 10 s status is what tells a finished screen that another tab has started a run
  const wake = `${status?.run?.id}:${status?.run?.status}`;
  const [view, setView] = useState<{ run: RunStatus | null; log: RunLog["lines"]; lost: boolean }>(
    { run: null, log: [], lost: false });
  const held = useRef({ key: "", total: 0, lines: [] as RunLog["lines"], finished: false });

  useEffect(() => {
    let alive = true, timer: number | undefined, hang: number | undefined;
    const tick = async () => {
      let next = RUN_MS;
      try {
        const have = held.current;
        // a request that hangs must count as lost, or the reading would stop for good
        const late = new Promise<never>((_, reject) => {
          hang = window.setTimeout(() => reject(new Error("timeout")), HANG_MS);
        });
        const read = async () => {
          // the log first: if the run read after it is still the held one, these lines are that run's
          const log = await getRunLog(have.total);
          return [log, await getRun()] as const;
        };
        const [log, run] = await Promise.race([read(), late]).finally(() => window.clearTimeout(hang));
        if (!alive) return;
        const key = runKey(run);
        if (key !== have.key) {
          held.current = { key, total: 0, lines: [], finished: false };
          setView({ run, log: [], lost: false });
          next = 0;
        } else {
          const finished = !isRunning(run);
          held.current = { key, total: log.total, lines: [...have.lines, ...log.lines], finished };
          setView({ run, log: held.current.lines, lost: false });
          // ended at the read before this one too, so the log has its last lines
          if (finished && have.finished) return;
        }
      } catch {
        if (!alive) return;
        setView((v) => ({ ...v, lost: true }));
      }
      timer = window.setTimeout(tick, next);
    };
    void tick();
    return () => { alive = false; window.clearTimeout(timer); window.clearTimeout(hang); };
  }, [wake]);

  return view;
}
