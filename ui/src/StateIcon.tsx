/** The mark beside a state's words; waiting and not-run states have none. */
export default function StateIcon({ state }: { state: string }) {
  const filled = (d: string) => (
    <svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><path d={d} fill="currentColor" /></svg>
  );
  const lined = (d: string, size = 12, box = "0 0 12 12", width = 2) => (
    <svg width={size} height={size} viewBox={box} fill="none" stroke="currentColor" strokeWidth={width}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
  );
  if (state === "running") return filled("M3 1.5 10 6 3 10.5Z");
  if (state === "stopped") return filled("M2.5 1.5H5V10.5H2.5ZM7 1.5H9.5V10.5H7Z");
  if (state === "done") return lined("m2 6.5 3 3 5-7");
  if (state === "skipped") return lined("M1.5 2.5 5 6 1.5 9.5M7 2.5 10.5 6 7 9.5");
  if (state === "error") return lined("M8 2 15 14H1ZM8 6.5v3.4M8 12v.01", 13, "0 0 16 16", 1.8);
  return null;
}
