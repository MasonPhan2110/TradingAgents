import { useEffect, useState, type MouseEvent, type ReactNode } from "react";
import Account from "./Account";
import Chart from "./Chart";
import Control from "./Control";
import Dashboard from "./Dashboard";
import ErrorBoundary from "./ErrorBoundary";
import { activeHref, NAV } from "./nav";
import Office from "./Office";
import PageSearch from "./PageSearch";
import Replay from "./Replay";
import RunStrip from "./RunStrip";
import { StatusProvider } from "./status";
import StatusLine from "./StatusLine";
import SystemBanners from "./SystemBanners";
import ThemeButton from "./ThemeButton";

const REDIRECTS: Record<string, string> = {
  "#/status": "#/control",
  "#/alerts": "#/",
  "#/reports": "#/control?section=reports",
};

function useHash() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

export default function App() {
  return (
    <StatusProvider>
      <Screens />
    </StatusProvider>
  );
}

function Screens() {
  const raw = useHash();
  const chartMatch = raw.match(/^#\/chart\/([A-Z0-9]+)$/);

  const redirect = REDIRECTS[raw.split("?")[0]];
  if (redirect) {
    window.location.hash = redirect;
    return null;
  }

  const current = activeHref(raw);
  const route = chartMatch ? raw : current.split("?")[0];
  return (
    <Shell current={current} route={route}>
      <ErrorBoundary key={route} fallback={<div className="panel">Có lỗi khi hiển thị trang này. Tải lại trang (F5); nếu vẫn lỗi, xem console.</div>}>
        {chartMatch
          ? <Chart symbol={chartMatch[1]} />
          : route === "#/office" ? <Office />
          : route === "#/account" ? <Account />
          : route === "#/control" ? <Control />
          : route === "#/replay" ? <Replay />
          : <Dashboard />}
      </ErrorBoundary>
    </Shell>
  );
}

/** The frame around every screen: the side rail (a header row and a bottom menu on phones), banners and the status line. */
function Shell({ current, route, children }: { current: string; route: string; children: ReactNode }) {
  // "#main" as a hash would be read as a route, so the skip link only moves the focus.
  const skip = (e: MouseEvent) => {
    e.preventDefault();
    document.getElementById("main")?.focus();
  };

  return (
    <div className="shell">
      <a className="skip-link" href="#main" onClick={skip}>Bỏ qua tới nội dung</a>
      <header className="rail">
        <div className="rail-inner">
          <span className="brand">TradingAgents</span>
          <PageSearch />
          <nav className="nav" aria-label="Các màn">
            {NAV.map((i) => (
              <a key={i.href} href={i.href} className={i.short ? "nav-item" : "nav-item wide-only"} aria-label={i.label}
                aria-current={current === i.href ? "page" : undefined}
                // an address that names a part of its screen scrolls there itself
                onClick={() => { if (!i.href.includes("?")) window.scrollTo(0, 0); }}>
                <span className="nav-long">{i.label}</span>
                {i.short && <span className="nav-short">{i.short}</span>}
              </a>
            ))}
          </nav>
          <ThemeButton />
        </div>
      </header>
      <div className="main-col">
        <SystemBanners />
        <RunStrip route={route} />
        <main id="main" className="content" tabIndex={-1}>
          <StatusLine />
          {children}
        </main>
      </div>
    </div>
  );
}
