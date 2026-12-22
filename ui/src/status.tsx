import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { getJSON, type Status } from "./api";

const REFRESH_MS = 10_000;

/** ``done`` is called at the first good answer to a request sent by this call or later. */
export type StatusState = { status: Status | null; lost: boolean; lastOk: string | null; refresh: (done?: () => void) => void };
type Read = Omit<StatusState, "refresh">;

const hanoiTime = new Intl.DateTimeFormat("en-GB",
  { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

const Context = createContext<StatusState>({ status: null, lost: false, lastOk: null, refresh: () => {} });
export const useStatus = () => useContext(Context);

/** The one reader of /api/status: every 10 s while the tab is visible, and at once when it becomes visible. */
export function StatusProvider({ children }: { children: ReactNode }) {
  const [read, setRead] = useState<Read>({ status: null, lost: false, lastOk: null });
  const load = useRef((_done?: () => void) => {});
  const refresh = useCallback((done?: () => void) => load.current(done), []);

  useEffect(() => {
    let alive = true, sent = 0, applied = 0, failures = 0;
    const timeouts = new Set<number>();
    let waiting: { from: number; done: () => void }[] = [];
    load.current = (done) => {
      const mine = ++sent;
      if (done) waiting.push({ from: mine, done });
      let timeout = 0;
      // a request that hangs must count as a failure, or old numbers would never be flagged
      const late = new Promise<never>((_, reject) => {
        timeout = window.setTimeout(() => reject(new Error("timeout")), REFRESH_MS);
        timeouts.add(timeout);
      });
      const settle = (apply: () => void) => {
        clearTimeout(timeout);
        timeouts.delete(timeout);
        if (!alive || mine < applied) return;
        applied = mine;
        apply();
      };
      Promise.race([getJSON<Status>("/api/status"), late]).then(
        (status) => settle(() => {
          failures = 0;
          setRead({ status, lost: false, lastOk: hanoiTime.format(new Date()) });
          waiting.filter((w) => w.from <= mine).forEach((w) => w.done());
          waiting = waiting.filter((w) => w.from > mine);
        }),
        () => settle(() => {
          failures++;
          if (failures >= 2) setRead((r) => ({ ...r, lost: true }));
        }),
      );
    };
    const whenVisible = () => { if (document.visibilityState === "visible") load.current(); };
    load.current();
    const id = setInterval(whenVisible, REFRESH_MS);
    document.addEventListener("visibilitychange", whenVisible);
    return () => {
      alive = false;
      clearInterval(id);
      timeouts.forEach((t) => clearTimeout(t));
      document.removeEventListener("visibilitychange", whenVisible);
    };
  }, []);

  return <Context.Provider value={{ ...read, refresh }}>{children}</Context.Provider>;
}
