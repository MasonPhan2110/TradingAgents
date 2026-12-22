import { useEffect, useId, useRef, useState } from "react";
import { getSettings, type Setting, type SettingGroup, type SettingSource } from "./api";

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
  const { name, description, secret, source, is_set, value } = setting;
  return (
    <li className="settings-row">
      <div className="settings-text">
        <div>{description}</div>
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
        {(source === "env" || source === "dotenv") && (
          <div className="muted">
            Chỉ đọc. Muốn sửa ở đây, hãy {source === "dotenv" ? "xóa dòng của cài đặt này khỏi file .env" : "xóa biến môi trường này"} rồi khởi động lại <code>tradingagents ui</code>.
          </div>
        )}
      </div>
      {/* always mounted: a live region added together with its text is often not read */}
      <div className="settings-status" role="status" />
    </li>
  );
}
