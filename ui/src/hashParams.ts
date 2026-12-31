/** Deep links: the params after "?" in the hash, and the highlight of the element a link points at. */
import { useEffect, useRef, useState } from "react";

export const CONTROL_SECTIONS = ["run", "login"] as const;
export const DASHBOARD_SECTIONS = ["holdings", "alerts", "market", "plan"] as const;

const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";
const HIGHLIGHT_CLASS = "deep-target";
const HIGHLIGHT_MS = 2000;

/** Everything after the first "?" of the hash, still encoded; "" when there is none. */
function queryOf(hash: string): string {
  const at = hash.indexOf("?");
  return at < 0 ? "" : hash.slice(at + 1);
}

function parse(query: string): URLSearchParams {
  try {
    return new URLSearchParams(query);
  } catch {
    return new URLSearchParams();
  }
}

/** ``get`` returns the first value of a repeated key; malformed escapes never throw. */
export function hashParams(hash: string = window.location.hash): URLSearchParams {
  return parse(queryOf(hash));
}

/** The params of the current hash, kept up to date; ``query`` is the raw string, usable as an effect key. */
export function useHashParams(): { params: URLSearchParams; query: string; revision: number } {
  const [state, setState] = useState(() => ({ hash: window.location.hash, revision: 0 }));
  const queued = useRef<string | null>(null);
  const currentHash = useRef(state.hash);
  useEffect(() => {
    const on = (event: HashChangeEvent) => {
      const hash = window.location.hash;
      // Browsers emit an initial hashchange asynchronously after assigning location.hash.
      // The initial state already contains that hash; synthetic same-address events still count.
      if (event.oldURL && hash === currentHash.current) return;
      if (queued.current === hash) return;
      queued.current = hash;
      currentHash.current = hash;
      setState((old) => ({ hash, revision: old.revision + 1 }));
      window.setTimeout(() => { if (queued.current === hash) queued.current = null; }, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const query = queryOf(state.hash);
  return { params: parse(query), query, revision: state.revision };
}

let cancelCurrent: (() => void) | null = null;

/**
 * Scrolls to ``el``, focuses it and marks it for a moment; the focus stays afterwards.
 * Only one element is marked at a time. Returns a cancel function, to be called on unmount.
 */
export function highlight(el: HTMLElement): () => void {
  cancelCurrent?.();
  el.tabIndex = -1;
  const reduced = window.matchMedia?.(REDUCED_MOTION).matches ?? false;
  el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
  el.focus({ preventScroll: true });
  el.classList.add(HIGHLIGHT_CLASS);
  const cancel = () => {
    clearTimeout(timer);
    el.classList.remove(HIGHLIGHT_CLASS);
    // a stale cancel (an older target's unmount) must not forget the newer one
    if (cancelCurrent === cancel) cancelCurrent = null;
  };
  const timer = setTimeout(cancel, HIGHLIGHT_MS);
  cancelCurrent = cancel;
  return cancel;
}
