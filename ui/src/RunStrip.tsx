import { useEffect, useState } from "react";
import { useStatus } from "./status";
import { runStrip } from "./statusText";

/** The command running now, or how the one this tab watched has ended. */
export default function RunStrip({ route }: { route: string }) {
  const run = useStatus().status?.run;
  const strip = run ? runStrip(run) : null;
  // the run screen shows all of it
  const onRun = route === "#/run";
  // without it, a run that ended this morning would be announced all day
  const [watched, setWatched] = useState(false);
  useEffect(() => {
    if (strip?.state === "running") setWatched(true);
    else if (onRun) setWatched(false);
    // `run` is a new object on every answer, which arms a strip closed while still running
  }, [run, onRun]);
  const shown = strip && !onRun && (strip.state === "running" || watched) ? strip : null;
  // the live region stays mounted, or its first words would not be announced
  return (
    <div role="status">
      {shown && (
        <a className={`run-strip ${shown.state}`} href={shown.href} onClick={() => setWatched(false)}>
          {shown.text}<span aria-hidden="true">›</span>
        </a>
      )}
    </div>
  );
}
