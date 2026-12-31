import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Alert, Overview } from "./api";
import { rowAlert } from "./today";

type NewsItem = { alert: Alert; received: number };
type News = {
  bar: NewsItem[];
  symbols: ReadonlySet<string>;
  close: () => void;
  take: (overview: Overview) => void;
  isNew: (symbol: string, kind: string, level: Alert["level"]) => boolean;
};
const Context = createContext<News | null>(null);
const EMPTY: News = { bar: [], symbols: new Set(), close: () => {}, take: () => {}, isNew: () => false };
const rank: Record<Alert["level"], number> = { action: 0, watch: 1, info: 2 };
const indexKinds = new Set(["cross_cut", "fall"]);

function alertAge(a: Alert, o: Overview): number | null {
  const at = a.at.length >= 16 ? a.at.slice(0, 16) : `${o.day}T${a.at}:00`;
  const stamp = at.includes("T") ? at : `${o.day}T${at}:00`;
  const then = Date.parse(`${stamp}+07:00`);
  const now = Date.parse(o.now);
  if (!Number.isFinite(then) || !Number.isFinite(now)) return null;
  return Math.round((now - then) / 60000);
}

function currentAlerts(o: Overview): Alert[] {
  if ((o.phase ?? "open") !== "open") return [];
  const selected = o.tiles.flatMap((t) => {
    const a = rowAlert(t, o.alerts);
    return a ? [a] : [];
  });
  const indices = o.alerts.filter((a) => indexKinds.has(a.kind) && a.level === "action" && a.active !== false);
  const result = [...selected, ...indices].filter((a) => {
    const age = alertAge(a, o);
    return age != null && age >= 0 && age <= 2;
  });
  return result;
}

export function NewsProvider({ children }: { children: ReactNode }) {
  const [known, setKnown] = useState<Set<string>>(() => new Set());
  const [bar, setBar] = useState<NewsItem[]>([]);
  const [announcement, setAnnouncement] = useState("");
  const [symbols, setSymbols] = useState<ReadonlySet<string>>(new Set());
  const [current, setCurrent] = useState<ReadonlySet<string>>(new Set());
  const [clock, setClock] = useState(() => Date.now());
  const day = useRef<string | null>(null);
  const initialized = useRef(false);
  const knownRef = useRef(known);
  useEffect(() => {
    const id = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const take = useCallback((o: Overview) => {
    const found = currentAlerts(o);
    setSymbols(new Set(o.tiles.map((t) => t.symbol)));
    setCurrent(new Set(found.map((a) => `${a.symbol}|${a.kind}|${a.level}`)));
    if (day.current !== o.day) {
      setKnown(new Set());
      knownRef.current = new Set();
      setBar([]);
      setAnnouncement("");
      day.current = o.day;
      initialized.current = false;
    }
    if (!initialized.current) {
      const baseline = new Set(found.map((a) => `${a.symbol}|${a.kind}|${a.level}`));
      knownRef.current = baseline;
      setKnown(baseline);
      initialized.current = true;
      return;
    }
    const next = new Set(knownRef.current);
    const fresh = found.filter((a) => {
        const key = `${a.symbol}|${a.kind}|${a.level}`;
        if (next.has(key)) return false;
        next.add(key);
        return true;
      });
      knownRef.current = next;
      setKnown(next);
      if (fresh.length) {
      const received = Date.now();
      setBar((oldBar) => [...oldBar, ...fresh.map((alert) => ({ alert, received }))]);
      setAnnouncement(fresh.map((a) => textOf(a)).join("; "));
      window.setTimeout(() => setAnnouncement(""), 60_000);
      }
  }, []);
  const close = useCallback(() => { setBar([]); setAnnouncement(""); }, []);
  const isNew = useCallback((symbol: string, kind: string, level: Alert["level"]) =>
    current.has(`${symbol}|${kind}|${level}`) && bar.some((n) => n.alert.symbol === symbol && n.alert.kind === kind && n.alert.level === level && clock - n.received < 60_000), [bar, clock, current]);
  const value = useMemo(() => ({ bar, symbols, close, take, isNew }), [bar, symbols, close, take, isNew]);
  return <Context.Provider value={value}><div data-news-announcement="true" aria-live="polite" role="status" className="sr-only">{announcement}</div>{children}</Context.Provider>;
}

export function useNews(): News {
  const value = useContext(Context);
  return value ?? EMPTY;
}

export const textOf = (a: Alert): string => {
  const suffix = ` lúc ${a.at.slice(-5)}`;
  if (a.symbol === "VNINDEX" || a.symbol === "VN30") {
    return `${a.symbol} ${a.kind === "cross_cut" ? "vượt ngưỡng giảm tỷ trọng" : "vừa giảm mạnh"}${suffix}`;
  }
  const words: Record<string, string> = {
    stop: a.level === "action" ? "dưới cắt lỗ, cần quyết định trong hôm nay," : "vừa xuống dưới cắt lỗ",
    near_stop: "vừa tới gần cắt lỗ", take_profit: "vừa tới mức chốt lời", floor: "vừa xuống sát sàn", ceiling: "vừa lên sát trần",
    move: "vừa biến động mạnh", in_zone: "vừa vào vùng mua", buy_under_stop: "vừa xuống dưới cắt lỗ của kế hoạch",
    sell_pressure: "bị bán mạnh gần cắt lỗ", bid_dry: "bên mua cạn gần sàn", no_quote: "không đọc được giá",
  };
  return `${a.symbol} ${words[a.kind] ?? a.message}${suffix}`;
};
