"""The ``ui`` command explains both scan beats at startup and in help."""

import socket

import pytest
from typer.testing import CliRunner

pytest.importorskip("fastapi")
uvicorn = pytest.importorskip("uvicorn")

from cli import main  # noqa: E402


def test_ui_help_names_both_beats():
    output = " ".join(CliRunner().invoke(main.app, ["ui", "--help"]).output.split())
    assert "During the session, prices and alerts update about every 5 seconds when the websocket has them" in output
    assert "otherwise every 2 minutes" in output
    assert "the account and fills are read every 2 minutes" in output
    assert "No model is called" in output


def test_ui_start_line_names_both_beats(monkeypatch, tmp_path):
    from tradingagents.ui import app as ui_app, scanloop

    (tmp_path / "index.html").write_text("<html></html>")
    seen = []

    class FakeLoop:
        def __init__(self, *_args):
            pass

        def start(self):
            seen.append("start")

        def stop(self):
            seen.append("stop")

    monkeypatch.setattr(ui_app, "DIST", tmp_path)
    monkeypatch.setattr(scanloop, "ScanLoop", FakeLoop)
    monkeypatch.setattr(socket.socket, "connect_ex", lambda *_args: 1)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: {"results_dir": str(tmp_path), "market_stream": False})
    monkeypatch.setattr(uvicorn, "run", lambda *_args, **_kwargs: seen.append("serve"))

    result = CliRunner().invoke(main.app, ["ui", "--port", "8799", "--no-open"])
    assert result.exit_code == 0, result.exception
    assert seen == ["start", "serve", "stop"]
    output = " ".join(result.output.split())
    assert "Trong phiên, giá và cảnh báo cập nhật khoảng 5 giây một lần khi websocket có số, nếu không thì mỗi 2 phút." in output
    assert "Tài khoản và lệnh khớp đọc mỗi 2 phút. Không gọi model." in output
