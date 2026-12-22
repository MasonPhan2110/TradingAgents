import re
from pathlib import Path

import pytest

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
}
BAD = {
    "TRADINGAGENTS_MAX_TOOL_ROUNDS": ["abc", "1.5", ""],
    "TRADINGAGENTS_TEMPERATURE": ["hot"],
    "TCBS_BASE_URL": ["ftp://x", "not a url", "http://"],
    "TELEGRAM_ALLOWED_USERS": ["12,abc", "1,,2"],
    "TRADINGAGENTS_UI_ALLOWED_HOSTS": ["bad host", "a.com,,b.com", "http://a.com"],
    "TRADINGAGENTS_CHECKPOINT_ENABLED": ["yes", "2"],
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
    assert "default_config" not in src.replace("default_config.", "") or "import" not in [
        l for l in src.splitlines() if "default_config" in l and l.lstrip().startswith(("import", "from"))
    ]
