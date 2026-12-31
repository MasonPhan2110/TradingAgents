import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Alert } from "./api";
import { useNews, textOf } from "./news";

const navigate = (href: string) => {
  const next = href.slice(1);
  if (window.location.hash === next) window.dispatchEvent(new HashChangeEvent("hashchange"));
  else window.location.hash = next;
};
const severity = (a: Alert) => a.level === "action" ? 0 : a.level === "watch" ? 1 : 2;

export default function AlertBar() {
  const { bar, symbols, close } = useNews();
  const box = useRef<HTMLDivElement>(null);
  const [narrow, setNarrow] = useState(() => window.matchMedia?.("(max-width: 760px)").matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.("(max-width: 760px)");
    if (!query) return;
    const update = () => setNarrow(query.matches);
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, []);
  useLayoutEffect(() => {
    const update = () => document.documentElement.style.setProperty("--alert-height", `${box.current?.offsetHeight ?? 0}px`);
    update();
    const observer = box.current && typeof ResizeObserver !== "undefined" ? new ResizeObserver(update) : null;
    if (observer && box.current) observer.observe(box.current);
    return () => { observer?.disconnect(); document.documentElement.style.setProperty("--alert-height", "0px"); };
  }, [bar.length, narrow]);
  const unique = [...new Map(bar.map((item) => [item.alert.symbol, item])).values()]
    .sort((a, b) => severity(a.alert) - severity(b.alert) || b.received - a.received);
  if (!unique.length) return null;
  const shown = unique.slice(0, narrow ? 1 : 3);
  const extra = unique.length - shown.length;
  return <div ref={box} className="alert-bar" role="region" aria-label="Cảnh báo mới">
    <div className="alert-bar-items">
      {shown.map(({ alert }) => {
        const href = alert.symbol === "VNINDEX" || alert.symbol === "VN30" ? "#/?section=market" : `#/?symbol=${alert.symbol}`;
        return symbols.has(alert.symbol) || alert.symbol === "VNINDEX" || alert.symbol === "VN30"
          ? <a key={`${alert.symbol}-${alert.kind}-${alert.level}`} href={href} onClick={(e) => { e.preventDefault(); navigate(href); }}>{textOf(alert)}</a>
          : <span key={`${alert.symbol}-${alert.kind}-${alert.level}`}>{textOf(alert)}</span>;
      })}
      {extra > 0 && <a href="#/?section=alerts" onClick={(e) => { e.preventDefault(); navigate("#/?section=alerts"); }}>và {extra} cảnh báo khác</a>}
    </div>
    <button type="button" className="btn" onClick={close}>Đóng</button>
  </div>;
}
