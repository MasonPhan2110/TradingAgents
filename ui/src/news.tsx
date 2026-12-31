import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Alert, Overview } from "./api";
import { rowAlert } from "./today";
import { useStatus } from "./status";

type NewsItem = { alert: Alert; received: number; newUntil: number };
type News = {
  bar: NewsItem[];
  symbols: ReadonlySet<string>;
  close: () => void;
  take: (overview: Overview) => void;
  isNew: (symbol: string, kind: string, level: Alert["level"]) => boolean;
};
const Context = createContext<News | null>(null);
const EMPTY: News = { bar: [], symbols: new Set(), close: () => {}, take: () => {}, isNew: () => false };
const indexKinds = new Set(["cross_cut", "fall"]);
const levelRank: Record<Alert["level"], number> = { action: 0, watch: 1, info: 2 };
const keyOf = (a: Alert) => `${a.symbol}|${a.kind}|${a.level}`;
export const alertOrder = (a: Alert, b: Alert) =>
  (a.level === "action" ? 0 : 1) - (b.level === "action" ? 0 : 1) || b.at.localeCompare(a.at);

function alertAge(a: Alert, o: Overview): number | null {
  const at = a.at.length >= 16 ? a.at.slice(0, 16) : `${o.day}T${a.at}:00`;
  const stamp = at.includes("T") ? at : `${o.day}T${at}:00`;
  const then = Date.parse(`${stamp}+07:00`);
  const now = Date.parse(o.now);
  if (!Number.isFinite(then) || !Number.isFinite(now)) return null;
  return Math.round((now - then) / 60000);
}

/** What may be told of: each row's alert, as Hôm nay picks it, and the index alerts that can take the headline. */
function currentAlerts(o: Overview, kill: boolean): Alert[] {
  if ((o.phase ?? "open") !== "open") return [];
  const selected = o.tiles.flatMap((t) => {
    const a = rowAlert(t, o.alerts, kill);
    return a ? [a] : [];
  });
  const indices = o.alerts.filter((a) => indexKinds.has(a.kind) && a.level === "action" && a.active !== false);
  // an index may have both at once: each is its own entry, and the bar keeps one per listing
  return [...selected, ...indices];
}

/** Alerts that happened while the page was away, but are still worth telling once. */
function missedAlerts(o: Overview, kill: boolean, known: ReadonlySet<string>): Alert[] {
  if ((o.phase ?? "open") !== "open") return [];
  const today = (a: Alert) => a.at.length < 10 || a.at.slice(0, 10) === o.day;
  const dayAlerts = o.alerts.filter((a) => today(a) && !known.has(keyOf(a)));
  // the row is chosen among what was missed and what is known and still holds: a known alert that is over hides nothing
  const history = o.alerts.filter((a) => today(a) && (!known.has(keyOf(a)) || a.active !== false))
    .map((a) => ({ ...a, active: true }));
  const selected = o.tiles.flatMap((t) => {
    const picked = rowAlert(t, history, kill);
    const a = picked && dayAlerts.find((candidate) => candidate.active === false && keyOf(candidate) === keyOf(picked));
    return a ? [a] : [];
  });
  const activeIndices = new Set(dayAlerts
    .filter((a) => indexKinds.has(a.kind) && a.level === "action" && a.active !== false)
    .map((a) => a.symbol));
  const indices = dayAlerts
    .filter((a) => indexKinds.has(a.kind) && a.level === "action" && a.active === false
      && !activeIndices.has(a.symbol))
    .sort((a, b) => b.at.localeCompare(a.at))
    .filter((a, index, all) => index === all.findIndex((other) => other.symbol === a.symbol));
  return [...selected, ...indices];
}

export function NewsProvider({ children }: { children: ReactNode }) {
  const [bar, setBar] = useState<NewsItem[]>([]);
  const [announcement, setAnnouncement] = useState("");
  const [symbols, setSymbols] = useState<ReadonlySet<string>>(new Set());
  const [current, setCurrent] = useState<ReadonlySet<string>>(new Set());
  const [marks, setMarks] = useState<Map<string, number>>(() => new Map());
  const [clock, setClock] = useState(() => Date.now());
  const day = useRef<string | null>(null);
  const loaded = useRef(false);
  const knownRef = useRef<Set<string>>(new Set());
  const barRef = useRef<NewsItem[]>([]);
  const announcementId = useRef(0);
  // read when data arrives, so that ``take`` stays the same function for the screens that call it
  const killRef = useRef(false);
  killRef.current = !!useStatus().status?.kill;
  useEffect(() => {
    const id = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const show = useCallback((items: NewsItem[]) => { barRef.current = items; setBar(items); }, []);
  const take = useCallback((o: Overview) => {
    const found = currentAlerts(o, killRef.current);
    setSymbols(new Set(o.tiles.map((t) => t.symbol)));
    setCurrent(new Set(found.map(keyOf)));
    // a new day forgets the old one; only the first data after a page load is a base
    if (day.current !== o.day) {
      day.current = o.day;
      knownRef.current = new Set();
      show([]);
      setMarks(new Map());
      setAnnouncement("");
    }
    const known = knownRef.current;
    const missed = loaded.current ? missedAlerts(o, killRef.current, known) : [];
    const candidates = [...found, ...missed];
    const fresh = loaded.current ? candidates.filter((a) => !known.has(keyOf(a))) : [];
    loaded.current = true;
    for (const a of o.alerts) known.add(keyOf(a));
    if (!fresh.length) return;
    const received = Date.now();
    const items = fresh.map((alert) => ({ alert, received,
      newUntil: alert.active === false ? 0 : (alertAge(alert, o) ?? Infinity) <= 2 ? received + 60_000 : 0 }));
    const merged = [...barRef.current];
    for (const item of items) {
      const at = merged.findIndex((old) => old.alert.symbol === item.alert.symbol);
      if (at < 0) merged.push(item);
      else {
        const old = merged[at];
        // ``at`` is only to the minute: within one, what came in a later push is the later alert
        const later = item.alert.at > old.alert.at || (item.alert.at === old.alert.at && barRef.current.includes(old));
        const better = levelRank[item.alert.level] < levelRank[old.alert.level]
          || (item.alert.level === old.alert.level && later);
        if (better) merged[at] = item;
      }
    }
    show(merged);
    setMarks((old) => {
      const nextMarks = new Map(old);
      for (const item of items) if (item.newUntil) nextMarks.set(keyOf(item.alert), item.newUntil);
      return nextMarks;
    });
    const joined = items.filter((item) => merged.includes(item)).sort((a, b) => alertOrder(a.alert, b.alert));
    if (!joined.length) return;
    const id = ++announcementId.current;
    const announced = joined.slice(0, 3).map((item) => textOf(item.alert)).join("; ");
    const extra = joined.length - 3;
    setAnnouncement(`Cảnh báo mới: ${announced}${extra > 0 ? ` và ${extra} cảnh báo khác` : ""}`);
    window.setTimeout(() => { if (announcementId.current === id) setAnnouncement(""); }, 60_000);
  }, [show]);
  const close = useCallback(() => { show([]); setAnnouncement(""); }, [show]);
  const isNew = useCallback((symbol: string, kind: string, level: Alert["level"]) =>
    current.has(`${symbol}|${kind}|${level}`) && (marks.get(`${symbol}|${kind}|${level}`) ?? 0) > clock, [clock, current, marks]);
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
