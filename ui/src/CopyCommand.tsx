import { useEffect, useRef, useState } from "react";

/** A terminal command with a button to copy it; without a clipboard the words are selected instead. */
export default function CopyCommand({ command }: { command: string }) {
  const code = useRef<HTMLElement>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const id = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(id);
  }, [copied]);
  const select = () => window.getSelection()?.selectAllChildren(code.current!);
  const copy = () => {
    // a plain-http page on another host has no clipboard
    if (!navigator.clipboard) return select();
    navigator.clipboard.writeText(command).then(() => setCopied(true), select);
  };
  return (
    <div className="command">
      <code ref={code}>{command}</code>
      <button type="button" className="btn" onClick={copy}>{copied ? "Đã chép" : "Chép"}</button>
    </div>
  );
}
