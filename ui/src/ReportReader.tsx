import { useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { flushSync } from "react-dom";
import { getReportContent, getReportFile, getReportFiles, getReportFull, type Report, type ReportFile } from "./api";
import { address, backTo, dayOf, fileTitle, linkedFile, render, reportTitle, type Origin } from "./reportsModel";

/** One report: a ranking folder file by file, anything else as one text with its contents. */
export default function ReportReader({ report, file, origin }: { report: Report; file: string | null; origin: Origin }) {
  const { name, is_dir: folder } = report;
  const byFile = folder && report.type === "ranking";
  const [files, setFiles] = useState<ReportFile[] | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [open, setOpen] = useState(false);
  const article = useRef<HTMLElement>(null);

  // a daily folder is one text, so its list of files matters only to a link into it
  const needsFiles = byFile || (folder && file !== null);
  const linked = files?.find((f) => f.path === file);
  const current = linked ?? (byFile ? files?.[0] : undefined);
  const path = current?.path;

  useEffect(() => {
    if (!needsFiles || files) return;
    let wanted = true;
    setFailed(false);
    getReportFiles(name).then((f) => { if (wanted) setFiles(f); }, () => { if (wanted) setFailed(true); });
    return () => { wanted = false; };
  }, [name, needsFiles, files, attempt]);

  const ready = !needsFiles || files !== null;
  useEffect(() => {
    if (!ready) return;
    // the late answer of the file left behind must not replace the one picked since
    let wanted = true;
    setText(null);
    setFailed(false);
    (path ? getReportFile(name, path) : folder ? getReportFull(name) : getReportContent(name))
      .then((r) => { if (wanted) setText(r.content); }, () => { if (wanted) setFailed(true); });
    return () => { wanted = false; };
  }, [name, folder, path, ready, attempt]);

  const shown = useRef(file);
  useEffect(() => {
    if (shown.current === file) return;
    shown.current = file;
    setOpen(false);
    article.current?.scrollIntoView?.({ block: "start" });
    article.current?.focus({ preventScroll: true });
  }, [file]);

  const to = (f: ReportFile) => address({ ...origin, report: name, file: f.path });
  const { html, toc } = useMemo(() => render(text ?? "", {
    date: report.date,
    linkTo: (href) => {
      const target = folder ? linkedFile(href, files, path) : undefined;
      return target && address({ ...origin, report: name, file: target });
    },
  }), [text, report.date, folder, files, path, origin.filter, origin.from, origin.ranking, name]);

  // the address is the route, so a jump inside the text must not go through the hash
  const jump = (id: string) => {
    flushSync(() => setOpen(false));   // closing the narrow list moves the text up
    const heading = article.current?.querySelector<HTMLElement>(`#${id}`);
    heading?.scrollIntoView?.({ block: "start" });
    heading?.focus({ preventScroll: true });
  };
  const follow = (e: MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    // a model's own "#part" would be read as a route
    if (/^#(?!\/)/.test((e.target as Element).closest("a")?.getAttribute("href") ?? "")) e.preventDefault();
  };

  const at = byFile && current ? files!.indexOf(current) : -1;
  const [previous, next] = at < 0 ? [] : [files![at - 1], files![at + 1]];
  const navName = byFile ? "Các file" : "Mục lục";
  const back = backTo(origin);
  return (
    <>
      <div>
        <a className="btn back" href={back.href}><span aria-hidden="true">‹</span> {back.label}</a>
        <h1 tabIndex={-1}>{reportTitle(report)}</h1>
        <p className="account-sub">{[report.time, dayOf(report)].filter(Boolean).join(", ")}</p>
      </div>
      <div className="doc-luoi">
        {(byFile ? files?.length : toc.length) ? (
          <nav className={open ? "muc-luc mo" : "muc-luc"} aria-label={navName}>
            <button type="button" className="btn ml-nut" aria-expanded={open} onClick={() => setOpen(!open)}>
              {navName}: {current ? fileTitle(current.title) : `${toc.length} mục`}
            </button>
            <div className="ml-ds">
              <h2>{navName}</h2>
              {byFile
                ? files!.map((f, i) => (
                  <div key={f.path}>
                    {f.group && f.group !== files![i - 1]?.group && <div className="muted ml-nhom">{fileTitle(f.group)}</div>}
                    <a className="ml-muc" href={to(f)} aria-current={f === current ? "true" : undefined}>{fileTitle(f.title)}</a>
                  </div>
                ))
                : toc.map((t) => (
                  <button key={t.id} type="button" className={t.level === 2 ? "ml-muc sub" : "ml-muc"} onClick={() => jump(t.id)}>{t.text}</button>
                ))}
            </div>
          </nav>
        ) : null}
        <article ref={article} className="bai" tabIndex={-1}>
          {failed ? (
            <p role="alert">
              {path ? "Không đọc được file này." : "Không đọc được báo cáo này."}{" "}
              <button type="button" className="btn" onClick={() => setAttempt(attempt + 1)}>Thử lại</button>
            </p>
          ) : !ready || text === null ? <p>Đang tải…</p>
            : <div onClick={follow} dangerouslySetInnerHTML={{ __html: html }} />}
          {(previous || next) && (
            <div className="bai-nav">
              {previous && <a className="btn" href={to(previous)}>Trước: {fileTitle(previous.title)}</a>}
              {next && <a className="btn next" href={to(next)}>Tiếp: {fileTitle(next.title)}</a>}
            </div>
          )}
        </article>
      </div>
    </>
  );
}
