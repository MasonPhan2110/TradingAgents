"""Only the data layer imports vendor libraries.

Vendor calls belong in dataflows, where failures are raised as VendorError
subclasses; a call made elsewhere can report an outage as a fact about the market.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VENDOR_LIBRARIES = {"yfinance", "websockets"}


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.unit
def test_vendor_libraries_are_imported_only_by_the_data_layer():
    data_layer = ROOT / "tradingagents" / "dataflows"
    offenders = sorted(
        str(path.relative_to(ROOT))
        for package in ("tradingagents", "cli")
        for path in (ROOT / package).rglob("*.py")
        if data_layer not in path.parents and _imports(path) & VENDOR_LIBRARIES
    )
    assert offenders == []


@pytest.mark.unit
@pytest.mark.parametrize("package", ["tradingagents", "cli"])
@pytest.mark.parametrize(
    "statement",
    ["import websockets", "import websockets.sync.client", "from websockets.sync.client import connect"],
)
def test_a_websockets_import_outside_the_data_layer_is_caught(package, statement, tmp_path, monkeypatch):
    for directory in ("tradingagents/dataflows", "cli"):
        (tmp_path / directory).mkdir(parents=True)
    (tmp_path / "tradingagents/dataflows/allowed.py").write_text(statement, encoding="utf-8")
    (tmp_path / package / "offender.py").write_text(f"def f():\n    {statement}\n", encoding="utf-8")
    monkeypatch.setitem(globals(), "ROOT", tmp_path)

    with pytest.raises(AssertionError, match="offender"):
        test_vendor_libraries_are_imported_only_by_the_data_layer()
