import json
import os
import re
import stat
import subprocess
import sys
import warnings
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from tradingagents import settings_store as ss

ROOT = Path(__file__).resolve().parent.parent


def test_registry_covers_env_example():
    names = set()
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^#?\s*([A-Z][A-Z0-9_]*)=", line)
        if m:
            names.add(m.group(1))
    assert names
    assert names <= set(ss.SETTINGS)


def test_entry_shape():
    for key, s in ss.SETTINGS.items():
        assert s.name == key
        assert s.group in ss.GROUPS
        assert isinstance(s.secret, bool)
        assert s.description.strip()
        assert s.validator is None or callable(s.validator)


def test_secret_flags():
    extra = {"TCBS_TOKEN", "AWS_BEARER_TOKEN_BEDROCK", "TELEGRAM_BOT_TOKEN", "TRADINGAGENTS_CF_ACCESS_AUD"}
    for key, s in ss.SETTINGS.items():
        assert s.secret == (key.endswith("_API_KEY") or key in extra), key
    for key in ("TELEGRAM_ALLOWED_USERS", "TRADINGAGENTS_UI_ALLOWED_HOSTS", "AWS_PROFILE", "TCBS_BASE_URL"):
        assert not ss.SETTINGS[key].secret


GOOD = {
    "TRADINGAGENTS_MAX_TOOL_ROUNDS": ["5"],
    "TRADINGAGENTS_MAX_DEBATE_ROUNDS": ["1"],
    "TRADINGAGENTS_MAX_RISK_ROUNDS": ["2"],
    "TRADINGAGENTS_LLM_MAX_RETRIES": ["6"],
    "TRADINGAGENTS_MAX_TOKENS": ["8192"],
    "TRADINGAGENTS_TEMPERATURE": ["0.0", "1"],
    "TCBS_BASE_URL": ["https://openapi.tcbs.com.vn"],
    "TYPESAFE_BASE_URL": ["http://localhost:8000/x"],
    "OLLAMA_BASE_URL": ["http://host:11434/v1"],
    "TRADINGAGENTS_DOCGRAPH_URL": ["http://127.0.0.1:8088"],
    "TRADINGAGENTS_LLM_BACKEND_URL": ["https://a.b"],
    "TRADINGAGENTS_DEEP_THINK_BACKEND_URL": ["https://a.b"],
    "TRADINGAGENTS_QUICK_THINK_BACKEND_URL": ["https://a.b"],
    "TELEGRAM_ALLOWED_USERS": ["123, 456", "7"],
    "TRADINGAGENTS_UI_ALLOWED_HOSTS": ["a.example.com, b.example.org"],
    "TRADINGAGENTS_CHECKPOINT_ENABLED": ["true", "FALSE", "1", "0"],
    "TRADINGAGENTS_MARKET_STREAM": ["true", "FALSE", "1", "0"],
}
BAD = {
    "TRADINGAGENTS_MAX_TOOL_ROUNDS": ["abc", "1.5", ""],
    "TRADINGAGENTS_TEMPERATURE": ["hot"],
    "TCBS_BASE_URL": ["ftp://x", "not a url", "http://"],
    "TELEGRAM_ALLOWED_USERS": ["12,abc", "1,,2"],
    "TRADINGAGENTS_UI_ALLOWED_HOSTS": ["bad host", "a.com,,b.com", "http://a.com"],
    "TRADINGAGENTS_CHECKPOINT_ENABLED": ["yes", "2"],
    "TRADINGAGENTS_MARKET_STREAM": ["yes", "2"],
}


@pytest.mark.parametrize("name", GOOD)
def test_validators_accept(name):
    for v in GOOD[name]:
        ss.SETTINGS[name].validator(v)


@pytest.mark.parametrize("name", BAD)
def test_validators_reject(name):
    for v in BAD[name]:
        with pytest.raises(ValueError) as e:
            ss.SETTINGS[name].validator(v)
        assert name in str(e.value)


def test_mask_cases():
    assert ss.mask(None) == ""
    assert ss.mask("") == ""
    assert ss.mask("short") == ss.PLACEHOLDER == ss.mask("x" * 11)
    assert ss.mask("sk-abcdefgh1234") == "••••1234"
    assert ss.mask("a" * 12) == "••••aaaa"


@pytest.mark.parametrize("n", [1, 4, 11, 12, 13, 64])
def test_mask_never_leaks(n):
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    values = [
        "".join(alphabet[(i * 7 + n) % len(alphabet)] for i in range(n)),
        ss.PLACEHOLDER[0] * n,
        ("Ứng-dụng-Việt-Nam-ơ-ế-" * 5)[:n],
    ]
    for v in values:
        out = ss.mask(v)
        if len(v) < 12:
            assert out == ss.PLACEHOLDER
            continue
        assert out == ss.PLACEHOLDER + v[-4:]
        body = out[len(ss.PLACEHOLDER):]
        assert body == v[-4:]
        # no 5-char substring of the value survives, except pieces of the placeholder-only value
        if set(v) != set(ss.PLACEHOLDER):
            for i in range(len(v) - 4):
                assert v[i:i + 5] not in out


def test_no_public_plaintext_getter():
    public = [n for n in dir(ss) if not n.startswith("_")]
    assert not [n for n in public if n in ("get", "get_value", "reveal", "read_value")]


def test_settings_dir_resolution(monkeypatch, tmp_path):
    monkeypatch.setenv("TRADINGAGENTS_SETTINGS_DIR", str(tmp_path))
    assert ss._resolve_dir() == str(tmp_path)
    monkeypatch.setenv("TRADINGAGENTS_SETTINGS_DIR", "   ")
    assert ss._resolve_dir().endswith(".tradingagents")
    for attr, fname in (("STORE_FILE", "settings.enc"), ("KEY_FILE", "settings.key"), ("AUDIT_FILE", "settings-audit.log")):
        assert getattr(ss, attr).endswith(fname)


def test_module_imports_no_default_config():
    src = (ROOT / "tradingagents" / "settings_store.py").read_text(encoding="utf-8")
    imports = [ln for ln in src.splitlines() if ln.lstrip().startswith(("import", "from"))]
    assert not [ln for ln in imports if "default_config" in ln]


# --- stream s2: encrypted store ------------------------------------------------

@pytest.fixture
def home(tmp_path, monkeypatch):
    d = tmp_path / "home" / ".tradingagents"
    monkeypatch.setattr(ss, "SETTINGS_DIR", str(d))
    monkeypatch.setattr(ss, "STORE_FILE", str(d / "settings.enc"))
    monkeypatch.setattr(ss, "KEY_FILE", str(d / "settings.key"))
    monkeypatch.setattr(ss, "AUDIT_FILE", str(d / "settings-audit.log"))
    monkeypatch.setattr(ss, "_keyring", lambda: None)
    monkeypatch.setattr(ss, "_key_cache", None)
    for n in ss.SETTINGS:
        monkeypatch.delenv(n, raising=False)
    return d


@pytest.mark.parametrize("name,value", [
    ("TRADINGAGENTS_MAX_TOOL_ROUNDS", "abc"),
    ("TCBS_BASE_URL", "ftp://x"),
    ("TCBS_BASE_URL", "not a url"),
    ("TELEGRAM_ALLOWED_USERS", "12,abc"),
])
def test_invalid_values_refused(home, name, value):
    with pytest.raises(ValueError) as e:
        ss.set_value(name, value, "cli")
    assert name in str(e.value)
    assert not home.exists()
    assert name not in os.environ


def test_valid_values_accepted(home):
    ss.set_value("TRADINGAGENTS_MAX_TOOL_ROUNDS", "5", "cli")
    ss.set_value("TCBS_BASE_URL", "https://openapi.tcbs.com.vn", "cli")
    ss.set_value("TELEGRAM_ALLOWED_USERS", "123, 456", "ui")
    assert ss.stored_names() == {"TRADINGAGENTS_MAX_TOOL_ROUNDS", "TCBS_BASE_URL", "TELEGRAM_ALLOWED_USERS"}


@pytest.mark.parametrize("name", ["PATH", "NOT_A_SETTING"])
def test_unknown_refused(home, name):
    before = os.environ.get(name)
    with pytest.raises(ValueError) as e:
        ss.set_value(name, "secret-val-9876", "cli")
    assert name in str(e.value)
    assert "secret-val-9876" not in str(e.value)
    assert os.environ.get(name) == before
    assert not home.exists()


@pytest.mark.parametrize("value", ["", "   ", "a\nb", "a\rb", "a\0b", "abc\n", "\nabc", "abc\r"])
def test_blank_and_control_refused(home, value):
    with pytest.raises(ValueError):
        ss.set_value("FRED_API_KEY", value, "cli")
    assert not home.exists()


def test_bad_origin_refused(home):
    with pytest.raises(ValueError):
        ss.set_value("FRED_API_KEY", "abcdef1234567890", "web")
    assert not home.exists()


def test_secret_not_in_error(home):
    secret = "sekret-value-xyz-123"
    with pytest.raises(ValueError) as e:
        ss.set_value("TRADINGAGENTS_MAX_TOKENS", secret, "cli")
    assert secret not in str(e.value)
    with pytest.raises(ValueError) as e:
        ss.set_value("FRED_API_KEY", secret + "\nx", "cli")
    assert secret not in str(e.value)


def test_encrypted_modes_and_key_file(home):
    ss.set_value("FRED_API_KEY", "  abcdef1234567890  ", "cli")
    raw = (home / "settings.enc").read_bytes()
    assert b"abcdef1234567890" not in raw and b"FRED_API_KEY" not in raw
    for f in ("settings.enc", "settings.key"):
        assert stat.S_IMODE((home / f).stat().st_mode) == 0o600
    assert os.environ["FRED_API_KEY"] == "abcdef1234567890"
    assert not [p for p in home.iterdir() if p.name.endswith(".tmp")]
    assert ss._read_store() == {"FRED_API_KEY": "abcdef1234567890"}


def test_key_reused_and_replace(home, monkeypatch):
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    key = (home / "settings.key").read_bytes()
    ss.set_value("TCBS_API_KEY", "zzzzzzzzzzzzzzzz", "cli")
    ss.set_value("FRED_API_KEY", "replaced-value-123", "cli")
    assert (home / "settings.key").read_bytes() == key
    monkeypatch.setattr(ss, "_key_cache", None)  # a fresh load
    assert ss._read_store() == {"FRED_API_KEY": "replaced-value-123", "TCBS_API_KEY": "zzzzzzzzzzzzzzzz"}


def test_no_tmp_left_when_replace_fails(home, monkeypatch):
    def boom(*a, **k):
        raise OSError("boom")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    assert not [p for p in home.iterdir() if p.name.endswith(".tmp")]


def test_corrupt_store_raises_internal_error(home):
    home.mkdir(parents=True)
    (home / "settings.enc").write_bytes(b"garbage")
    with pytest.raises(ss.StoreError):
        ss._read_store()


def test_keyring_backend_used_without_key_file(home, monkeypatch):
    class KR:
        data = {}

        def get_password(self, s, u):
            return self.data.get((s, u))

        def set_password(self, s, u, v):
            self.data[(s, u)] = v

    kr = KR()
    monkeypatch.setattr(ss, "_keyring", lambda: kr)
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    assert (ss.KEYRING_SERVICE, ss.KEYRING_USER) in kr.data
    assert not (home / "settings.key").exists()


def test_keyring_call_raising_falls_back_to_key_file(home, monkeypatch):
    class KR:
        def get_password(self, s, u):
            raise RuntimeError("locked")

        def set_password(self, s, u, v):
            raise RuntimeError("locked")

    monkeypatch.setattr(ss, "_keyring", lambda: KR())
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    assert (home / "settings.key").exists()


def test_keyring_fail_backend_unusable(monkeypatch):
    import sys
    import types

    class Keyring:  # name contains "fail"-like marker via module below
        pass
    Keyring.__module__ = "keyring.backends.fail"
    fake = types.ModuleType("keyring")
    fake.get_keyring = lambda: Keyring()
    monkeypatch.setitem(sys.modules, "keyring", fake)
    assert ss._keyring() is None


def test_error_names_setting_for_bad_origin(home):
    with pytest.raises(ValueError) as e:
        ss.set_value("FRED_API_KEY", "abcdef1234567890", "web")
    assert "FRED_API_KEY" in str(e.value)


def test_error_names_setting_for_blank(home):
    with pytest.raises(ValueError) as e:
        ss.set_value("FRED_API_KEY", " ", "cli")
    assert "FRED_API_KEY" in str(e.value)


# --- stream s3: loading, precedence, source, corrupt store ---------------------

@pytest.fixture
def fresh(home, monkeypatch):
    monkeypatch.setattr(ss, "_provided", {})
    return home


def _fresh_load(monkeypatch):
    """Simulate a new process: forget the key and what this process provided."""
    for n in list(ss._provided):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(ss, "_key_cache", None)
    monkeypatch.setattr(ss, "_provided", {})
    return ss.load_into_environ()


def test_round_trip_fresh_load(fresh, monkeypatch):  # AC-9
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    ss.set_value("TCBS_API_KEY", "tcbs-key-1234567", "ui")
    ss.set_value("TRADINGAGENTS_MAX_TOOL_ROUNDS", "7", "cli")
    ss.set_value("FRED_API_KEY", "replaced-value-123", "cli")
    done = _fresh_load(monkeypatch)
    assert done == {"FRED_API_KEY", "TCBS_API_KEY", "TRADINGAGENTS_MAX_TOOL_ROUNDS"}
    assert os.environ["FRED_API_KEY"] == "replaced-value-123"
    assert os.environ["TCBS_API_KEY"] == "tcbs-key-1234567"
    assert os.environ["TRADINGAGENTS_MAX_TOOL_ROUNDS"] == "7"
    assert ss.source("FRED_API_KEY") == "store"


def test_no_store_creates_nothing(fresh):  # AC-14
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert ss.load_into_environ() == set()
    assert not fresh.exists()


def _clean_env(d):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TRADINGAGENTS_")}
    env["TRADINGAGENTS_SETTINGS_DIR"] = str(d)
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.fail.Keyring"
    return env


def test_import_without_store_creates_no_file(tmp_path):  # AC-14
    d = tmp_path / "s"
    r = subprocess.run([sys.executable, "-c", "import tradingagents"], cwd=str(tmp_path),
                       env=_clean_env(d), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert not d.exists()


def test_init_order_store_reaches_default_config(tmp_path):  # AC-14
    d = tmp_path / "s"
    env = _clean_env(d)
    code = (
        "from tradingagents import settings_store as ss\n"
        "ss.set_value('TRADINGAGENTS_MAX_TOOL_ROUNDS','9','cli')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=str(tmp_path), env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(
        [sys.executable, "-c",
         "import tradingagents, os\n"
         "from tradingagents.default_config import DEFAULT_CONFIG as C\n"
         "print(os.environ['TRADINGAGENTS_MAX_TOOL_ROUNDS'], [v for k, v in C.items() if 'tool_round' in k])"],
        cwd=str(tmp_path), env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split()[0] == "9"
    assert "9" in r.stdout.split(" ", 1)[1]


def test_init_calls_load_right_after_dotenv():  # AC-14
    src = (ROOT / "tradingagents" / "__init__.py").read_text(encoding="utf-8")
    assert src.index('load_dotenv(find_dotenv(".env.enterprise"') < src.index("settings_store.load_into_environ()")


def test_load_never_overwrites_and_skips_unknown(fresh, monkeypatch):  # AC-15
    ss.set_value("FRED_API_KEY", "store-value-12345", "cli")
    ss.set_value("TCBS_API_KEY", "store-tcbs-12345", "cli")
    ss.set_value("VNSTOCK_API_KEY", "store-vns-123456", "cli")
    values = ss._read_store()
    values["OLD_REMOVED_NAME"] = "x-value-123456"
    ss._write_store(values)
    for n in ("FRED_API_KEY", "TCBS_API_KEY", "VNSTOCK_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(ss, "_provided", {})
    monkeypatch.setenv("FRED_API_KEY", "real")
    monkeypatch.setenv("TCBS_API_KEY", "   ")
    done = ss.load_into_environ()
    assert done == {"TCBS_API_KEY", "VNSTOCK_API_KEY"}
    assert os.environ["FRED_API_KEY"] == "real"
    assert os.environ["TCBS_API_KEY"] == "store-tcbs-12345"
    assert "OLD_REMOVED_NAME" not in os.environ


def _store_only(monkeypatch):
    ss.set_value("FRED_API_KEY", "store-value", "cli")
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    monkeypatch.setattr(ss, "_provided", {})


def _load_dotenv():
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))


def test_precedence_env_beats_all(fresh, monkeypatch, tmp_path):  # AC-16, AC-17
    _store_only(monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FRED_API_KEY", "env-value")
    ss.load_into_environ()
    assert os.environ["FRED_API_KEY"] == "env-value"
    assert ss.source("FRED_API_KEY") == "env"


def test_precedence_dotenv_beats_store(fresh, monkeypatch, tmp_path):  # AC-16, AC-17
    _store_only(monkeypatch)
    (tmp_path / ".env").write_text("FRED_API_KEY=dotenv-value\n")
    monkeypatch.chdir(tmp_path)
    _load_dotenv()
    ss.load_into_environ()
    assert os.environ["FRED_API_KEY"] == "dotenv-value"
    assert ss.source("FRED_API_KEY") == "dotenv"


def test_precedence_store_only(fresh, monkeypatch, tmp_path):  # AC-16, AC-17
    _store_only(monkeypatch)
    monkeypatch.chdir(tmp_path)
    ss.load_into_environ()
    assert os.environ["FRED_API_KEY"] == "store-value"
    assert ss.source("FRED_API_KEY") == "store"


def test_precedence_blank_dotenv(fresh, monkeypatch, tmp_path):  # AC-16, AC-17
    _store_only(monkeypatch)
    (tmp_path / ".env").write_text("FRED_API_KEY=\n")
    monkeypatch.chdir(tmp_path)
    _load_dotenv()
    ss.load_into_environ()
    assert os.environ["FRED_API_KEY"] == "store-value"
    assert ss.source("FRED_API_KEY") == "store"


def test_source_none_enterprise_unknown(fresh, monkeypatch, tmp_path):  # AC-17
    monkeypatch.chdir(tmp_path)
    assert ss.source("FRED_API_KEY") == "none"
    monkeypatch.setenv("FRED_API_KEY", "  ")
    assert ss.source("FRED_API_KEY") == "none"
    with pytest.raises(ValueError):
        ss.source("PATH")
    (tmp_path / ".env.enterprise").write_text("FRED_API_KEY=ent\n")
    monkeypatch.setenv("FRED_API_KEY", "ent")
    assert ss.source("FRED_API_KEY") == "dotenv"


def test_source_store_lost_when_environ_changed(fresh, monkeypatch, tmp_path):  # AC-17
    monkeypatch.chdir(tmp_path)
    ss.set_value("FRED_API_KEY", "store-value", "cli")
    assert ss.source("FRED_API_KEY") == "store"
    monkeypatch.setenv("FRED_API_KEY", "other")
    assert ss.source("FRED_API_KEY") == "env"


def test_set_value_respects_higher_precedence(fresh, monkeypatch, tmp_path):  # AC-18
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FRED_API_KEY", "env-value")
    ss.set_value("FRED_API_KEY", "store-value", "cli")
    assert os.environ["FRED_API_KEY"] == "env-value"
    assert ss.source("FRED_API_KEY") == "env"
    assert ss._read_store()["FRED_API_KEY"] == "store-value"
    (tmp_path / ".env").write_text("TCBS_API_KEY=dot-value\n")
    monkeypatch.setenv("TCBS_API_KEY", "dot-value")
    ss.set_value("TCBS_API_KEY", "store-tcbs-value", "ui")
    assert os.environ["TCBS_API_KEY"] == "dot-value"
    assert ss.source("TCBS_API_KEY") == "dotenv"
    ss.set_value("VNSTOCK_API_KEY", "vns-value-1234", "cli")
    assert os.environ["VNSTOCK_API_KEY"] == "vns-value-1234" and ss.source("VNSTOCK_API_KEY") == "store"
    ss.set_value("VNSTOCK_API_KEY", "vns-value-5678", "cli")
    assert os.environ["VNSTOCK_API_KEY"] == "vns-value-5678"


@pytest.mark.parametrize("variant", ["random", "truncated", "non_object", "other_key", "bad_values"])
def test_corrupt_store_warns_once(fresh, monkeypatch, variant):  # AC-26, AC-27
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    key = (fresh / "settings.key").read_bytes()
    good = (fresh / "settings.enc").read_bytes()
    if variant == "random":
        data = os.urandom(80)
    elif variant == "truncated":
        data = good[: len(good) // 2]
    elif variant == "non_object":
        data = Fernet(key).encrypt(b"[1, 2, 3]")
    elif variant == "bad_values":
        data = Fernet(key).encrypt(json.dumps({"schema_version": 1, "values": [1]}).encode())
    else:
        data = Fernet(Fernet.generate_key()).encrypt(
            b'{"schema_version":1,"values":{"FRED_API_KEY":"leakme-123456"}}')
    (fresh / "settings.enc").write_bytes(data)
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    monkeypatch.setattr(ss, "_provided", {})
    monkeypatch.setattr(ss, "_key_cache", None)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        assert ss.load_into_environ() == set()
    assert len(w) == 1
    msg = str(w[0].message)
    assert ss.STORE_FILE in msg
    assert "abcdef1234567890" not in msg and "leakme" not in msg
    assert "FRED_API_KEY" not in os.environ
    with pytest.raises(RuntimeError) as e:
        ss.set_value("TCBS_API_KEY", "zzzzzzzzzzzzzzzz", "cli")
    assert ss.STORE_FILE in str(e.value)
    assert (fresh / "settings.enc").read_bytes() == data
    assert "TCBS_API_KEY" not in os.environ


def test_corrupt_store_import_succeeds(tmp_path):  # AC-26
    d = tmp_path / "s"
    d.mkdir()
    (d / "settings.enc").write_bytes(b"not a token")
    r = subprocess.run([sys.executable, "-c", "import tradingagents"], cwd=str(tmp_path),
                       env=_clean_env(d), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stderr.count("settings.enc") == 1


@pytest.mark.parametrize("exc", [PermissionError("denied"), OSError("io")])
def test_unreadable_dir_warns(fresh, monkeypatch, exc):  # AC-28
    fresh.mkdir(parents=True)
    (fresh / "settings.enc").write_bytes(b"x")
    real_open = open

    def fake_open(path, *a, **k):
        if str(path) == ss.STORE_FILE:
            raise exc
        return real_open(path, *a, **k)
    monkeypatch.setattr("builtins.open", fake_open)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        assert ss.load_into_environ() == set()
    assert len(w) == 1 and ss.STORE_FILE in str(w[0].message)


def test_conftest_isolates_settings_dir():  # AC-30
    d = os.environ["TRADINGAGENTS_SETTINGS_DIR"]
    assert d and not d.startswith(os.path.expanduser("~/.tradingagents"))


# --- stream s4: unset and audit log ---------------------------------------------

def _audit_lines(home):
    path = home / "settings-audit.log"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def test_unset_store_source(fresh):  # AC-19
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    assert ss.source("FRED_API_KEY") == "store"
    ss.unset("FRED_API_KEY", "ui")
    assert "FRED_API_KEY" not in os.environ
    assert "FRED_API_KEY" not in ss.stored_names()
    assert ss.source("FRED_API_KEY") == "none"
    assert (fresh / "settings.enc").stat().st_mode & 0o777 == 0o600


def test_unset_keeps_env_and_dotenv(fresh, monkeypatch, tmp_path):  # AC-19
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FRED_API_KEY", "env-value")
    ss.set_value("FRED_API_KEY", "store-value", "cli")
    ss.unset("FRED_API_KEY", "cli")
    assert os.environ["FRED_API_KEY"] == "env-value"
    assert "FRED_API_KEY" not in ss.stored_names()
    (tmp_path / ".env").write_text("TCBS_API_KEY=dot-value\n")
    monkeypatch.setenv("TCBS_API_KEY", "dot-value")
    ss.set_value("TCBS_API_KEY", "store-tcbs-value", "ui")
    ss.unset("TCBS_API_KEY", "ui")
    assert os.environ["TCBS_API_KEY"] == "dot-value"
    assert ss.source("TCBS_API_KEY") == "dotenv"


def test_unset_not_stored_and_refused(fresh):  # AC-19
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    before = (fresh / "settings.enc").read_bytes()
    ss.unset("TCBS_API_KEY", "cli")
    assert (fresh / "settings.enc").read_bytes() == before
    assert _audit_lines(fresh)[-1]["name"] == "TCBS_API_KEY"
    with pytest.raises(ValueError):
        ss.unset("NOT_A_SETTING", "cli")
    with pytest.raises(ValueError):
        ss.unset("FRED_API_KEY", "web")
    assert len(_audit_lines(fresh)) == 2


def test_unset_corrupt_store_raises(fresh):  # AC-27
    (fresh).mkdir(parents=True, exist_ok=True)
    (fresh / "settings.enc").write_bytes(b"garbage")
    with pytest.raises(RuntimeError):
        ss.unset("FRED_API_KEY", "cli")
    assert (fresh / "settings.enc").read_bytes() == b"garbage"
    assert _audit_lines(fresh) == []


def test_audit_one_line_per_call_and_mode(fresh):  # AC-24
    ss.set_value("FRED_API_KEY", "abcdef1234567890", "cli")
    first = (fresh / "settings-audit.log").read_text()
    assert (fresh / "settings-audit.log").stat().st_mode & 0o777 == 0o600
    ss.unset("FRED_API_KEY", "ui")
    text = (fresh / "settings-audit.log").read_text()
    assert text.startswith(first)
    lines = _audit_lines(fresh)
    assert [(x["name"], x["action"], x["origin"]) for x in lines] == [
        ("FRED_API_KEY", "set", "cli"), ("FRED_API_KEY", "unset", "ui")]
    from datetime import datetime
    for x in lines:
        datetime.fromisoformat(x["time"])


def test_refused_calls_write_no_audit(fresh):  # AC-24
    for args in (("NOPE", "x", "cli"), ("FRED_API_KEY", "x", "web"), ("TRADINGAGENTS_MAX_TOOL_ROUNDS", "abc", "cli")):
        with pytest.raises(ValueError):
            ss.set_value(*args)
    assert _audit_lines(fresh) == []


def test_audit_holds_no_value(fresh):  # AC-25
    secret = "123456:SECRET-token-xyz"
    ss.set_value("TELEGRAM_BOT_TOKEN", secret, "ui")
    text = (fresh / "settings-audit.log").read_text()
    for i in range(len(secret) - 4):
        assert secret[i:i + 5] not in text.replace("TELEGRAM_BOT_TOKEN", "")
    assert "TELEGRAM_BOT_TOKEN" in text and "set" in text and "ui" in text


# --- redact (t329) ------------------------------------------------------------

def _clear_secrets(monkeypatch):
    for n, s in ss.SETTINGS.items():
        if s.secret:
            monkeypatch.delenv(n, raising=False)


def test_redact_long_value(monkeypatch):
    _clear_secrets(monkeypatch)
    v = "sk-abcdefghijkl1234"
    monkeypatch.setenv("OPENAI_API_KEY", v)
    out = ss.redact(f"error at https://x/?key={v} end")
    assert out == f"error at https://x/?key={ss.mask(v)} end"
    assert v not in out


def test_redact_length_boundaries(monkeypatch):
    _clear_secrets(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "abcdefgh")
    assert ss.redact("x abcdefgh y") == "x •••• y"
    monkeypatch.setenv("OPENAI_API_KEY", "abcdefg")
    assert ss.redact("x abcdefg y") == "x abcdefg y"


def test_redact_all_occurrences_and_several_keys(monkeypatch):
    _clear_secrets(monkeypatch)
    a, t = "keyAAAAAAAA1111", "tokBBBBBBBB2222"
    monkeypatch.setenv("OPENAI_API_KEY", a)
    monkeypatch.setenv("TCBS_TOKEN", t)
    out = ss.redact(f"{a} {t} {a}")
    assert a not in out and t not in out
    assert out == f"{ss.mask(a)} {ss.mask(t)} {ss.mask(a)}"


def test_redact_ignores_non_secret_and_unregistered(monkeypatch):
    _clear_secrets(monkeypatch)
    monkeypatch.setenv("TCBS_BASE_URL", "https://example.test/base")
    monkeypatch.setenv("TRADINGAGENTS_LLM_PROVIDER", "openrouter-x")
    monkeypatch.setenv("SOME_OTHER_SECRET_VAR", "unregistered-value-123")
    text = "https://example.test/base openrouter-x unregistered-value-123"
    assert ss.redact(text) == text


def test_redact_longer_value_first(monkeypatch):
    _clear_secrets(monkeypatch)
    A, B = "abcdefgh12345678", "abcdefgh"
    monkeypatch.setenv("OPENAI_API_KEY", B)
    monkeypatch.setenv("TCBS_TOKEN", A)
    assert ss.redact(f"v={A}") == f"v={ss.mask(A)}"


def test_redact_reads_environment_at_call_time(monkeypatch):
    _clear_secrets(monkeypatch)
    v = "late-value-123456"
    assert ss.redact(v) == v
    monkeypatch.setenv("OPENAI_API_KEY", v)
    assert ss.redact(v) == ss.mask(v)
    monkeypatch.delenv("OPENAI_API_KEY")
    assert ss.redact(v) == v


def test_redact_strips_whitespace(monkeypatch):
    _clear_secrets(monkeypatch)
    v = "padded-value-1234"
    monkeypatch.setenv("OPENAI_API_KEY", f"  {v}  ")
    assert ss.redact(f"a {v} b") == f"a {ss.mask(v)} b"


def test_redact_empty_and_no_secrets(monkeypatch):
    _clear_secrets(monkeypatch)
    assert ss.redact("") == ""
    assert ss.redact("plain text") == "plain text"
    monkeypatch.setenv("OPENAI_API_KEY", "zzzzzzzzzzzz")
    assert ss.redact("") == ""
    assert ss.redact("plain text") == "plain text"


def test_redact_never_touches_store_or_audit(home, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("store touched")
    for fn in ("_read_store", "_read_store_or_raise", "_load_key", "_write_store", "_audit"):
        monkeypatch.setattr(ss, fn, boom)
    v = "never-touch-12345"
    monkeypatch.setenv("OPENAI_API_KEY", v)
    assert ss.redact(f"x{v}") == f"x{ss.mask(v)}"
    assert ss.redact("weird \x00 ünï \n") == "weird \x00 ünï \n"
    assert not Path(ss.STORE_FILE).exists()
    assert not Path(ss.KEY_FILE).exists()
    assert not Path(ss.AUDIT_FILE).exists()


def test_redact_idempotent(monkeypatch):
    _clear_secrets(monkeypatch)
    v = "idem-value-123456"
    monkeypatch.setenv("OPENAI_API_KEY", v)
    monkeypatch.setenv("TCBS_TOKEN", "short-tok")
    t = f"a {v} b {v} short-tok"
    once = ss.redact(t)
    assert ss.redact(once) == once
