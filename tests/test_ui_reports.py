"""Tests for the report viewer backend (list and read final_reports)."""
from __future__ import annotations

import pytest

from tradingagents.ui import reports


def test_list_reports_newest_first(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "DAILY-VN30-morning_2026-11-10_08-00-00.md").write_text("# morning")
    (d / "TCB.VN_2026-11-11_14-00-00.md").write_text("# research")
    config = {"final_reports_dir": str(d)}
    result = reports.list_reports(config)
    assert len(result) == 2
    assert result[0]["name"] == "TCB.VN_2026-11-11_14-00-00.md"
    assert result[0]["type"] == "research"
    assert result[0]["ticker"] == "TCB.VN"
    assert result[1]["type"] == "morning"


def test_report_type():
    assert reports.report_type("DAILY-VN30-morning_2026-11-10_08-00-00.md") == "morning"
    assert reports.report_type("DAILY-VN30-evening_2026-11-10_16-00-00.md") == "evening"
    assert reports.report_type("VN30_2026-11-03_00-02-56.md") == "ranking"
    assert reports.report_type("TCB.VN_2026-11-11_14-00-00.md") == "research"


def test_read_report(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "test.md").write_text("# Hello")
    config = {"final_reports_dir": str(d)}
    assert reports.read_report(config, "test.md") == "# Hello"


def test_report_path_traversal(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    config = {"final_reports_dir": str(d)}
    with pytest.raises(ValueError):
        reports.read_report(config, "../etc/passwd")
    with pytest.raises(ValueError):
        reports.read_report(config, "sub/file.md")


def test_reports_empty_dir(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    config = {"final_reports_dir": str(d)}
    assert reports.list_reports(config) == []


def test_reports_missing_dir():
    config = {"final_reports_dir": "/nonexistent"}
    assert reports.list_reports(config) == []


def test_list_reports_includes_dirs(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "DAILY-VN30-morning_2026-11-10_09-00-00.md").write_text("# old")
    rd = d / "DAILY-VN30-morning_2026-11-12_09-00-00"
    rd.mkdir()
    (rd / "_index.md").write_text("# new")
    result = reports.list_reports({"final_reports_dir": str(d)})
    assert len(result) == 2
    dir_report = next(r for r in result if r["is_dir"])
    assert dir_report["name"] == "DAILY-VN30-morning_2026-11-12_09-00-00"
    file_report = next(r for r in result if not r["is_dir"])
    assert file_report["name"] == "DAILY-VN30-morning_2026-11-10_09-00-00.md"


def test_read_report_file_in_dir(tmp_path):
    d = tmp_path / "final_reports" / "DAILY-VN30-morning_2026-11-12"
    d.mkdir(parents=True)
    (d / "1_holdings").mkdir()
    (d / "1_holdings" / "TCB.md").write_text("TCB content")
    result = reports.read_report_file(
        {"final_reports_dir": str(d.parent)}, "DAILY-VN30-morning_2026-11-12", "1_holdings/TCB.md")
    assert result == "TCB content"


def test_read_report_file_traversal_guard(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    with pytest.raises(ValueError):
        reports.read_report_file({"final_reports_dir": str(d)}, "report", "../../etc/passwd")


def _reports(tmp_path, *names):
    """A final_reports folder: a name ending in .md is a file, any other a folder with an index."""
    d = tmp_path / "final_reports"
    d.mkdir(exist_ok=True)
    for name in names:
        if name.endswith(".md"):
            (d / name).write_text("# r")
        else:
            (d / name).mkdir()
            (d / name / "_index.md").write_text("# r")
    return {"final_reports_dir": str(d)}


def test_each_file_and_folder_is_one_entry(tmp_path):
    daily, ranking = "DAILY-VN30-evening_2026-11-10_16-00-00", "VN30_2026-11-08_09-00-00"
    config = _reports(tmp_path, f"{daily}.md", ranking)
    assert reports.list_reports(config) == [
        {"name": f"{daily}.md", "type": "evening", "date": "2026-11-10", "time": "16:00",
         "ticker": None, "basket": "VN30", "is_dir": False},
        {"name": ranking, "type": "ranking", "date": "2026-11-08", "time": "09:00",
         "ticker": None, "basket": "VN30", "is_dir": True},
    ]


def test_only_known_baskets_are_rankings(tmp_path):
    tickers = ["BTC-USD", "GC=F", "NVDA", "VWCE.DE"]
    config = _reports(tmp_path, "notes.md", *(f"{t}_2026-11-10_09-00-00.md" for t in tickers))
    rows = reports.list_reports(config)
    assert sorted((r["type"], r["ticker"], r["basket"]) for r in rows) == [("research", t, None) for t in tickers]


def test_time_comes_from_the_name_and_orders_the_list(tmp_path):
    config = _reports(tmp_path, "AAA_2026-11-10_09-00-00.md", "VN30_2026-11-10_14-26-12",
                      "ZZZ_2026-11-10.md", "BBB_2026-11-11_08-00-00.md")
    rows = reports.list_reports(config)
    assert [(r["date"], r["time"]) for r in rows] == [
        ("2026-11-11", "08:00"), ("2026-11-10", "14:26"), ("2026-11-10", "09:00"), ("2026-11-10", None)]


def _folder(tmp_path, index, *files):
    root = tmp_path / "final_reports" / "VN30_2026-11-26_14-26-12"
    root.mkdir(parents=True)
    (root / "_index.md").write_text(index)
    for path in files:
        (root / path).parent.mkdir(exist_ok=True)
        (root / path).write_text("x")
    return {"final_reports_dir": str(root.parent)}, root


def test_files_follow_the_index_with_groups(tmp_path):
    index = ("# T\n\n## I. Chief Investment Officer Decision\n\n- [CIO](1_decision/cio.md)\n\n"
             "## IV. Market Context\n\n- [Macro Analyst](5_context/macro.md)\n- [Gone](5_context/gone.md)\n")
    config, root = _folder(tmp_path, index, "5_context/macro.md", "1_decision/cio.md", "extra/loose.md")
    assert reports.report_files(config, root.name) == [
        {"path": "1_decision/cio.md", "title": "CIO", "group": "Chief Investment Officer Decision"},
        {"path": "5_context/macro.md", "title": "Macro Analyst", "group": "Market Context"},
        {"path": "extra/loose.md", "title": "loose", "group": ""},
    ]


def test_files_ignore_links_outside_the_folder(tmp_path):
    outside = tmp_path / "final_reports" / "x.md"
    outside.parent.mkdir()
    outside.write_text("secret")
    index = (f"- [up](../x.md)\n- [abs]({outside})\n- [etc](/etc/x.md)\n- [web](https://example.com/x.md)\n"
             "- [link](link.md)\n- [dir](away/x.md)\n- [text](notes.txt)\n- [self](_index.md)\n")
    config, root = _folder(tmp_path, index, "notes.txt")
    (root / "link.md").symlink_to(outside)
    (root / "away").symlink_to(outside.parent, target_is_directory=True)
    assert reports.report_files(config, root.name) == []


def test_files_of_a_missing_or_bad_name(tmp_path):
    config = _reports(tmp_path, "NVDA_2026-11-10_09-00-00.md")
    with pytest.raises(FileNotFoundError):
        reports.report_files(config, "NVDA_2026-11-10_09-00-00.md")
    with pytest.raises(ValueError):
        reports.report_files(config, "..")


def test_full_follows_the_files_and_keeps_inline_sections(tmp_path):
    index = ("# T\n\n## I. Today\n\n### Summary\ninline text\n\n## II. Account\n\n- [Orders](2/orders.md)\n"
             "- [Gone](2/gone.md)\n- [Paper](2/paper.md)\n")
    config, root = _folder(tmp_path, index, "2/paper.md", "2/orders.md", "extra/loose.md")
    assert reports.read_report_full(config, root.name) == (
        "# T\n\n## I. Today\n\n### Summary\ninline text\n\n## II. Account\n\n"
        "### Orders\n\nx\n\n### Paper\n\nx\n\n### loose\n\nx")


def test_full_never_reads_outside_the_folder(tmp_path):
    outside = tmp_path / "final_reports" / "x.md"
    outside.parent.mkdir()
    outside.write_text("secret")
    index = f"- [up](../x.md)\n- [abs]({outside})\n- [link](link.md)\n- [dir](away/x.md)\n"
    config, root = _folder(tmp_path, index)
    (root / "link.md").symlink_to(outside)
    (root / "away").symlink_to(outside.parent, target_is_directory=True)
    full = reports.read_report_full(config, root.name)
    assert "secret" not in full
    assert full == f"- [abs]({outside})"  # not a relative link: stays as text


def test_full_keeps_links_that_are_not_report_files(tmp_path):
    index = "- [Headline](https://example.com/a)\n- [Page](https://example.com/b.md)\n- [Note](notes.txt)\n"
    config, root = _folder(tmp_path, index)
    assert reports.read_report_full(config, root.name) == index.rstrip()


def test_read_report_file_stays_inside_the_folder(tmp_path):
    outside = tmp_path / "final_reports" / "x.md"
    outside.parent.mkdir()
    outside.write_text("secret")
    config, root = _folder(tmp_path, "# T", "a.md")
    (root / "link.md").symlink_to(outside)
    (root / "away").symlink_to(outside.parent, target_is_directory=True)
    for path in ("link.md", "away/x.md", str(outside), "away"):
        with pytest.raises(FileNotFoundError):
            reports.read_report_file(config, root.name, path)
    assert reports.read_report_file(config, root.name, "a.md") == "x"
    assert reports.read_report_file(config, root.name, "_index.md") == "# T"
