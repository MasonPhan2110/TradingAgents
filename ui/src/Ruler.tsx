import type { CSSProperties } from "react";
import type { TileData } from "./api";
import { vnd } from "./format";

/** A price's place on the row's scale, in percent: from 1.5% under the stop to 13% over it, the same for every listing. */
export const rulerX = (v: number, stop: number) => (((v - stop) / stop) * 100 + 1.5) / 14.5 * 100;

/** Held inside the scale; ``off`` is the arrow of a point that lies outside it. */
function place(v: number, stop: number) {
  const x = rulerX(v, stop);
  // the slack is for rounding: a price 13% over the stop is on the edge, not past it
  return { x: Math.min(100, Math.max(0, x)), off: x < -0.01 ? "‹" : x > 100.01 ? "›" : "" };
}

export default function Ruler({ tile }: { tile: TileData }) {
  const { price, stop, zone, cost } = tile;
  if (!stop) return <p className="ruler-none">Chưa có mức cắt lỗ</p>;
  const range = zone && zone.length > 1 ? [Math.min(...zone), Math.max(...zone)] : null;
  const words = [
    price != null && `giá ${vnd(price)}`,
    `cắt lỗ ${vnd(stop)}`,
    range && `vùng mua ${vnd(range[0])}–${vnd(range[1])}`,
    cost != null && `giá vốn ${vnd(cost)}`,
  ].filter(Boolean).join(", ");
  const point = (name: string, v: number) => {
    const p = place(v, stop);
    const side = p.off && (p.off === "›" ? " off right" : " off left");
    return <span className={`ruler-${name}${side}`} style={{ left: `${p.x}%` }}>{p.off}</span>;
  };
  let band = null;
  if (range) {
    const [a, b] = range.map((v) => place(v, stop));
    // a zone wholly off the scale keeps a sliver at its edge
    const width = Math.max(b.x - a.x, 2);
    const mid = Math.min(80, Math.max(36, (a.x + b.x) / 2));
    const text = `${vnd(range[0])}–${vnd(range[1])}`;
    band = (
      <>
        <span className="ruler-zone" style={{ left: `${Math.min(a.x, 100 - width)}%`, width: `${width}%` }}>
          {a.off === b.off ? a.off : ""}
        </span>
        <span className="ruler-zone-text" style={{
          // never over the stop's label at the left edge: clear of its end by half this one's width
          "--mid": `${mid}%`, "--clear": `calc(${vnd(stop).length + text.length / 2}ch + 8px)`,
        } as CSSProperties}>{text}</span>
      </>
    );
  }
  return (
    <div className="ruler" role="img" aria-label={words[0].toUpperCase() + words.slice(1)}>
      <span className="ruler-under" style={{ width: `${rulerX(stop, stop)}%` }} />
      <span className="ruler-axis" />
      {band}
      {cost != null && point("cost", cost)}
      <span className="ruler-stop" style={{ left: `${rulerX(stop, stop)}%` }} />
      <span className="ruler-stop-text">{vnd(stop)}</span>
      {price != null && point(price <= stop ? "price under" : "price", price)}
    </div>
  );
}
