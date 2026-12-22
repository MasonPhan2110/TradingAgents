"""cli/env_migration.py: plan, back up, store and rewrite .env."""

import io
import os
import stat
import subprocess
from pathlib import Path

import dotenv.parser
import pytest
from dotenv import dotenv_values

from cli import env_migration as em
from tradingagents import settings_store as ss

posix = pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")

SECRET = "sk-test-openai-1234567890"


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "settings"
    monkeypatch.setattr(ss, "SETTINGS_DIR", str(folder))
    monkeypatch.setattr(ss, "STORE_FILE", str(folder / "settings.enc"))
    monkeypatch.setattr(ss, "KEY_FILE", str(folder / "settings.key"))
    monkeypatch.setattr(ss, "AUDIT_FILE", str(folder / "settings-audit.log"))
    monkeypatch.setattr(ss, "_keyring", lambda: None)
    monkeypatch.setattr(ss, "_key_cache", None)
    monkeypatch.chdir(tmp_path)
    saved_env, saved_provided = dict(os.environ), dict(ss._provided)
    for name in ss.SETTINGS:
        os.environ.pop(name, None)
    ss._provided.clear()
    yield tmp_path
    os.environ.clear()
    os.environ.update(saved_env)
    ss._provided.clear()
    ss._provided.update(saved_provided)


def write_env(home, text):
    path = home / ".env"
    path.write_bytes(text.encode("utf-8"))
    return path


def moves(planned):
    return {m.name: m.value for m in planned.moves}


def stays(planned):
    return {s.name: s.reason for s in planned.stays}


def test_plan_reads_values_as_dotenv_does_and_writes_nothing(home):
    write_env(
        home,
        "export OPENAI_API_KEY='  sk-one  '\n"
        "TCBS_BASE_URL=https://a.example  # note\n"
        "GROQ_API_KEY=old\nGROQ_API_KEY=new\n"
        'XAI_API_KEY=\nMISTRAL_API_KEY="   "\nOTHER=1\n'
        "FRED_API_KEY=${OTHER}-x\n",
    )
    planned = em.plan(str(home / ".env"))
    assert moves(planned) == {
        "OPENAI_API_KEY": "sk-one",
        "GROQ_API_KEY": "new",
        "FRED_API_KEY": "1-x",
        "TCBS_BASE_URL": "https://a.example",
    }
    assert planned.stays == []
    assert sorted(p.name for p in home.iterdir()) == [".env"]
    assert "sk-one" not in repr(planned)


def test_shell_export_and_loaded_values_are_not_what_gets_stored(home):
    write_env(home, "OTHER=file\nOPENAI_API_KEY=from-file\nXAI_API_KEY=${OTHER}\n")
    os.environ["OPENAI_API_KEY"] = "from-shell"
    os.environ["OTHER"] = "from-shell"
    planned = em.plan(str(home / ".env"))
    assert moves(planned) == {"OPENAI_API_KEY": "from-file", "XAI_API_KEY": "file"}
    assert os.environ["OPENAI_API_KEY"] == os.environ["OTHER"] == "from-shell"


def test_names_that_stay(home):
    write_env(
        home,
        "TRADINGAGENTS_MAX_DEBATE_ROUNDS=abc\n"
        'GROQ_API_KEY="line1\nline2"\n'
        "TRADINGAGENTS_DATA_DIR=/data\n"
        "OPENAI_API_KEY=sk-a\n"
        "XAI_API_KEY=${OPENAI_API_KEY}\n"
        "MINE=${XAI_API_KEY:-none}\n"
        "FRED_API_KEY=fred\n"
        "MISTRAL_API_KEY=m\n",
    )
    (home / ".env.enterprise").write_text("FRED_API_KEY=other\nMISTRAL_API_KEY=\n")
    planned = em.plan(str(home / ".env"))
    assert moves(planned) == {"MISTRAL_API_KEY": "m"}
    assert set(stays(planned)) == {
        "TRADINGAGENTS_MAX_DEBATE_ROUNDS",
        "GROQ_API_KEY",
        "TRADINGAGENTS_DATA_DIR",
        "OPENAI_API_KEY",
        "XAI_API_KEY",
        "FRED_API_KEY",
    }
    assert not any("sk-a" in r or "line1" in r for r in stays(planned).values())


def test_apply_moves_rewrites_and_backs_up(home):
    original = (
        "# header\r\n\r\n"
        f"export OPENAI_API_KEY='{SECRET}' # mine\r\n"
        "OTHER=keep\r\nXAI_API_KEY=\r\n\r\n"
        f"OPENAI_API_KEY={SECRET}\r\n"
        "TRADINGAGENTS_LLM_PROVIDER=openai"
    )
    path = write_env(home, original)
    ss.set_value("OPENAI_API_KEY", "sk-stored-before", "cli")
    planned = em.plan(str(path))
    assert [(m.name, m.replaces) for m in planned.moves] == [
        ("OPENAI_API_KEY", True),
        ("TRADINGAGENTS_LLM_PROVIDER", False),
    ]
    result = em.apply(planned)

    assert result.warnings == []
    assert result.backup == str(path) + ".bak"
    assert (home / ".env.bak").read_bytes() == original.encode()
    comment = "# {}: đã chuyển vào kho cài đặt mã hóa."
    assert path.read_bytes().decode("utf-8") == (
        "# header\r\n\r\n"
        f"{comment.format('OPENAI_API_KEY')}\r\n"
        "OTHER=keep\r\nXAI_API_KEY=\r\n\r\n"
        f"{comment.format('OPENAI_API_KEY')}\r\n"
        f"{comment.format('TRADINGAGENTS_LLM_PROVIDER')}"
    )
    assert ss._read_store() == {"OPENAI_API_KEY": SECRET, "TRADINGAGENTS_LLM_PROVIDER": "openai"}
    audit = (home / "settings" / "settings-audit.log").read_text()
    assert audit.count('"origin": "cli"') == 3
    assert SECRET not in audit
    assert set(dotenv_values(path)) == {"OTHER", "XAI_API_KEY"}
    assert em.plan(str(path)).moves == []


def test_secret_left_in_a_preserved_line_is_reported_without_it(home):
    path = write_env(home, f"# old: {SECRET}\nOPENAI_API_KEY={SECRET}\n")
    result = em.apply(em.plan(str(path)))
    assert len(result.warnings) == 1
    assert "Dòng 1" in result.warnings[0] and SECRET not in result.warnings[0]
    assert path.read_text(encoding="utf-8").startswith(f"# old: {SECRET}\n")


def test_existing_backups_and_dangling_links_are_never_overwritten(home):
    path = write_env(home, "OPENAI_API_KEY=a\n")
    (home / ".env.bak").write_text("first")
    if os.name != "nt":
        (home / ".env.bak.1").symlink_to(home / "nowhere")
    else:
        (home / ".env.bak.1").write_text("second")
    result = em.apply(em.plan(str(path)))
    assert result.backup == str(path) + ".bak.2"
    assert (home / ".env.bak").read_text() == "first"
    assert not (home / "nowhere").exists()


@posix
def test_modes_and_symlinked_env(home):
    target = home / "real" / "env"
    target.parent.mkdir()
    target.write_text("OPENAI_API_KEY=a\n")
    target.chmod(0o644)
    link = home / ".env"
    link.symlink_to(target)
    os.makedirs(ss.SETTINGS_DIR)
    old = os.umask(0o277)
    try:
        result = em.apply(em.plan(str(link)))
    finally:
        os.umask(old)
    assert stat.S_IMODE(os.stat(result.backup).st_mode) == 0o600
    assert link.is_symlink()
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert "OPENAI_API_KEY=" not in target.read_text(encoding="utf-8")


def test_storing_failure_leaves_env_and_rerun_completes(home, monkeypatch):
    original = "OPENAI_API_KEY=sk-a\nXAI_API_KEY=xai-b\n"
    path = write_env(home, original)
    real = ss.set_value

    def flaky(name, value, origin):
        if name == "XAI_API_KEY":
            raise OSError("disk full")
        real(name, value, origin)

    monkeypatch.setattr(ss, "set_value", flaky)
    with pytest.raises(em.MigrationError) as e:
        em.apply(em.plan(str(path)))
    assert e.value.backup == str(path) + ".bak"
    assert e.value.backup in str(e.value) and "giữ nguyên" in str(e.value)
    assert "xai-b" not in str(e.value)
    assert path.read_text() == original

    monkeypatch.setattr(ss, "set_value", real)
    em.apply(em.plan(str(path)))
    assert ss._read_store() == {"OPENAI_API_KEY": "sk-a", "XAI_API_KEY": "xai-b"}
    assert "sk-a" not in path.read_text(encoding="utf-8")


def test_backup_failure_changes_nothing(home, monkeypatch):
    path = write_env(home, "OPENAI_API_KEY=a\n")
    planned = em.plan(str(path))

    def fail(fd):
        raise OSError("no space")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(em.MigrationError):
        em.apply(planned)
    assert path.read_text() == "OPENAI_API_KEY=a\n"
    assert sorted(p.name for p in home.iterdir()) == [".env"]


def test_changed_env_is_refused(home):
    path = write_env(home, "OPENAI_API_KEY=a\n")
    planned = em.plan(str(path))
    path.write_text("OPENAI_API_KEY=b\n")
    with pytest.raises(em.MigrationError, match="giữ nguyên"):
        em.apply(planned)
    assert sorted(p.name for p in home.iterdir()) == [".env"]


def test_unreadable_store_and_non_utf8_env_are_refused(home):
    path = write_env(home, "OPENAI_API_KEY=a\n")
    os.makedirs(ss.SETTINGS_DIR)
    with open(ss.STORE_FILE, "wb") as handle:
        handle.write(b"garbage")
    with pytest.raises(em.MigrationError, match="Không đọc được kho cài đặt"):
        em.plan(str(path))
    path.write_bytes(b"OPENAI_API_KEY=\xff\n")
    with pytest.raises(em.MigrationError, match="UTF-8"):
        em.plan(str(path))


def test_env_backups_are_git_ignored():
    names = [".env.bak", ".env.bak.1"]
    root = Path(__file__).resolve().parent.parent
    done = subprocess.run(
        ["git", "check-ignore", "--no-index", *names], cwd=root, capture_output=True, text=True
    )
    assert done.stdout.split() == names


def test_enterprise_reference_to_an_env_line_keeps_the_name(home):
    # AC-18(d): a fresh load reads .env first, so ${BACKUP_KEY} is non-blank there.
    path = write_env(home, "BACKUP_KEY=other\nFRED_API_KEY=fred\n")
    (home / ".env.enterprise").write_text("FRED_API_KEY=${BACKUP_KEY}\n")
    planned = em.plan(str(path))
    assert moves(planned) == {}
    assert "FRED_API_KEY" in stays(planned)


@pytest.mark.parametrize(
    "env, enterprise",
    [
        # refers to a name that itself stays only because of the same rule
        ("XAI_API_KEY=x\nFRED_API_KEY=fred\n", "XAI_API_KEY=y\nFRED_API_KEY=${XAI_API_KEY}\n"),
        # .env wins over the enterprise file's own earlier line, as in a real load
        ("BACKUP_KEY=other\nFRED_API_KEY=fred\n", "BACKUP_KEY=\nFRED_API_KEY=${BACKUP_KEY}\n"),
        # refers to a name that moves, so the default applies afterwards
        ("GROQ_API_KEY=g\nFRED_API_KEY=fred\n", "FRED_API_KEY=${GROQ_API_KEY:-dflt}\n"),
    ],
)
def test_enterprise_reference_is_read_as_after_the_migration(home, env, enterprise):
    path = write_env(home, env)
    (home / ".env.enterprise").write_text(enterprise)
    before = dict(os.environ)
    planned = em.plan(str(path))
    assert ".env.enterprise" in stays(planned)["FRED_API_KEY"]
    assert dict(os.environ) == before


def test_enterprise_reference_to_a_moving_name_reads_blank(home):
    path = write_env(home, "GROQ_API_KEY=g\nFRED_API_KEY=fred\n")
    (home / ".env.enterprise").write_text("FRED_API_KEY=${GROQ_API_KEY}\n")
    assert set(moves(em.plan(str(path)))) == {"GROQ_API_KEY", "FRED_API_KEY"}


def test_names_that_stay_keep_their_lines_and_do_not_stop_the_others(home):
    kept = (
        "TRADINGAGENTS_MAX_DEBATE_ROUNDS=abc\n"
        'GROQ_API_KEY="line1\\nline2"\n'
        "MISTRAL_API_KEY=a\0b\n"
        "TRADINGAGENTS_DATA_DIR=/data\n"
        "OPENAI_API_KEY=sk-kept-1234567890\n"
        "MINE=${OPENAI_API_KEY}\n"
    )
    path = write_env(home, kept + "XAI_API_KEY=x\n")
    planned = em.plan(str(path))
    assert moves(planned) == {"XAI_API_KEY": "x"}
    reasons = stays(planned)
    assert set(reasons) == {
        "TRADINGAGENTS_MAX_DEBATE_ROUNDS",
        "GROQ_API_KEY",
        "MISTRAL_API_KEY",
        "TRADINGAGENTS_DATA_DIR",
        "OPENAI_API_KEY",
    }
    assert all(reasons.values())
    assert not any(v in r for r in reasons.values() for v in ("sk-kept", "line1"))
    em.apply(planned)
    assert path.read_bytes().startswith(kept.encode())
    assert ss._read_store() == {"XAI_API_KEY": "x"}


def test_backup_precedes_storing_and_rewrite_follows_it(home, monkeypatch):
    original = "OPENAI_API_KEY=a\nXAI_API_KEY=b\n"
    path = write_env(home, original)
    (home / ".env.bak").write_text("older")
    real = ss.set_value
    seen = []

    def spy(name, value, origin):
        seen.append(((home / ".env.bak.1").read_text(), path.read_text(), origin))
        real(name, value, origin)

    monkeypatch.setattr(ss, "set_value", spy)
    result = em.apply(em.plan(str(path)))
    assert result.backup == str(path) + ".bak.1"
    assert seen == [(original, original, "cli")] * 2
    assert (home / ".env.bak").read_text() == "older"


def test_rewrite_failure_leaves_env_whole(home, monkeypatch):
    original = "OPENAI_API_KEY=a\n"
    path = write_env(home, original)
    planned = em.plan(str(path))
    real = os.replace

    def fail(src, dst):
        if os.path.basename(dst) == ".env":
            raise OSError("boom")
        real(src, dst)

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(em.MigrationError, match="giữ nguyên") as e:
        em.apply(planned)
    assert e.value.backup == str(path) + ".bak"
    assert path.read_text() == original
    assert not list(home.glob("*.tmp"))
    assert ss._read_store() == {"OPENAI_API_KEY": "a"}


@pytest.fixture
def stripping_parser(monkeypatch):
    """A python-dotenv that drops a byte order mark, as newer versions do."""
    real = dotenv.parser.Reader.__init__

    def init(self, stream):
        real(self, io.StringIO(stream.read().removeprefix("﻿")))

    monkeypatch.setattr(dotenv.parser.Reader, "__init__", init)


@pytest.mark.parametrize("first", [b"# header\n", b""])
def test_byte_order_mark_is_kept(home, stripping_parser, first):
    path = home / ".env"
    path.write_bytes(b"\xef\xbb\xbf" + first + b"OPENAI_API_KEY=sk-a\nOTHER=1\n")
    em.apply(em.plan(str(path)))
    comment = "# OPENAI_API_KEY: đã chuyển vào kho cài đặt mã hóa.\n".encode()
    assert path.read_bytes() == b"\xef\xbb\xbf" + first + comment + b"OTHER=1\n"


def test_byte_order_mark_is_not_doubled_by_the_installed_parser(home):
    path = home / ".env"
    path.write_bytes(b"\xef\xbb\xbf# header\nOPENAI_API_KEY=sk-a\n")
    em.apply(em.plan(str(path)))
    data = path.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf# header\n")
    assert data.count(b"\xef\xbb\xbf") == 1
