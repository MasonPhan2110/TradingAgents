import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Alert } from "./api";
import { useNews, textOf } from "./news";

const navigate = (href: string) => {
  if (window.location.hash === href) window.dispatchEvent(new HashChangeEvent("hashchange"));
  else window.location.hash = href;
};
const severity = (a: Alert) => a.level === "action" ? 0 : a.level === "watch" ? 1 : 2;

export default function AlertBar() {
  const { bar, symbols, close } = useNews();
  const box = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const previousHeight = useRef(0);
  // what of the bar has the focus before this render is put on screen
  const focused = useRef<HTMLElement | null>(null);
  const active = document.activeElement;
  focused.current = active instanceof HTMLElement && box.current?.contains(active) ? active : null;
  const [narrow, setNarrow] = useState(() => window.matchMedia?.("(max-width: 760px)").matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.("(max-width: 760px)");
    if (!query) return;
    const update = () => setNarrow(query.matches);
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, []);
  useLayoutEffect(() => {
    const update = () => {
      const height = box.current?.offsetHeight ?? 0;
      const delta = height - previousHeight.current;
      previousHeight.current = height;
      document.documentElement.style.setProperty("--alert-height", `${height}px`);
      // the browser's scroll anchoring keeps what is read in place; only one without it is helped, and only by the
      // bar's own height
      if (delta && window.scrollY > 0 && !window.CSS?.supports?.("overflow-anchor", "auto")) window.scrollBy(0, delta);
    };
    update();
    const observer = box.current && typeof ResizeObserver !== "undefined" ? new ResizeObserver(update) : null;
    if (observer && box.current) observer.observe(box.current);
    return () => observer?.disconnect();
  }, [bar, narrow]);
  useLayoutEffect(() => {
    const had = focused.current;
    focused.current = null;
    if (!had) return;
    // gone with this update: to "Đóng", or to the page when the whole bar went. Only moved: it keeps the focus.
    const next = had.isConnected ? had : closeButton.current ?? document.getElementById("main");
    if (document.activeElement !== next) next?.focus({ preventScroll: true });
  });
  const unique = [...bar].sort((a, b) => severity(a.alert) - severity(b.alert) || b.alert.at.localeCompare(a.alert.at));
  if (!unique.length) return null;
  const shown = unique.slice(0, narrow ? 1 : 3);
  const extra = unique.length - shown.length;
  return <div ref={box} className="alert-bar" role="region" aria-label="Cảnh báo mới">
    <div className="alert-bar-items">
      {shown.map(({ alert }, index) => {
        const href = alert.symbol === "VNINDEX" || alert.symbol === "VN30" ? "#/?section=market" : `#/?symbol=${alert.symbol}`;
        const item = symbols.has(alert.symbol) || alert.symbol === "VNINDEX" || alert.symbol === "VN30"
          ? <a href={href} onClick={(e) => { e.preventDefault(); navigate(href); }}>{textOf(alert)}</a>
          : <span>{textOf(alert)}</span>;
        // a listing is in the bar once, so its link stays the same element when its alert changes
        return <span key={alert.symbol}>{item}{index < shown.length - 1 && <span aria-hidden="true">;</span>}</span>;
      })}
      {extra > 0 && <a className="alert-more" href="#/?section=alerts" onClick={(e) => { e.preventDefault(); navigate("#/?section=alerts"); }}>và {extra} cảnh báo khác</a>}
    </div>
    <button ref={closeButton} type="button" className="btn" aria-label="Đóng cảnh báo mới" onClick={() => { document.getElementById("main")?.focus({ preventScroll: true }); close(); }}>Đóng</button>
  </div>;
}
