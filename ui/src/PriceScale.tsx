import type { CSSProperties } from "react";
import { scaleX } from "./accountModel";
import type { AccountRow } from "./api";
import { vnd } from "./format";

/** One listing around its real price; ``assumed`` is a second point, never the centre. */
export default function PriceScale({ row, assumed }: { row: AccountRow; assumed?: number | null }) {
  const { price, stop, zone, cost, ref } = row;
  if (!price) return <p className="scale-none">Không có giá</p>;
  const words = [
    `giá ${vnd(price)}`,
    stop != null && `cắt lỗ ${vnd(stop)}`,
    zone && `vùng mua ${vnd(zone[0])}–${vnd(zone[1])}`,
    cost != null && `giá vốn ${vnd(cost)}`,
    ref != null && `tham chiếu ${vnd(ref)}`,
    assumed != null && `giả định ${vnd(assumed)}`,
  ].filter(Boolean).join(", ");
  const at = (v: number) => scaleX(v, price);
  const point = (name: string, v: number) => {
    const p = at(v);
    const side = p.off && (p.off === "›" ? " off right" : " off left");
    return <span className={`scale-${name}${side}`} style={{ left: `${p.x}%` }}>{p.off}</span>;
  };

  const labels: { name: string; x: number; text: string }[] = [];
  let under = null;
  if (stop != null) {
    const s = at(stop);
    under = (
      <>
        <span className="scale-under" style={{ width: `${s.x}%` }} />
        <span className="scale-stop" style={{ left: `${s.x}%` }} />
      </>
    );
    labels.push({ name: "stop-text", x: s.x, text: `${s.off && `${s.off} `}${vnd(stop)}` });
  }
  let band = null;
  if (zone) {
    const [a, b] = zone.map(at);
    // a zone wholly off the scale keeps a sliver at its edge
    const width = Math.max(b.x - a.x, 2);
    band = <span className="scale-zone" style={{ left: `${Math.min(a.x, 100 - width)}%`, width: `${width}%` }} />;
    // "‹" before the range for its low end, "›" after it for its high end
    const left = a.off === "‹" || b.off === "‹" ? "‹ " : "";
    const right = a.off === "›" || b.off === "›" ? " ›" : "";
    labels.push({ name: "zone-text", x: (a.x + b.x) / 2, text: `${left}${vnd(zone[0])}–${vnd(zone[1])}${right}` });
  }
  labels.sort((a, b) => a.x - b.x);
  const [first, second] = labels;

  const from = ref == null ? null : at(ref).x;
  const here = at(price).x;
  return (
    <div className="scale" role="img" aria-label={words[0].toUpperCase() + words.slice(1)}>
      <span className="scale-real" style={{ left: `${here}%` }} />
      {under}
      {band}
      {cost != null && point("cost", cost)}
      {ref != null && from != null && (
        <span className={`scale-move ${price < ref ? "down" : price > ref ? "up" : "flat"}`}
          style={{ left: `${Math.min(from, here)}%`, width: `${Math.abs(here - from)}%` }} />
      )}
      {ref != null && at(ref).off && point("ref", ref)}
      {point("price", price)}
      {assumed != null && point("assumed", assumed)}
      {first && (
        // the styles keep the two labels in the row and off each other from their places and widths
        <span className="scale-labels" style={{
          "--lx": `${first.x}%`, "--lw": `${first.text.length}ch`,
          "--rx": `${second?.x ?? 0}%`, "--rw": `${second?.text.length ?? 0}ch`,
        } as CSSProperties}>
          <span className={`scale-${first.name} first`}>{first.text}</span>
          {second && <span className={`scale-${second.name} second`}>{second.text}</span>}
        </span>
      )}
    </div>
  );
}
