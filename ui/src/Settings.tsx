import { useEffect, useId, useRef, useState, type Dispatch, type FormEvent, type SetStateAction } from "react";
import { getSettings, putSetting, type Setting, type SettingGroup, type SettingSource, type SettingWriteResult } from "./api";

const SOURCES: Record<SettingSource, string> = {
  env: "Biến môi trường", dotenv: ".env", store: "Đã lưu mã hóa", none: "Chưa đặt",
};

export default function Settings() {
  const [groups, setGroups] = useState<SettingGroup[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const title = useRef<HTMLHeadingElement>(null);
  const id = useId();

  useEffect(() => {
    let live = true;
    getSettings().then(
      (r) => { if (live) setGroups(r.groups); },
      (e: Error) => { if (live) setError(e.message); },
    );
    return () => { live = false; };
  }, [attempt]);

  const retry = () => {
    title.current?.focus(); // the button is about to disappear
    setError(null);
    setAttempt((n) => n + 1);
  };

  const filled = groups?.filter((g) => g.settings.length > 0);

  return (
    <div className="settings-screen">
      <h1 ref={title} className="office-title" tabIndex={-1}>Cài đặt</h1>
      <div className="banner">Giá trị lưu ở đây được mã hóa trên máy này. Khóa bí mật không bao giờ được gửi đầy đủ về trình duyệt, chỉ hiện dạng che.</div>
      {error !== null ? (
        <>
          <div className="banner bad" role="alert">Không đọc được cài đặt: {error}</div>
          <button type="button" className="settings-retry" onClick={retry}>Thử lại</button>
        </>
      ) : !filled ? (
        <p className="muted" role="status">Đang tải…</p>
      ) : filled.length === 0 ? (
        <p className="muted">Không có cài đặt nào.</p>
      ) : filled.map((g, i) => (
        <section key={g.group} className="panel settings-group" aria-labelledby={`${id}-${i}`}>
          <h2 id={`${id}-${i}`}>{g.group}</h2>
          <ul className="settings-list">
            {g.settings.map((s) => <Row key={s.name} setting={s} />)}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Row({ setting }: { setting: Setting }) {
  const [row, setRow] = useState(setting);
  const { name, description, secret, source, is_set, value } = row;
  // a secret is write-only: its input never starts from what the server sent
  const [draft, setDraft] = useState(secret ? "" : value);
  const { busy, done, failure, send } = useWrite(setRow);
  const id = useId();
  const blocked = busy !== null || draft.trim() === "" || (!secret && draft === value);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (blocked) return;
    const typed = draft;
    if (secret) setDraft(""); // React mirrors the value into the HTML, so drop it before the answer
    const result = await send("Đang lưu…", "Đã lưu giá trị mới.", () => putSetting(name, typed));
    if (result && !secret) setDraft(result.value);
  };

  return (
    <li className="settings-row">
      <div className="settings-text">
        <div id={`${id}-description`}>{description}</div>
        <div className="settings-meta">
          <code>{name}</code>
          <span className={`source-badge source-${source}`}>{SOURCES[source]}</span>
        </div>
      </div>
      <div className="settings-side">
        {is_set && (
          <div>
            <span className="muted">{secret ? "Giá trị (đã che):" : "Giá trị:"}</span>{" "}
            <span className="settings-value">{value}</span>
          </div>
        )}
        {source === "env" || source === "dotenv" ? (
          <div className="muted">
            Chỉ đọc. Muốn sửa ở đây, hãy {source === "dotenv" ? "xóa dòng của cài đặt này khỏi file .env" : "xóa biến môi trường này"} rồi khởi động lại <code>tradingagents ui</code>.
          </div>
        ) : (
          <form className="settings-form" onSubmit={save}>
            {/* no name attribute: a secret must never be able to reach the URL */}
            <input
              type={secret ? "password" : "text"}
              autoComplete="off"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              disabled={busy !== null}
              placeholder={secret && is_set ? "Nhập giá trị mới để thay" : "Nhập giá trị"}
              aria-label={secret ? `Giá trị mới cho ${name}` : `Giá trị của ${name}`}
              aria-describedby={failure === null ? `${id}-description` : `${id}-description ${id}-error`}
            />
            <button type="submit" disabled={blocked} aria-label={`Lưu ${name}`}>Lưu</button>
          </form>
        )}
      </div>
      {/* always mounted: a live region added together with its text is often not read */}
      <div className="settings-status" role="status">
        {busy ?? (done !== null && <span className="settings-done">{done}</span>)}
      </div>
      {failure !== null && <div id={`${id}-error`} className="settings-error banner bad" role="alert">{failure}</div>}
    </li>
  );
}

/** One row's write requests: what is running, what succeeded or failed, and the result merged into the row. */
function useWrite(setRow: Dispatch<SetStateAction<Setting>>) {
  const [busy, setBusy] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const send = async (pending: string, success: string, request: () => Promise<SettingWriteResult>) => {
    setBusy(pending);
    setDone(null);
    setFailure(null);
    try {
      const result = await request();
      // the result has no description or secret field: merge it, do not replace the row
      const { source, is_set, value } = result;
      setRow((row) => ({ ...row, source, is_set, value }));
      setDone(success);
      return result;
    } catch (e) {
      setFailure((e as Error).message);
      return null;
    } finally {
      setBusy(null);
    }
  };

  return { busy, done, failure, send };
}
