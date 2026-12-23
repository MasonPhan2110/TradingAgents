/** The run drawn as an office: five rooms, twelve desks and the listing's folder moving between them. */
import type { agentViews, roomViews } from "./runModel";
import StateIcon from "./StateIcon";
import { ROOMS } from "./statusText";

// per room: the floor's wall, ground and two sides, then the door button's left and width in %
const PLAN: [wall: string, ground: string, left: string, right: string, x: number, width: number][] = [
  ["M64 60H364V112H64Z", "M64 112H364L342 234H12Z", "M64 60V112L12 234V182Z", "M364 60V112L342 234V182Z", 1.03, 28.25],
  ["M374 60H604V112H374Z", "M374 112H604L606 234H353Z", "M374 60V112L353 234V182Z", "M604 60V112L606 234V182Z", 30.22, 21.66],
  ["M614 60H734V112H614Z", "M614 112H734L749 234H617Z", "M614 60V112L617 234V182Z", "M734 60V112L749 234V182Z", 52.83, 11.3],
  ["M744 60H974V112H744Z", "M744 112H974L1013 234H760Z", "M744 60V112L760 234V182Z", "M974 60V112L1013 234V182Z", 65.07, 21.66],
  ["M984 60H1104V112H984Z", "M984 112H1104L1156 234H1024Z", "M984 60V112L1024 234V182Z", "M1104 60V112L1156 234V182Z", 87.67, 11.3],
];
// per agent, in the agents' order: the desk's x in the drawing and the name's left in %
const SEATS: [x: number, left: number][] = [
  [90.4, 7.74], [160.5, 13.74], [230.5, 19.74], [300.6, 25.74], [412.6, 35.33], [484.2, 41.46], [555.9, 47.59],
  [678.5, 58.09], [801.1, 68.59], [872.8, 74.72], [944.4, 80.86], [1067, 91.35],
];
const FIRST_STOP = 15.15;
const WALKS = ["M177 292H479", "M479 292H683", "M683 292H887", "M887 292H1090"];

function Seat({ x, state, shirt }: { x: number; state: string; shirt: string }) {
  return (
    <g transform={`translate(${x} 160) scale(.94)`}>
      <g className={`g ${state}`}>
        <path d="M-3 -17H3V-10H-3Z" fill="var(--line-strong)" />
        <path className="mh" d="M-19 -42H19L20 -16H-20Z" />
        <path className="net" d="M-12 -35H8M-12 -29H3M-12 -23H10" />
        <path className="done-mark" d="m-8 -29 6 6 10 -12" />
        <path className="error-mark" d="M0 -37V-27M0 -22V-21.9" />
        <path className="stopped-mark" d="M-6 -35H-2V-23H-6ZM2 -35H6V-23H2Z" />
        <path d="M-31 -12H31L35 -3H-35Z" fill="var(--desk)" />
        <path d="M-35 -3H35V10H-35Z" fill="var(--desk-front)" />
        <g className="ng">
          <path d="M-15 36C-16 16 -10 9 0 9S16 16 15 36Z" fill={shirt} />
          <circle cx="0" cy="1" r="8.5" fill="var(--hair)" />
          <path d="M-10 21H10V36H-10Z" fill="var(--chair)" />
        </g>
      </g>
    </g>
  );
}

export default function OfficeFloor({ rooms, agents, symbol, selected, onSelect }: {
  rooms: ReturnType<typeof roomViews>; agents: ReturnType<typeof agentViews>; symbol: string;
  selected: number; onSelect: (room: number) => void;
}) {
  const unfinished = rooms.findIndex((r) => r.state !== "done");
  const current = unfinished < 0 ? rooms.length - 1 : unfinished;
  const busy = agents.findIndex((a) => a.state === "running" || a.state === "error");
  const folder = unfinished < 0 ? SEATS[SEATS.length - 1][1]
    : current === 0 ? FIRST_STOP : SEATS[busy < 0 ? ROOMS[current][2] : busy][1];
  return (
    <div className="san">
      <svg className="floor" viewBox="0 0 1168 312" aria-hidden="true">
        {rooms.map((r) => {
          const [wall, ground, left, right] = PLAN[r.id];
          return (
            <g className={`p ${r.state}`} key={r.id}>
              <path className="p-wall" d={wall} />
              <path className="p-ground" d={ground} />
              <path className="p-side" d={left} />
              <path className="p-side" d={right} />
            </g>
          );
        })}
        {agents.map((a, i) => (
          <Seat key={a.id} x={SEATS[i][0]} state={a.desk} shirt={i % 3 === 1 ? "var(--shirt-2)" : "var(--shirt)"} />
        ))}
        <path className="walk" d="M12 292H1156" />
        {WALKS.slice(0, current).map((d) => <path className="walked" d={d} key={d} />)}
      </svg>
      {rooms.map((r) => (
        <button type="button" className="bien" key={r.id} style={{ left: `${PLAN[r.id][4]}%`, width: `${PLAN[r.id][5]}%` }}
          aria-pressed={r.id === selected} onClick={() => onSelect(r.id)}>
          <span className="hop-ten">
            <span className="strong">{r.name}</span>
            <span className={`tt-p ${r.state}`}><StateIcon state={r.state} />{r.label}</span>
          </span>
        </button>
      ))}
      {agents.map((a, i) => (
        <span className={`ten-ghe ${a.desk}`} style={{ left: `${SEATS[i][1]}%` }} aria-hidden="true" key={a.id}>{a.name}</span>
      ))}
      <span className="hoso" style={{ left: `${folder}%` }} aria-hidden="true">
        <svg width="22" height="36" viewBox="0 0 22 36">
          <path d="M7 25V34M14 25V34" stroke="var(--hair)" strokeWidth="4" strokeLinecap="round" />
          <path d="M3 28C2 16 6 12 11 12S19 16 18 28Z" fill="var(--shirt)" />
          <circle cx="11" cy="7" r="6" fill="var(--skin)" />
          <path d="M5 7C5 2 8 .8 11 .8S17 2 17 7C14 5 8 5 5 7Z" fill="var(--hair)" />
        </svg>
        <b>{symbol}</b>
      </span>
    </div>
  );
}
