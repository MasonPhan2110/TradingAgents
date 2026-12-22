import { useStatus } from "./status";
import { banners } from "./statusText";

/** What is wrong with the system, above every screen. */
export default function SystemBanners() {
  const state = useStatus();
  return (
    // the live region stays mounted, or its first banner would not be announced
    <div role="status">
      {banners(state).map((b) => (
        <div key={b.id} className="banner-bar">
          <span>{b.text}</span>
          {b.action === "retry" && <button type="button" onClick={() => state.refresh()}>Thử lại</button>}
          {b.action === "tasks" && <a href="#/control?section=run">Xem tác vụ</a>}
        </div>
      ))}
    </div>
  );
}
