"""`tradingagents settings` commands, run against a temporary store and working directory."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import typer.testing
from typer.testing import CliRunner

from cli.main import app
from tradingagents import settings_store as ss

runner = CliRunner()


@pytest.fixture
def home(tmp_path, monkeypatch):
    d = tmp_path / "home" / ".tradingagents"
    monkeypatch.setattr(ss, "SETTINGS_DIR", str(d))
    monkeypatch.setattr(ss, "STORE_FILE", str(d / "settings.enc"))
    monkeypatch.setattr(ss, "KEY_FILE", str(d / "settings.key"))
    monkeypatch.setattr(ss, "AUDIT_FILE", str(d / "settings-audit.log"))
    monkeypatch.setattr(ss, "_keyring", lambda: None)
    monkeypatch.setattr(ss, "_key_cache", None)

    # An own .env and .env.enterprise, so find_dotenv never reaches the user's files.
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text("", encoding="utf-8")
    (work / ".env.enterprise").write_text("", encoding="utf-8")
    monkeypatch.chdir(work)

    saved_env = dict(os.environ)
    saved_provided = dict(ss._provided)
    for name in ss.SETTINGS:
        os.environ.pop(name, None)
    ss._provided.clear()
    yield d
    os.environ.clear()
    os.environ.update(saved_env)
    ss._provided.clear()
    ss._provided.update(saved_provided)


def invoke(*args):
    return runner.invoke(app, ["settings", *args], env={"COLUMNS": "80"})


def line_for(output, name):
    (line,) = [x for x in output.splitlines() if x.split()[:1] == [name]]
    return line


def audit(home):
    path = home / "settings-audit.log"
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def break_store(home):
    home.mkdir(parents=True, exist_ok=True)
    (home / "settings.enc").write_bytes(b"not a fernet token")


def test_list_prints_every_name_in_group_order(home):
    result = invoke("list")
    assert result.exit_code == 0, result.output
    expected = []
    for group in ss.GROUPS:
        expected.append(group)
        expected += [n for n, s in ss.SETTINGS.items() if s.group == group]
    printed = [x.split()[0] if x.startswith("  ") else x for x in result.output.splitlines()]
    assert printed == expected


def test_list_shows_sources_and_values(home, tmp_path):
    ss.set_value("ANTHROPIC_API_KEY", "sk-ant-stored-secret-9876", "cli")
    (tmp_path / "work" / ".env").write_text("XAI_API_KEY=short-one\n", encoding="utf-8")
    os.environ["XAI_API_KEY"] = "short-one"
    os.environ["OPENAI_API_KEY"] = "sk-proj-abcdefgh1234"
    os.environ["AWS_PROFILE"] = "[red]:smile:[/red] " + "x" * 100

    out = invoke("list").output

    assert line_for(out, "OPENAI_API_KEY").endswith("[Biến môi trường]  ••••1234")
    assert line_for(out, "XAI_API_KEY").endswith("[.env]  ••••")
    assert line_for(out, "ANTHROPIC_API_KEY").endswith("[Đã lưu mã hóa]  ••••9876")
    assert line_for(out, "GROQ_API_KEY").endswith("GROQ_API_KEY  [Chưa đặt]")
    assert line_for(out, "AWS_PROFILE").endswith(os.environ["AWS_PROFILE"])
    for secret in ("sk-proj-abcdefgh", "sk-ant-stored", "short-one"):
        assert secret not in out


def test_list_creates_nothing(home):
    assert invoke("list").exit_code == 0
    assert not home.exists()


def test_list_works_with_unreadable_store(home):
    break_store(home)
    result = invoke("list")
    assert result.exit_code == 0, result.output
    assert "OPENAI_API_KEY" in result.output
    assert sorted(p.name for p in home.iterdir()) == ["settings.enc"]


def test_unset_removes_stored_value(home, tmp_path):
    ss.set_value("OPENAI_API_KEY", "sk-proj-abcdefgh1234", "cli")
    result = invoke("unset", "OPENAI_API_KEY")
    assert result.exit_code == 0, result.output
    assert "Đã xóa OPENAI_API_KEY" in result.output
    assert "vẫn được đặt" not in result.output
    assert ss.stored_names() == set()
    assert [(a["name"], a["action"], a["origin"]) for a in audit(home)][-1] == ("OPENAI_API_KEY", "unset", "cli")
    assert len(audit(home)) == 2
    assert (tmp_path / "work" / ".env").read_bytes() == b""


@pytest.mark.parametrize("source,where", [("env", "biến môi trường"), ("dotenv", "tệp .env")])
def test_unset_says_when_still_set(home, tmp_path, source, where):
    ss.set_value("OPENAI_API_KEY", "stored-value-1111", "cli")
    ss._provided.clear()
    os.environ["OPENAI_API_KEY"] = "other-value-2222"
    env_file = tmp_path / "work" / ".env"
    if source == "dotenv":
        env_file.write_text("OPENAI_API_KEY=other-value-2222\n", encoding="utf-8")
    before = env_file.read_bytes()

    result = invoke("unset", "OPENAI_API_KEY")

    assert result.exit_code == 0, result.output
    assert f"vẫn được đặt bởi {where}" in result.output
    assert "other-value" not in result.output
    assert env_file.read_bytes() == before
    assert ss.stored_names() == set()


def test_unset_name_not_stored(home):
    result = invoke("unset", "OPENAI_API_KEY")
    assert result.exit_code == 0, result.output
    assert "không có gì được lưu" in result.output
    assert not home.exists()


@pytest.mark.parametrize("name", ["NOT_A_SETTING", "openai_api_key"])
def test_unset_unknown_name_refused(home, name):
    result = invoke("unset", name)
    assert result.exit_code == 1
    assert len(result.output.strip().splitlines()) == 1
    assert name in result.output
    assert not home.exists()


def test_unset_unreadable_store_refused(home):
    break_store(home)
    result = invoke("unset", "OPENAI_API_KEY")
    assert result.exit_code == 1
    assert result.output.strip() == ss.unreadable_message()
    assert (home / "settings.enc").read_bytes() == b"not a fernet token"
    assert audit(home) == []


@pytest.mark.parametrize("error", [OSError("disk full"), RuntimeError("Kho đang bận.")])
def test_unset_write_failure_refused(home, monkeypatch, error):
    ss.set_value("OPENAI_API_KEY", "sk-proj-abcdefgh1234", "cli")

    def fail(values):
        raise error

    monkeypatch.setattr(ss, "_write_store", fail)
    result = invoke("unset", "OPENAI_API_KEY")
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert len(result.output.strip().splitlines()) == 1
    assert "sk-proj" not in result.output
    assert ss.stored_names() == {"OPENAI_API_KEY"}


@pytest.mark.parametrize("value,shown", [("abcdefgh123", "••••"), ("abcdefgh1234", "••••1234")])
def test_list_mask_boundary(home, value, shown):
    os.environ["TELEGRAM_BOT_TOKEN"] = value
    out = invoke("list").output
    assert line_for(out, "TELEGRAM_BOT_TOKEN").endswith(f"]  {shown}")
    assert value not in out


def test_unset_name_not_stored_leaves_existing_store(home):
    ss.set_value("ANTHROPIC_API_KEY", "sk-ant-stored-secret-9876", "cli")
    store = (home / "settings.enc").read_bytes()
    log = (home / "settings-audit.log").read_bytes()
    result = invoke("unset", "OPENAI_API_KEY")
    assert result.exit_code == 0, result.output
    assert "không có gì được lưu" in result.output
    assert (home / "settings.enc").read_bytes() == store
    assert (home / "settings-audit.log").read_bytes() == log


def run_fresh(tmp_path, *args):
    """The real app in a new process, where .env and the store load at import."""
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path / "home"),
        "TRADINGAGENTS_SETTINGS_DIR": str(tmp_path / "home" / ".tradingagents"),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        "PYTHONPATH": str(Path(__file__).resolve().parent.parent),
        "PYTHONUTF8": "1",
        "COLUMNS": "80",
    }
    return subprocess.run(
        [sys.executable, "-c", "from cli.main import app; app()", "settings", *args],
        cwd=tmp_path / "work", env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def test_fresh_process_list_and_unset(home, tmp_path):
    result = run_fresh(tmp_path, "list")
    assert result.returncode == 0, result.stderr
    assert not home.exists()

    ss.set_value("OPENAI_API_KEY", "sk-proj-stored-1111", "cli")
    ss.set_value("ANTHROPIC_API_KEY", "sk-ant-stored-9876", "cli")
    env_file = tmp_path / "work" / ".env"
    env_file.write_text("OPENAI_API_KEY=sk-proj-dotenv-2222\n", encoding="utf-8")

    out = run_fresh(tmp_path, "list").stdout
    assert line_for(out, "OPENAI_API_KEY").endswith("[.env]  ••••2222")
    assert line_for(out, "ANTHROPIC_API_KEY").endswith("[Đã lưu mã hóa]  ••••9876")

    result = run_fresh(tmp_path, "unset", "OPENAI_API_KEY")
    assert result.returncode == 0, result.stderr
    assert "vẫn được đặt bởi tệp .env" in result.stdout

    result = run_fresh(tmp_path, "unset", "ANTHROPIC_API_KEY")
    assert result.returncode == 0, result.stderr
    assert "vẫn được đặt" not in result.stdout
    assert ss.stored_names() == set()
    assert env_file.read_text(encoding="utf-8") == "OPENAI_API_KEY=sk-proj-dotenv-2222\n"


# --- set ----------------------------------------------------------------------

SECRET = "sk-proj-typed-secret-4321"


def invoke_set(name, typed, *extra):
    return runner.invoke(app, ["settings", "set", name, *extra], input=typed, env={"COLUMNS": "80"})


@pytest.mark.parametrize("name,value", [
    ("OPENAI_API_KEY", SECRET),
    ("TRADINGAGENTS_OUTPUT_LANGUAGE", "Vietnamese-typed"),  # not secret, still hidden
])
def test_set_stores_and_audits(home, name, value):
    result = invoke_set(name, f"{value}\n")
    assert result.exit_code == 0, result.output
    assert f"Đã lưu {name}" in result.output
    assert value not in result.output
    assert "ưu tiên" not in result.output
    assert ss._read_store() == {name: value}
    (line,) = audit(home)
    assert (line["name"], line["action"], line["origin"]) == (name, "set", "cli")
    assert value not in (home / "settings-audit.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("extra", [[SECRET], ["--value", SECRET]])
def test_set_takes_no_value_on_the_command_line(home, extra):
    result = invoke_set("OPENAI_API_KEY", "typed-value\n", *extra)
    assert result.exit_code == 2
    assert not home.exists()


def test_set_help_has_no_value_option(home):
    result = invoke("set", "--help")
    assert result.exit_code == 0, result.output
    assert "NAME" in result.output
    assert "--value" not in result.output


@pytest.mark.parametrize("name", ["NOT_A_SETTING", "openai_api_key"])
def test_set_unknown_name_refused_before_prompt(home, name):
    result = invoke_set(name, "typed-value\n")
    assert result.exit_code == 1
    assert len(result.output.strip().splitlines()) == 1
    assert name in result.output
    assert "Giá trị cho" not in result.output
    assert not home.exists()


@pytest.mark.parametrize("name,value", [
    ("OPENAI_API_KEY", ""),
    ("OPENAI_API_KEY", "   "),
    ("TRADINGAGENTS_MAX_DEBATE_ROUNDS", "abc"),
    ("OPENAI_API_KEY", "sk-proj-with\0nul"),
])
def test_set_invalid_value_refused(home, name, value):
    ss.set_value("ANTHROPIC_API_KEY", "sk-ant-stored-secret-9876", "cli")
    store = (home / "settings.enc").read_bytes()
    log = (home / "settings-audit.log").read_bytes()

    result = invoke_set(name, f"{value}\n")

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.output.count("Giá trị cho") == 1  # refused, not asked again
    assert len(result.output.strip().splitlines()) == 2  # the prompt and one message
    if value.strip():
        assert value not in result.output
    assert (home / "settings.enc").read_bytes() == store
    assert (home / "settings-audit.log").read_bytes() == log


class CtrlC(io.BytesIO):
    """Standard input on which the user presses Ctrl-C."""

    def read(self, *args):
        raise KeyboardInterrupt

    read1 = readline = read


@pytest.mark.parametrize("key", ["end-of-input", "ctrl-c"])
def test_set_cancelled_prompt_stores_nothing(home, monkeypatch, key):
    if key == "ctrl-c":
        # CliRunner only takes text as input, so swap the stream it builds from it.
        monkeypatch.setattr(typer.testing, "make_input_stream", lambda *args: CtrlC())
    result = invoke_set("OPENAI_API_KEY", "")
    assert result.exit_code == 1
    assert "Aborted" in result.output
    assert "Đã lưu" not in result.output
    assert not home.exists()


@pytest.mark.parametrize("source,where", [("env", "biến môi trường"), ("dotenv", "tệp .env")])
def test_set_says_what_takes_precedence(home, tmp_path, source, where):
    os.environ["OPENAI_API_KEY"] = "other-value-2222"
    env_file = tmp_path / "work" / ".env"
    if source == "dotenv":
        env_file.write_text("OPENAI_API_KEY=other-value-2222\n", encoding="utf-8")
    before = env_file.read_bytes()

    result = invoke_set("OPENAI_API_KEY", f"{SECRET}\n")

    assert result.exit_code == 0, result.output
    assert f"bởi {where}, được ưu tiên" in result.output
    assert f"chưa có hiệu lực cho đến khi gỡ khỏi {where}" in result.output
    assert SECRET not in result.output and "other-value" not in result.output
    assert ss._read_store() == {"OPENAI_API_KEY": SECRET}
    assert os.environ["OPENAI_API_KEY"] == "other-value-2222"
    assert env_file.read_bytes() == before


def test_set_unreadable_store_refused(home):
    break_store(home)
    result = invoke_set("OPENAI_API_KEY", f"{SECRET}\n")
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.output.strip().splitlines()[-1] == ss.unreadable_message()
    assert SECRET not in result.output
    assert (home / "settings.enc").read_bytes() == b"not a fernet token"
    assert audit(home) == []


@pytest.mark.parametrize("error", [OSError("disk full"), RuntimeError("Kho đang bận.")])
def test_set_write_failure_refused(home, monkeypatch, error):
    def fail(values):
        raise error

    monkeypatch.setattr(ss, "_write_store", fail)
    result = invoke_set("OPENAI_API_KEY", f"{SECRET}\n")
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert len(result.output.strip().splitlines()) == 2
    assert SECRET not in result.output
    assert audit(home) == []


@pytest.mark.parametrize("error,message", [
    (OSError("disk full"), "Không ghi được kho cài đặt"),
    (RuntimeError("Kho đang bận."), "Kho đang bận."),
])
@pytest.mark.parametrize("command", ["set", "unset"])
def test_write_failure_shows_the_store_message(home, monkeypatch, command, error, message):
    ss.set_value("OPENAI_API_KEY", "stored-value-1111", "cli")

    def fail(values):
        raise error

    monkeypatch.setattr(ss, "_write_store", fail)
    result = runner.invoke(app, ["settings", command, "OPENAI_API_KEY"], input=f"{SECRET}\n")

    assert result.exit_code == 1
    assert result.output.strip().splitlines()[-1].startswith(message)
    assert SECRET not in result.output and "stored-value" not in result.output
    assert ss._read_store() == {"OPENAI_API_KEY": "stored-value-1111"}
    assert len(audit(home)) == 1


def test_set_has_only_the_name_parameter():
    command = typer.main.get_command(app).commands["settings"].commands["set"]
    assert [p.name for p in command.params] == ["name"]


def run_in_terminal(tmp_path, keys, *args):
    """The real app on a pseudo-terminal; types `keys` at the prompt. Returns (exit code, screen)."""
    import pty
    import select
    import time

    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path / "home"),
        "TRADINGAGENTS_SETTINGS_DIR": str(tmp_path / "home" / ".tradingagents"),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        "PYTHONPATH": str(Path(__file__).resolve().parent.parent),
        "PYTHONUTF8": "1",
    }
    argv = [sys.executable, "-c", "from cli.main import app; app()", "settings", *args]
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(tmp_path / "work")
        os.execve(sys.executable, argv, env)
    # The whole prompt: import warnings on the same terminal also contain ": ".
    prompt = f"Giá trị cho {args[-1]}: ".encode()
    screen, typed, deadline = b"", False, time.monotonic() + 400
    try:
        while time.monotonic() < deadline:
            if select.select([fd], [], [], 0.2)[0]:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:  # the child closed the terminal
                    break
                if not chunk:
                    break
                screen += chunk
            # getpass turns echo off before it writes the prompt.
            if not typed and prompt in screen:
                os.write(fd, keys)
                typed = True
        else:
            os.kill(pid, 9)
    finally:
        os.close(fd)
        status = os.waitpid(pid, 0)[1]
    return os.waitstatus_to_exitcode(status), screen.decode("utf-8", "replace")


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX pseudo-terminal")
@pytest.mark.parametrize("name", ["OPENAI_API_KEY", "TRADINGAGENTS_OUTPUT_LANGUAGE"])
def test_set_hides_input_on_a_terminal(home, tmp_path, name):
    code, screen = run_in_terminal(tmp_path, b"typed-on-a-terminal\r", "set", name)
    assert code == 0, screen
    assert f"Đã lưu {name}" in screen
    assert "typed-on-a-terminal" not in screen
    assert ss._read_store() == {name: "typed-on-a-terminal"}


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX pseudo-terminal")
@pytest.mark.parametrize("keys", [b"half-typed\x03", b"\x04"], ids=["ctrl-c", "ctrl-d"])
def test_set_cancelled_on_a_terminal(home, tmp_path, keys):
    code, screen = run_in_terminal(tmp_path, keys, "set", "OPENAI_API_KEY")
    assert code == 1, screen
    # Only what follows the prompt: an import warning before it may hold a traceback of its own.
    assert "Traceback" not in screen.split("Giá trị cho OPENAI_API_KEY: ")[1]
    assert "half-typed" not in screen
    assert not home.exists()
