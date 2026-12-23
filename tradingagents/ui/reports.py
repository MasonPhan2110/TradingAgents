"""List and read generated reports from final_reports_dir."""
from __future__ import annotations

import re
from pathlib import Path

from tradingagents.screen import BASKETS

_DATE_RE = re.compile(r"_(\d{4}-\d{2}-\d{2})(?:_(\d{2})-(\d{2})-\d{2})?")


def report_type(name: str) -> str:
    if name.startswith("DAILY-") and "-morning_" in name:
        return "morning"
    if name.startswith("DAILY-") and "-evening_" in name:
        return "evening"
    return "ranking" if name.split("_")[0] in BASKETS else "research"


def list_reports(config: dict) -> list[dict]:
    """Dated reports, newest first: one per ``.md`` file or folder with an ``_index.md``."""
    folder = config.get("final_reports_dir")
    if not folder:
        return []
    p = Path(folder).expanduser()
    if not p.is_dir():
        return []
    items = []
    for f in p.iterdir():
        is_dir = f.is_dir()
        if not ((f / "_index.md").exists() if is_dir else f.is_file() and f.suffix == ".md"):
            continue
        m = _DATE_RE.search(f.name)
        if not m:
            continue
        rtype = report_type(f.name)
        daily = rtype in ("morning", "evening")
        prefix = f.name.split("_")[0]
        items.append({
            "name": f.name, "type": rtype, "date": m[1], "time": f"{m[2]}:{m[3]}" if m[2] else None,
            "ticker": prefix if rtype == "research" else None,
            "basket": f.name.split("-")[1] if daily else prefix if rtype == "ranking" else None,
            "is_dir": is_dir,
        })
    items.sort(key=lambda r: (r["date"], r["time"] or "", r["name"]), reverse=True)
    return items


def _check_name(name: str) -> None:
    if ".." in name or "/" in name:
        raise ValueError(f"invalid name: {name}")


def read_report_file(config: dict, name: str, path: str) -> str:
    _check_name(name)
    if ".." in path:
        raise ValueError(f"invalid path: {path}")
    folder = config.get("final_reports_dir")
    if not folder:
        raise FileNotFoundError(name)
    root = (Path(folder).expanduser() / name).resolve()
    if not (inside := _inside(root, path)):
        raise FileNotFoundError(path)
    return (root / inside).read_text(encoding="utf-8")


_LINK_RE = re.compile(r"^- \[([^\]]+)\]\(([^)]+)\)\s*$")


def _inside(root: Path, link: str) -> str | None:
    """``link`` as a path within ``root`` when it is a relative link to a markdown file that stays there."""
    target = (root / link).resolve()
    if Path(link).is_absolute() or target.suffix != ".md":
        return None
    return target.relative_to(root).as_posix() if target.is_relative_to(root) and target.is_file() else None


def _heading(line: str) -> str:
    return re.sub(r"^[IVXL]+\.\s+", "", line[3:].strip())


def report_files(config: dict, name: str) -> list[dict]:
    """The folder's markdown files in the order ``_index.md`` links them, then the unlinked ones.
    Nothing that resolves outside the folder is listed."""
    _check_name(name)
    folder = config.get("final_reports_dir")
    if not folder:
        raise FileNotFoundError(name)
    root = (Path(folder).expanduser() / name).resolve()
    index = root / "_index.md"
    if not index.is_file():
        raise FileNotFoundError(name)
    files: dict[str, dict] = {}

    def add(link: str, title: str, group: str) -> None:
        if (path := _inside(root, link)) and path != "_index.md":
            files.setdefault(path, {"path": path, "title": title, "group": group})

    group = ""
    for line in index.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            group = _heading(line)
        elif m := _LINK_RE.match(line):
            add(m[2], m[1], group)
    for path in sorted(root.rglob("*.md")):
        add(path.relative_to(root).as_posix(), path.stem, "")
    return list(files.values())


def read_report_full(config: dict, name: str) -> str:
    """``_index.md`` with each link replaced by its file, then the unlinked files. Only what
    ``report_files`` lists is read; the index's own text stays, as short sections are written inline."""
    files = {f["path"]: f for f in report_files(config, name)}
    root = (Path(config["final_reports_dir"]).expanduser() / name).resolve()

    def section(f: dict) -> str:
        return f"### {f['title']}\n\n{(root / f['path']).read_text(encoding='utf-8').rstrip()}\n"

    lines: list[str] = []
    for line in (root / "_index.md").read_text(encoding="utf-8").splitlines():
        m = _LINK_RE.match(line)
        if m and m[2].endswith(".md") and "://" not in m[2] and not Path(m[2]).is_absolute():
            if f := files.pop(_inside(root, m[2]), None):
                lines.append(section(f))
        else:
            lines.append(line)
    lines += [section(f) for f in files.values()]
    return "\n".join(lines).rstrip()


def read_report(config: dict, filename: str) -> str:
    if ".." in filename:
        raise ValueError(f"invalid filename: {filename}")
    folder = config.get("final_reports_dir")
    if not folder:
        raise FileNotFoundError(filename)
    p = Path(folder).expanduser() / filename
    if p.is_dir():
        return (p / "_index.md").read_text(encoding="utf-8")
    if "/" in filename:
        raise ValueError(f"invalid filename: {filename}")
    return p.read_text(encoding="utf-8")
