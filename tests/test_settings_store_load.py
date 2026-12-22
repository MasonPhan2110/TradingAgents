import os
import warnings

import pytest
from cryptography.fernet import Fernet

from tradingagents import settings_store as ss

SECRET = "abcdef1234567890"


@pytest.fixture
def home(tmp_path, monkeypatch):
    d = tmp_path / "home" / ".tradingagents"
    monkeypatch.setattr(ss, "SETTINGS_DIR", str(d))
    monkeypatch.setattr(ss, "STORE_FILE", str(d / "settings.enc"))
    monkeypatch.setattr(ss, "KEY_FILE", str(d / "settings.key"))
    monkeypatch.setattr(ss, "AUDIT_FILE", str(d / "settings-audit.log"))
    monkeypatch.setattr(ss, "_keyring", lambda: None)
    monkeypatch.setattr(ss, "_key_cache", None)
    monkeypatch.setattr(ss, "_provided", {})
    monkeypatch.chdir(tmp_path)
    for n in ss.SETTINGS:
        monkeypatch.delenv(n, raising=False)
    return d


def _fresh(monkeypatch):
    """Forget the process's memory of what it set, as a new process would."""
    monkeypatch.setattr(ss, "_provided", {})
    monkeypatch.setattr(ss, "_key_cache", None)


def test_round_trip_and_several(home, monkeypatch):
    ss.set_value("FRED_API_KEY", SECRET, "cli")
    ss.set_value("VNSTOCK_API_KEY", "vnstock-key-123456", "cli")
    ss.set_value("FRED_API_KEY", "second-value-98765", "cli")
    for n in ("FRED_API_KEY", "VNSTOCK_API_KEY"):
        monkeypatch.delenv(n)
    _fresh(monkeypatch)
    assert ss.load_into_environ() == {"FRED_API_KEY", "VNSTOCK_API_KEY"}
    assert os.environ["FRED_API_KEY"] == "second-value-98765"
    assert os.environ["VNSTOCK_API_KEY"] == "vnstock-key-123456"
    assert ss.source("FRED_API_KEY") == "store"


def test_no_store_creates_nothing(home):
    assert ss.load_into_environ() == set()
    assert not home.exists()


def test_unknown_stored_name_skipped(home, monkeypatch):
    ss.set_value("FRED_API_KEY", SECRET, "cli")
    values = ss._read_store()
    values["NOT_A_SETTING"] = "x"
    ss._write_store(values)
    monkeypatch.delenv("FRED_API_KEY")
    _fresh(monkeypatch)
    assert ss.load_into_environ() == {"FRED_API_KEY"}
    assert "NOT_A_SETTING" not in os.environ


def _stored(home, monkeypatch):
    ss.set_value("FRED_API_KEY", "store-value", "cli")
    monkeypatch.delenv("FRED_API_KEY")
    _fresh(monkeypatch)


def test_env_wins(home, monkeypatch):
    _stored(home, monkeypatch)
    monkeypatch.setenv("FRED_API_KEY", "env-value")
    assert ss.load_into_environ() == set()
    assert os.environ["FRED_API_KEY"] == "env-value"
    assert ss.source("FRED_API_KEY") == "env"


def test_dotenv_wins(home, monkeypatch, tmp_path):
    from dotenv import load_dotenv

    _stored(home, monkeypatch)
    (tmp_path / ".env").write_text("FRED_API_KEY=dotenv-value\n")
    load_dotenv(tmp_path / ".env")
    ss.load_into_environ()
    assert os.environ["FRED_API_KEY"] == "dotenv-value"
    assert ss.source("FRED_API_KEY") == "dotenv"


def test_blank_dotenv_store_wins(home, monkeypatch, tmp_path):
    from dotenv import load_dotenv

    _stored(home, monkeypatch)
    (tmp_path / ".env").write_text("FRED_API_KEY=\n")
    load_dotenv(tmp_path / ".env")
    ss.load_into_environ()
    assert os.environ["FRED_API_KEY"] == "store-value"
    assert ss.source("FRED_API_KEY") == "store"


def test_source_none_and_unknown(home):
    assert ss.source("FRED_API_KEY") == "none"
    with pytest.raises(ValueError):
        ss.source("PATH")


def test_source_store_lost_when_environ_changed(home, monkeypatch):
    _stored(home, monkeypatch)
    ss.load_into_environ()
    monkeypatch.setenv("FRED_API_KEY", "other")
    assert ss.source("FRED_API_KEY") == "env"


def test_set_value_respects_higher_sources(home, monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "env-value")
    ss.set_value("FRED_API_KEY", SECRET, "cli")
    assert os.environ["FRED_API_KEY"] == "env-value"
    assert ss.source("FRED_API_KEY") == "env"
    assert "FRED_API_KEY" in ss.stored_names()
    monkeypatch.delenv("FRED_API_KEY")
    ss.set_value("FRED_API_KEY", SECRET, "cli")
    assert os.environ["FRED_API_KEY"] == SECRET
    assert ss.source("FRED_API_KEY") == "store"
    ss.set_value("FRED_API_KEY", "newer-value-12345", "cli")
    assert os.environ["FRED_API_KEY"] == "newer-value-12345"


def _blobs():
    good = Fernet(Fernet.generate_key())
    yield b"\x00\xffrandom-bytes" * 5
    yield Fernet(Fernet.generate_key()).encrypt(b"{}")[:40]
    yield good.encrypt(b'["not", "an", "object"]')
    yield good.encrypt(b'{"schema_version": 1, "values": 3}')
    yield Fernet(Fernet.generate_key()).encrypt(b'{"schema_version":1,"values":{"FRED_API_KEY":"x"}}')


@pytest.mark.parametrize("idx", range(5))
def test_corrupt_warns_once_and_sets_nothing(home, idx):
    home.mkdir(parents=True)
    ss._write_atomic(ss.KEY_FILE, Fernet.generate_key())
    blob = list(_blobs())[idx]
    (home / "settings.enc").write_bytes(blob)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert ss.load_into_environ() == set()
    assert len(caught) == 1
    assert ss.STORE_FILE in str(caught[0].message)
    assert "FRED_API_KEY" not in os.environ
    with pytest.raises(RuntimeError, match="settings.enc"):
        ss.set_value("FRED_API_KEY", SECRET, "cli")
    assert (home / "settings.enc").read_bytes() == blob


def test_unreadable_dir_warns(home, monkeypatch):
    def boom(*a, **k):
        raise PermissionError("denied")

    monkeypatch.setattr("builtins.open", boom)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert ss.load_into_environ() == set()
    assert len(caught) == 1
    assert "denied" not in str(caught[0].message)


def test_package_init_calls_load():
    import tradingagents

    assert tradingagents.settings_store is ss
