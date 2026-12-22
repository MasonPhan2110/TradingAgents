import { useStatus } from "./status";

/** The LLM and host labels from `/api/status`. */
export default function TopbarInfo() {
  const { status } = useStatus();
  const llm = status?.llm;
  const title = llm ? `Mô hình LLM — sâu: ${llm.deep ?? "—"}, nhanh: ${llm.quick ?? "—"}` : "Chưa đọc được cấu hình LLM";
  return (
    <>
      <span className="pill" title={title} aria-label={title}>LLM: {llm?.provider ?? "—"}</span>
      {status?.host && <span className="muted host">{status.host}</span>}
    </>
  );
}
