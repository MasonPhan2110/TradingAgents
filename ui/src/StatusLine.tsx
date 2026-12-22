import { useStatus } from "./status";
import { dayText, priceText, tcbsText, trouble, type Part } from "./statusText";

/** The line above every screen: the day and its phase, the age of the prices, the TCBS sign-in. */
export default function StatusLine() {
  const state = useStatus();
  const { status, lost } = state;
  const day = status && dayText(status);
  const parts: (Part | null)[] = status
    ? [day ? { text: day, warn: false } : null, priceText(status, trouble(state)), tcbsText(status.tcbs)]
    : lost ? [] : [{ text: "Đang tải số liệu", warn: false }];
  return (
    <div className="status-line">
      {parts.map((p, i) => p && (
        <span key={i}>
          <span className={p.warn ? "warn" : undefined}>{p.text}</span>
          {p.link && <> <a href={p.link.href}>{p.link.label}</a></>}
        </span>
      ))}
    </div>
  );
}
