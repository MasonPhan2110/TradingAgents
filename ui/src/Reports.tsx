import { useEffect, useRef, useState } from "react";
import { marked } from "marked";
import {
  getReports, getReportContent, getReportTree, getReportFile, getReportFull,
  type Report, type TreeNode,
} from "./api";
import { useHashParams } from "./hashParams";
import { useStatus } from "./status";

const FILTERS = ["all", "morning", "evening", "ranking", "research"] as const;
type Filter = (typeof FILTERS)[number];
type ListState = "loading" | "failed" | "loaded";
const NO_ROWS: Record<ListState, string> = { loading: "Đang tải…", failed: "Không đọc được danh sách báo cáo.", loaded: "Không có báo cáo." };
const LABELS: Record<string, string> = { all: "Tất cả", morning: "Morning", evening: "Evening", ranking: "Ranking", research: "Research" };
const badge = (type: string) => <span className={`report-badge report-badge-${type}`}>{type}</span>;

// Scrolls the list to its selected row. Instant, and the page itself stays where it was.
function revealSelectedReport() {
  const row = document.querySelector(".control-reports .report-item-active");
  if (!row?.scrollIntoView) return;
  const { scrollX, scrollY } = window;
  row.scrollIntoView({ block: "nearest" });
  if (window.scrollX !== scrollX || window.scrollY !== scrollY) window.scrollTo(scrollX, scrollY);
}

function FileTree({ nodes, onSelect }: { nodes: TreeNode[]; onSelect?: (path: string) => void }) {
  return (
    <ul className="report-tree">
      {nodes.map((node) =>
        node.type === "dir" ? (
          <li key={node.path} className="tree-folder">
            <details open>
              <summary>{node.name}</summary>
              {node.children && <FileTree nodes={node.children} onSelect={onSelect} />}
            </details>
          </li>
        ) : (
          <li key={node.path} className="tree-file" onClick={() => onSelect?.(node.path)}>
            {node.name}
          </li>
        )
      )}
    </ul>
  );
}

export function ReportsView({ reports, reportContent, reportTree, onSelectReport, onSelectFile, onViewFull, onFilter, filter = "all", selected = null, listState = "loaded" }: {
  reports: Report[];
  reportContent?: string;
  reportTree?: TreeNode[];
  onSelectReport?: (filename: string) => void;
  onSelectFile?: (path: string) => void;
  onViewFull?: () => void;
  onFilter?: (f: Filter) => void;
  filter?: Filter;
  selected?: string | null;
  listState?: ListState;
}) {
  const filtered = filter === "all" ? reports : reports.filter((r) => r.type === filter);
  const html = reportContent ? marked.parse(reportContent, { async: false }) as string : "";
  const contentRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = contentRef.current;
    if (!el) return;
    const handler = (e: MouseEvent) => {
      const a = (e.target as HTMLElement).closest("a");
      if (!a) return;
      const href = a.getAttribute("href");
      if (!href || href.startsWith("http") || href.startsWith("#")) return;
      e.preventDefault();
      onSelectFile?.(href);
    };
    el.addEventListener("click", handler);
    return () => el.removeEventListener("click", handler);
  });

  return (
    <div className="control-main">
      {reportTree && (
        <div className="control-tree-sidebar">
          <button className="chip chip-full" onClick={onViewFull}>Xem tất cả</button>
          <FileTree nodes={reportTree} onSelect={onSelectFile} />
        </div>
      )}
      <div className="control-content">
        {html ? (
          <div ref={contentRef} className="markdown-body" dangerouslySetInnerHTML={{ __html: html }} />
        ) : (
          <div className="muted" style={{ textAlign: "center", padding: 40 }}>Chọn một báo cáo để đọc.</div>
        )}
      </div>

      <section className="control-reports" aria-label="Danh sách báo cáo">
        <div className="reports-filters">
          {FILTERS.map((f) => (
            <button key={f} className={`chip ${filter === f ? "chip-active" : ""}`} onClick={() => onFilter?.(f)}>
              {LABELS[f]}
            </button>
          ))}
        </div>
        <div className="reports-list">
          {filtered.length === 0 && <div className="muted">{NO_ROWS[listState]}</div>}
          {filtered.map((r) => (
            <div key={r.name} className={`report-item${r.name === selected ? " report-item-active" : ""}`}
              aria-current={r.name === selected ? "true" : undefined} onClick={() => onSelectReport?.(r.name)}>
              <div className="report-item-head">{badge(r.type)}<span className="report-item-date">{r.date}</span></div>
              <div className="report-item-name">{r.ticker ?? r.basket ?? r.name}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export default function Reports() {
  const [reports, setReports] = useState<Report[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [content, setContent] = useState<string | null>(null);
  const [tree, setTree] = useState<TreeNode[] | undefined>(undefined);
  const [filter, setFilter] = useState<Filter>("all");
  const [listState, setListState] = useState<ListState>("loading");
  const [reveal, setReveal] = useState<{ name: string } | null>(null);
  // a run that ends while the screen is open adds a report
  const newReport = useStatus().status?.run?.report ?? null;
  const { params, query } = useHashParams();
  const linkedReport = params.get("report");
  const linkedFilter = FILTERS.find((f) => f === params.get("filter"));
  const appliedReportQuery = useRef<string | null>(null);

  useEffect(() => {
    if (reveal) revealSelectedReport();
  }, [reveal]);

  const settled = listState !== "loading";

  const loadList = () => {
    getReports()
      .then((r) => { setReports(r); setListState("loaded"); })
      // a failed reload keeps the list already shown
      .catch(() => setListState((s) => (s === "loading" ? "failed" : s)));
  };

  useEffect(loadList, []);

  useEffect(() => {
    if (settled && newReport && !reports.some((r) => r.name === newReport)) loadList();
  }, [newReport, settled]);

  // Keyed on the raw query: a link applies once, and a later one without a filter keeps the current one.
  useEffect(() => {
    if (linkedFilter) setFilter(linkedFilter);
  }, [query, linkedFilter]);

  useEffect(() => {
    if (!settled || appliedReportQuery.current === query) return;
    // a link to a report not listed yet stays pending: the reload after a run may bring it
    if (!linkedReport || !reports.some((r) => r.name === linkedReport)) { appliedReportQuery.current = null; return; }
    appliedReportQuery.current = query;
    setSelected(linkedReport);
    setReveal({ name: linkedReport });
  }, [query, linkedReport, settled, reports]);

  // not on the list itself: a reload must not reset what is being read
  const isDir = reports.find((r) => r.name === selected)?.is_dir;

  useEffect(() => {
    if (!selected) { setContent(null); setTree(undefined); return; }
    setContent(null);
    setTree(undefined);
    // A link can replace a selection that is still loading; the late answer must not win.
    let current = true;
    const show = (r: { content: string }) => { if (current) setContent(r.content); };
    if (isDir) {
      getReportTree(selected).then((t) => { if (current) setTree(t); }).catch(() => {});
      getReportFull(selected).then(show).catch(() => {
        getReportContent(selected).then(show).catch(() => {});
      });
    } else {
      getReportContent(selected).then(show).catch(() => {});
    }
    return () => { current = false; };
  }, [selected, isDir]);

  // the reader's own choice outranks a link still waiting for its report
  const onSelectReport = (name: string) => {
    appliedReportQuery.current = query;
    setSelected(name);
  };

  const onSelectFile = (path: string) => {
    if (!selected) return;
    getReportFile(selected, path).then((r) => setContent(r.content)).catch(() => {});
  };

  const onViewFull = () => {
    if (!selected) return;
    getReportFull(selected).then((r) => setContent(r.content)).catch(() => {});
  };

  return (
    <ReportsView
      reports={reports} reportContent={content ?? undefined} reportTree={tree}
      onSelectReport={onSelectReport} onSelectFile={onSelectFile} onViewFull={onViewFull} onFilter={setFilter} filter={filter} selected={selected} listState={listState}
    />
  );
}
