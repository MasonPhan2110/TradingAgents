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
  const lastFocus = useRef<HTMLElement | null>(null);
  const previousHeight = useRef(0);
  const previousAnchors = useRef<Map<string, number>>(new Map());
  const focusAfterClose = useRef(false);
  const closeScroll = useRef<number | null>(null);
  const [narrow, setNarrow] = useState(() => window.matchMedia?.("(max-width: 760px)").matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.("(max-width: 760px)");
    if (!query) return;
    const update = () => setNarrow(query.matches);
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, []);
  useLayoutEffect(() => {
    let heightDelta = 0;
    const update = () => {
      const height = box.current?.offsetHeight ?? 0;
      const delta = height - previousHeight.current;
      heightDelta += delta;
      if (delta && window.scrollY > 0) window.scrollBy(0, delta);
      previousHeight.current = height;
      document.documentElement.style.setProperty("--alert-height", `${height}px`);
    };
    update();
    const observer = box.current && typeof ResizeObserver !== "undefined" ? new ResizeObserver(update) : null;
    if (observer && box.current) observer.observe(box.current);
    const anchors = [...document.querySelectorAll<HTMLElement>("[data-symbol], [data-section]")];
    const currentAnchors = new Map(anchors.map((element) => [
      element.dataset.symbol ? `symbol:${element.dataset.symbol}` : `section:${element.dataset.section}`,
      element.getBoundingClientRect().top + window.scrollY,
    ]));
    if (window.scrollY > 0 && previousAnchors.current.size) {
      const key = [...previousAnchors.current.entries()]
        .filter(([name]) => currentAnchors.has(name))
        .sort(([, a], [, b]) => Math.abs(a - window.scrollY - window.innerHeight / 2) - Math.abs(b - window.scrollY - window.innerHeight / 2))[0]?.[0];
      if (key) {
        const delta = currentAnchors.get(key)! - previousAnchors.current.get(key)! - heightDelta;
        if (delta) window.scrollBy(0, delta);
      }
    }
    previousAnchors.current = new Map(anchors.map((element) => [
      element.dataset.symbol ? `symbol:${element.dataset.symbol}` : `section:${element.dataset.section}`,
      element.getBoundingClientRect().top + window.scrollY,
    ]));
    return () => { observer?.disconnect(); document.documentElement.style.setProperty("--alert-height", "0px"); };
  }, [bar, narrow, symbols]);
  useEffect(() => {
    if (bar.length || !focusAfterClose.current) return;
    focusAfterClose.current = false;
    const y = window.scrollY;
    document.getElementById("main")?.focus({ preventScroll: true });
    window.scrollTo(window.scrollX, closeScroll.current ?? y);
    closeScroll.current = null;
  }, [bar.length]);
  const unique = [...bar].sort((a, b) => severity(a.alert) - severity(b.alert) || b.alert.at.localeCompare(a.alert.at));
  useLayoutEffect(() => {
    if (lastFocus.current?.tagName === "A" && !box.current?.contains(lastFocus.current)) closeButton.current?.focus();
  }, [bar]);
  if (!unique.length) return null;
  const shown = unique.slice(0, narrow ? 1 : 3);
  const extra = unique.length - shown.length;
  return <div ref={box} className="alert-bar" role="region" aria-label="Cảnh báo mới">
    <div className="alert-bar-items">
      {shown.map(({ alert }, index) => {
        const href = alert.symbol === "VNINDEX" || alert.symbol === "VN30" ? "#/?section=market" : `#/?symbol=${alert.symbol}`;
        const item = symbols.has(alert.symbol) || alert.symbol === "VNINDEX" || alert.symbol === "VN30"
          ? <a href={href} onFocus={(e) => { lastFocus.current = e.currentTarget; }} onClick={(e) => { e.preventDefault(); navigate(href); }}>{textOf(alert)}</a>
          : <span>{textOf(alert)}</span>;
        return <span key={`${alert.symbol}-${alert.kind}-${alert.level}`}>{index > 0 && <span aria-hidden="true">; </span>}{item}</span>;
      })}
      {extra > 0 && <a className="alert-more" href="#/?section=alerts" onClick={(e) => { e.preventDefault(); navigate("#/?section=alerts"); }}>và {extra} cảnh báo khác</a>}
    </div>
    <button ref={closeButton} type="button" className="btn" aria-label="Đóng cảnh báo mới" onClick={() => { closeScroll.current = Math.max(0, window.scrollY - previousHeight.current); focusAfterClose.current = true; close(); }}>Đóng</button>
  </div>;
}
