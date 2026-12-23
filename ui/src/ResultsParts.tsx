/** What the results screen and its details share: the marks, the tables, and what is found again on the way back. */
import { createContext, useContext, useEffect, useRef, useState, type ComponentProps, type ReactNode } from "react";
import type { Evidence } from "./api";
import { tone } from "./format";
import { LEVELS, percent, shown, waiting } from "./resultsModel";
import StateIcon from "./StateIcon";

export const NEVER = "không đo được";

/** Kept while the app is open: the row pressed and the choices made on the main screen and on each detail. */
export type Memory = Map<string, unknown>;
/** `place` is the detail on the screen, "" for the main one. */
export const Place = createContext<{ memory: Memory; place: string }>({ memory: new Map(), place: "" });

export function useKept<T>(key: string, initial: T): [T, (value: T) => void] {
  const { memory, place } = useContext(Place);
  const name = `${place}/${key}`;
  const [value, setValue] = useState<T>(() => (memory.get(name) as T | undefined) ?? initial);
  return [value, (next) => { memory.set(name, next); setValue(next); }];
}

/** A link that leaves this place, and takes the focus when the reader comes back to it. */
export function RowLink({ id, ...link }: { id: string } & ComponentProps<"a">) {
  const { memory, place } = useContext(Place);
  const name = `${place}/pressed`;
  const el = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (memory.get(name) !== id) return;
    memory.delete(name);
    // the focus is on the page itself when what held it is gone; the menu keeps its own
    if (document.activeElement === document.body) el.current?.focus();
  }, []);
  return <a {...link} ref={el} onClick={() => memory.set(name, id)} />;
}
/** The link to a ranking's report, the one that appears after its screen. */
export const REPORT = "report";
export const SymbolLink = ({ id, symbol }: { id: string; symbol: string }) =>
  <RowLink id={id} href={`#/chart/${symbol}`} aria-label={`${symbol}, mở chi tiết mã`}>{symbol}</RowLink>;

/** The colour of a figure shown to one digit: none when it shows as zero. */
export const colour = (x: number | null) => tone(x, 0.0005);

export function Lined({ d, width = 12, height = 12 }: { d: string; width?: number; height?: number }) {
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
  );
}
export const Cross = () => <Lined d="M2.5 2.5l7 7M9.5 2.5l-7 7" />;
export const Go = () => <span className="go" aria-hidden="true"><Lined d="m2.5 2 5 5-5 5" width={10} height={14} /></span>;

export function Level({ level }: { level: Evidence }) {
  return (
    <span className={`evidence ${level}`}>
      {level === "useful" ? <StateIcon state="done" /> : level === "useless" ? <Cross /> : (
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
          <circle cx="6" cy="6" r="4.8" fill="none" stroke="currentColor" strokeWidth="1.5"
            strokeDasharray={level === "none" ? "2.4 1.8" : undefined} />
          {level === "few" && <path d="M6 6V1.2A4.8 4.8 0 0 1 10.8 6Z" fill="currentColor" />}
        </svg>
      )}
      {LEVELS[level]}
    </span>
  );
}
export const focusOn = (id: string) => document.getElementById(`results-${id}`);

/** The rows, cut to the `first` ones when they are many. `unit` names them on the button that shows the rest. */
export function Table<T>({ id, label, unit, layout, head, rows, first, row }: {
  id: string; label: string; unit?: string; layout: string; head: ReactNode; rows: T[]; first?: number; row: (r: T) => ReactNode;
}) {
  const [all, setAll] = useKept(`all ${id}`, false);
  const list = shown(rows, all, first);
  return (
    <>
      <div role="table" aria-label={label} className={`result-table ${layout}`}>
        <div role="row" className="result-row head">{head}</div>
        {list.map(row)}
      </div>
      {list.length < rows.length && (
        // the button leaves with its press: the focus goes to the title of the list it opened
        <button type="button" className="btn" onClick={() => { setAll(true); focusOn(id)?.focus({ preventScroll: true }); }}>
          Xem cả {rows.length} {unit}
        </button>
      )}
    </>
  );
}

export const Head = ({ className, children }: { className?: string; children: ReactNode }) =>
  <div role="columnheader" className={className}>{children}</div>;
/** `name` stands beside the figure where a narrow screen moves the cell under the row, away from its heading. */
export const Cell = ({ className = "", name, children }: { className?: string; name?: string; children: ReactNode }) => (
  <div role="cell" className={className}>{name && <span className="cell-name">{name} </span>}{name ? <span>{children}</span> : children}</div>
);
export const Change = ({ x, text = percent }: { x: number | null; text?: (x: number | null) => string }) =>
  <span className={colour(x)}>{text(x)}</span>;
/** The word "phiên" is left to screen readers where the column is narrow. */
export function Waiting({ done, of }: { done: number; of: number }) {
  return <span className="faint waiting">{waiting(done, of).replace(" phiên", "")}<span className="unit"> phiên</span></span>;
}
