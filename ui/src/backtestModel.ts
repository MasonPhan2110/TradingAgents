import type { Backtest } from "./api";

export type Play = { state: "idle" | "playing" | "paused" | "done" | "stopped"; at: number };

export const parseCapital = (text: string) => Number(text.replace(/\D/g, "").slice(0, 12));

/** One 200 ms tick: at speed ×1 a session a second. */
export function step(p: Play, speed: number, sessions: number): Play {
  if (p.state !== "playing") return p;
  const at = Math.min(sessions - 1, p.at + speed / 5);
  return { state: at >= sessions - 1 ? "done" : "playing", at };
}

export function seek(p: Play, to: number, sessions: number): Play {
  return { state: p.state === "playing" ? "playing" : to >= sessions - 1 ? "done" : "paused", at: to };
}

/** The account after the session ``at``; rates are fractions. The capital is the first peak. */
export function figures(b: Backtest, at: number) {
  const seen = b.days.slice(0, Math.floor(at) + 1);
  const { equity, vn30: index } = seen[seen.length - 1];
  let peak = b.capital, drawdown = 0;
  for (const d of seen) {
    peak = Math.max(peak, d.equity);
    drawdown = Math.min(drawdown, d.equity / peak - 1);
  }
  const pct = equity / b.capital - 1;
  const vn30 = index == null ? null : index / b.capital - 1;
  // from the two percentages as ``format.pct`` shows them, so the three figures add up on screen
  const shown = (v: number) => Math.round(v * 100 * 100);
  const alpha = vn30 == null ? null : (shown(pct) - shown(vn30)) / 1e4;
  return { equity, pct, gain: equity - b.capital, vn30, alpha, drawdown };
}

/** The drawing in a 1000x320 box, as far as the session ``at``; the scale holds every session, so it stays put. */
export function chart(b: Backtest, at: number) {
  const now = Math.floor(at), n = b.days.length;
  const all = [b.capital, ...b.days.flatMap((d) => (d.vn30 == null ? [d.equity] : [d.equity, d.vn30]))];
  let lo = Math.min(...all), hi = Math.max(...all);
  if (hi === lo) [lo, hi] = [lo * 0.99, hi * 1.01];
  const X = (i: number) => (n > 1 ? (i / (n - 1)) * 1000 : 500);
  const Y = (v: number) => 10 + ((hi - v) / (hi - lo)) * 270;
  const point = (i: number, v: number) => `${X(i).toFixed(1)} ${Y(v).toFixed(1)}`;
  // a missing session breaks the line; a point with no neighbour draws nothing there, so it goes to ``dots`` too
  const line = (value: (i: number) => number | null) => {
    let path = "", dots = "", broken = true;
    for (let i = 0; i <= now; i++) {
      const v = value(i);
      if (v != null) {
        path += `${broken ? "M" : "L"}${point(i, v)}`;
        if (broken && (i === now || value(i + 1) == null)) dots += `M${point(i, v)}h0`;
      }
      broken = v == null;
    }
    return { path, dots };
  };
  const equity = line((i) => b.days[i].equity), vn30 = line((i) => b.days[i].vn30);
  const raw = (hi - lo) / 5, unit = 10 ** Math.floor(Math.log10(raw));
  const gap = unit * [1, 2, 5, 10].find((m) => m * unit >= raw)!;
  const ys: { y: number; t: string }[] = [];
  for (let v = Math.ceil(lo / gap) * gap; v < hi; v += gap)
    ys.push({ y: Y(v), t: `${(v / 1e6).toLocaleString("vi-VN", { maximumFractionDigits: 6 })} tr` });
  const marks = [...new Set([0, 0.25, 0.5, 0.75, 1].map((z) => Math.round(z * (n - 1))))];
  const xs = marks.map((i) => ({
    x: X(i) / 10,
    t: `${b.days[i].day.slice(8, 10)}/${b.days[i].day.slice(5, 7)}`,
    shift: n > 1 && i === 0 ? "none" : n > 1 && i === n - 1 ? "translateX(-100%)" : "translateX(-50%)",
  }));
  // the two tags on the right never cover each other
  const index = b.days[now].vn30;
  let y1 = Y(b.days[now].equity) - 10;
  let y2 = index == null ? null : Y(index) - 10;
  if (y2 != null && Math.abs(y1 - y2) < 22) {
    const middle = (y1 + y2) / 2, half = y1 <= y2 ? -11 : 11;
    [y1, y2] = [middle + half, middle - half];
  }
  return {
    equity: equity.path, equityDots: equity.dots,
    vn30: vn30.path, vn30Dots: vn30.dots,
    grid: ys.map((t) => `M0 ${t.y.toFixed(1)}H1000`).join(""),
    capital: `M0 ${Y(b.capital).toFixed(1)}H1000`,
    now: `M${X(now).toFixed(1)} 0V290`,
    ys, xs, y1, y2,
  };
}
