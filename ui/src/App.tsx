import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import Account from "./Account";
import BacktestScreen from "./BacktestScreen";
import Chart from "./Chart";
import ErrorBoundary from "./ErrorBoundary";
import { activeHref, NAV, redirectOf } from "./nav";
import PageSearch from "./PageSearch";
import ReportsScreen from "./ReportsScreen";
import type { Memory } from "./ResultsParts";
import ResultsScreen from "./ResultsScreen";
import RunScreen from "./RunScreen";
import RunStrip from "./RunStrip";
import Settings from "./Settings";
import { StatusProvider } from "./status";
import StatusLine from "./StatusLine";
import SystemBanners from "./SystemBanners";
import ThemeButton from "./ThemeButton";
import TasksScreen from "./TasksScreen";
import Today from "./TodayScreen";
import AlertBar from "./AlertBar";
import { NewsProvider } from "./news";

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
    <NewsProvider>
      <StatusProvider><Screens /></StatusProvider>
    </NewsProvider>
  );
}

function Screens() {
  const raw = useHash();
  const chartMatch = raw.match(/^#\/chart\/([A-Z0-9]+)$/);
  // where a chart's back button leads: the last of these three screens that was open, the results with the detail shown
  const back = useRef({ href: "#/", label: "Hôm nay" });
  const memory = useRef<Memory>(new Map());

  const redirect = redirectOf(raw);
  if (redirect) {
    // replace, so Back does not land on the old address and bounce forward again
    window.location.replace(redirect);
    return null;
  }

  const current = activeHref(raw);
  // the run screen is reached from the tasks screen, so the menu keeps that one lit
  const route = chartMatch ? raw : raw.split("?")[0] === "#/run" ? "#/run" : current.split("?")[0];
  if (!chartMatch && (route === "#/" || route === "#/account" || route === "#/results"))
    back.current = { href: route === "#/results" ? raw : route, label: NAV.find((i) => i.href === route)!.label };
  return (
    <Shell current={current} route={route}>
      {/* one chart screen for every listing, so its code strip keeps the focus */}
      <ErrorBoundary key={chartMatch ? "chart" : route} resetKey={route} fallback={<div className="panel">Có lỗi khi hiển thị trang này. Tải lại trang (F5); nếu vẫn lỗi, xem console.</div>}>
        {chartMatch
          ? <Chart symbol={chartMatch[1]} back={back.current} />
          : route === "#/account" ? <Account />
          : route === "#/control" ? <TasksScreen />
          : route === "#/run" ? <RunScreen />
          : route === "#/reports" ? <ReportsScreen />
          : route === "#/results" ? <ResultsScreen hash={raw} memory={memory.current} />
          : route === "#/replay" ? <BacktestScreen />
          : route === "#/settings" ? <Settings />
          : <Today />}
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
              <a key={i.href} href={i.href} className={i.phone === false ? "nav-item off-phone" : "nav-item"} aria-label={i.label}
                aria-current={current === i.href ? "page" : undefined}
                // an address that names a part of its screen scrolls there itself
                onClick={() => { if (!i.href.includes("?")) window.scrollTo(0, 0); }}>
                <span className="nav-long">{i.label}</span>
                <span className="nav-short">{i.short}</span>
              </a>
            ))}
          </nav>
          <ThemeButton />
        </div>
      </header>
      <div className="main-col">
        <SystemBanners />
        <RunStrip route={route} />
        <AlertBar />
        <main id="main" className="content" tabIndex={-1}>
          <StatusLine />
          {children}
        </main>
      </div>
    </div>
  );
}
