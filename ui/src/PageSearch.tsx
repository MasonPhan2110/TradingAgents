import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { NAV } from "./nav";

export type Suggestion = { href: string; label: string; hint: string };

/** Lower case without Vietnamese marks, so "tac vu" finds "Tác vụ". */
const fold = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/đ/g, "d");

const PAGES: Suggestion[] = NAV.map(({ href, label }) => ({ href, label, hint: "Màn" }));
const NONE = "Không tìm thấy màn hay mã nào.";

export function suggest(query: string): Suggestion[] {
  const text = query.trim();
  if (!text) return PAGES;
  const found = PAGES.filter((p) => fold(p.label).includes(fold(text)));
  if (/^[A-Za-z0-9]{2,5}$/.test(text)) {
    const symbol = text.toUpperCase();
    found.push({ href: `#/chart/${symbol}`, label: symbol, hint: "Chi tiết mã" });
  }
  return found;
}

/** The search button and its popup (ARIA 1.2 combobox); Ctrl+K / ⌘K opens it from anywhere. */
export default function PageSearch() {
  const [shown, setShown] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);

  const close = () => {
    setShown(false);
    setQuery("");
    setActive(0);
  };
  const dismiss = () => {
    close();
    opener.current?.focus();
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.key.toLowerCase() !== "k") return;
      e.preventDefault();
      setShown(true);
      input.current?.focus();
      input.current?.select();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!shown) return;
    input.current?.focus();
    const outside = (e: Event) => { if (!root.current?.contains(e.target as Node)) close(); };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [shown]);

  const results = suggest(query);

  const go = (s: Suggestion) => {
    // as in the menu: an address that names a part of its screen scrolls there itself
    if (!s.href.includes("?")) window.scrollTo(0, 0);
    window.location.hash = s.href;
    close();
  };

  const onKeyDown = (e: ReactKeyboardEvent) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "Enter") {
      e.preventDefault();
      if (results[active]) go(results[active]);
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      if (results.length) setActive((active + step + results.length) % results.length);
    }
  };

  const onEscape = (e: ReactKeyboardEvent) => {
    if (e.key !== "Escape" || e.nativeEvent.isComposing) return;
    e.preventDefault();
    dismiss();
  };

  return (
    <div ref={root} className="search"
      // tabbed away: close, and leave the focus where it went
      onBlur={(e) => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) close(); }}>
      <button ref={opener} type="button" className="search-btn" aria-label="Tìm màn, mã" aria-expanded={shown}
        onClick={() => (shown ? dismiss() : setShown(true))}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="7" cy="7" r="5" /><path d="m11 11 3.5 3.5" />
        </svg>
        <span className="search-word">Tìm màn, mã</span>
      </button>
      {shown && (
        <div className="search-pop" onKeyDown={onEscape}>
          <label htmlFor="search-input">Tìm màn hoặc mã</label>
          <input ref={input} id="search-input" type="text" role="combobox" autoComplete="off" aria-autocomplete="list"
            aria-expanded={results.length > 0} aria-controls="search-list"
            aria-activedescendant={results[active] ? `search-opt-${active}` : undefined}
            value={query} onChange={(e) => { setQuery(e.target.value); setActive(0); }} onKeyDown={onKeyDown} />
          <ul id="search-list" role="listbox" aria-label="Gợi ý" className="search-list">
            {results.map((s, i) => (
              // keep the focus in the input when an option is pressed
              <li key={s.href} id={`search-opt-${i}`} role="option" aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()} onClick={() => go(s)}>
                <span>{s.label}</span> <span className="muted">{s.hint}</span>
              </li>
            ))}
            {!results.length && (
              <li className="search-empty" role="option" aria-selected={false} aria-disabled="true">{NONE}</li>
            )}
          </ul>
          <button type="button" className="icon-btn" onClick={dismiss}>Đóng</button>
          <span className="sr-only" aria-live="polite">{results.length ? `${results.length} gợi ý` : NONE}</span>
        </div>
      )}
    </div>
  );
}
