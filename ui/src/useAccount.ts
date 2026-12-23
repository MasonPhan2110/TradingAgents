import { useCallback, useEffect, useRef, useState } from "react";
import { moveQuery, unpriced, type Moves } from "./accountModel";
import type { Account } from "./api";
import { few } from "./today";

const DEBOUNCE_MS = 200;

async function get(path: string, failure: string): Promise<Account> {
  try {
    const response = await fetch(path);
    if (!response.ok) {
      let detail = `${path}: ${response.status}`;
      try {
        const body = await response.json();
        if (typeof body?.detail === "string") detail = body.detail;
      } catch { /* keep the status line */ }
      throw new Error(detail);
    }
    return (await response.json()) as Account;
  } catch (e) {
    throw new Error(failure + (e as Error).message);
  }
}

/** The moves without the listings no longer held, which the what-if must not be asked about. */
const stillHeld = (m: Moves, a: Account): Moves => {
  const own = Object.entries(m.own).filter(([symbol]) => a.rows.some((r) => r.symbol === symbol));
  return own.length === Object.keys(m.own).length ? m : { all: m.all, own: Object.fromEntries(own) };
};

type Read = { real: Account | null; assumed: Account | null; answered: Moves | null };

/** The real account and, while ``moves`` is not null, the account at the assumed prices. Both are read
 * again whenever ``pushed`` changes. ``answered`` is the moves ``assumed`` was computed with. */
export function useAccount(pushed: unknown) {
  const [read, setRead] = useState<Read>({ real: null, assumed: null, answered: null });
  const [moves, setMoves] = useState<Moves | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = useRef<Moves | null>(null);
  const seq = useRef(0);
  const timer = useRef<number | undefined>(undefined);

  const reload = useCallback(() => {
    window.clearTimeout(timer.current);
    const mine = ++seq.current;
    const sent = current.current;
    Promise.all([
      get("/api/account", "Không đọc được tài khoản: "),
      sent && get(`/api/account/whatif?${moveQuery(sent)}`, "Không tính được giả định: "),
    ]).then(([real, assumed]) => {
      if (mine !== seq.current) return;
      const missing = unpriced(real);
      // nothing to assume about without a price for each holding, or without a holding
      if (current.current && (missing.length || !real.rows.length)) {
        current.current = null;
        setError(missing.length ? `Đã về số thật: thiếu giá ${few(missing.map((r) => r.symbol))}.` : null);
      } else {
        current.current &&= stillHeld(current.current, real);
        setError(null);
      }
      setMoves(current.current);
      setRead(current.current && sent
        ? { real, assumed, answered: stillHeld(sent, real) }
        : { real, assumed: null, answered: null });
    }).catch((e: Error) => { if (mine === seq.current) setError(e.message); });
  }, []);

  useEffect(() => reload(), [pushed, reload]);
  useEffect(() => () => { seq.current++; window.clearTimeout(timer.current); }, []);

  const move = (m: Moves) => {
    current.current = m;
    setMoves(m);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(reload, DEBOUNCE_MS);
  };
  const stop = () => {
    current.current = null;
    setMoves(null);
    setError(null);
    setRead((r) => ({ ...r, assumed: null, answered: null }));
    // drops the answers still on their way and the pending move, and fetches the real figures anew
    reload();
  };

  return { ...read, moves, error, move, stop, reload };
}
