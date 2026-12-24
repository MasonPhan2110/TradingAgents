import { useId, type ReactNode } from "react";

/** The question asked in the page before a command that costs money is sent. */
export default function Confirm({ text, onOk, onLater }: { text: ReactNode; onOk: () => void; onLater: () => void }) {
  const question = useId();
  return (
    <div role="group" aria-label="Xác nhận chạy lệnh" aria-describedby={question}>
      <p id={question}>{text}</p>
      <div className="buttons">
        <button type="button" className="btn primary" onClick={onOk}>Xác nhận chạy</button>
        {/* the focus goes to the choice that spends nothing */}
        <button type="button" className="btn" autoFocus onClick={onLater}>Để sau</button>
      </div>
    </div>
  );
}
