import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tradingagents import default_config as dc  # noqa: E402
from tradingagents import settings_store as ss  # noqa: E402
from tradingagents.ui import app as ui_app  # noqa: E402
from tradingagents.ui.cf_access import AccessVerifier  # noqa: E402

from .test_ui_cf_access import AUD, KEY, NOW, TEAM, jwk, token  # noqa: E402

PUB = "ta.example.com"
SECRET_ENV = "sk-Qz7Kp3Wm8Xv2Lr9Tn1abcd"
SECRET_STORE = "sk-Hy4Bd6Jf0Gc5Ue8Vo9876"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    d = tmp_path / "home" / ".tradingagents"
    monkeypatch.setattr(ss, "SETTINGS_DIR", str(d))
    monkeypatch.setattr(ss, "STORE_FILE", str(d / "settings.enc"))
    monkeypatch.setattr(ss, "KEY_FILE", str(d / "settings.key"))
    monkeypatch.setattr(ss, "AUDIT_FILE", str(d / "settings-audit.log"))
    monkeypatch.setattr(ss, "_keyring", lambda: None)
    monkeypatch.setattr(ss, "_key_cache", None)
    monkeypatch.setattr(ss, "_provided", {})
    for n in ss.SETTINGS:
        monkeypatch.delenv(n, raising=False)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)


def make_app(tmp_path, public=(), access=None):
    (tmp_path / "index.html").write_text("<html>ui</html>")
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    return ui_app.create_app(config, "VN30", loop=None, dist=tmp_path, public_hosts=public, access=access)


@pytest.fixture
def client(tmp_path):
    return TestClient(make_app(tmp_path), base_url="http://127.0.0.1")


def flat(body):
    return {s["name"]: s for g in body["groups"] for s in g["settings"]}


def test_structure_and_order(client):
    body = client.get("/api/settings").json()
    assert [g["group"] for g in body["groups"]] == list(ss.GROUPS)
    names = [s["name"] for g in body["groups"] for s in g["settings"]]
    assert sorted(names) == sorted(ss.SETTINGS) and len(names) == len(set(names))
    for g in body["groups"]:
        assert [s["name"] for s in g["settings"]] == [n for n, st in ss.SETTINGS.items() if st.group == g["group"]]
        for s in g["settings"]:
            assert set(s) == {"name", "description", "secret", "source", "is_set", "value"}
            assert s["source"] == ss.source(s["name"]) and s["is_set"] == (s["source"] != "none")


def test_secret_masked(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-1234567890abcd")
    s = flat(client.get("/api/settings").json())
    assert s["OPENAI_API_KEY"]["value"] == "••••abcd"
    assert s["OPENAI_API_KEY"]["source"] == "env"
    assert s["ANTHROPIC_API_KEY"]["value"] == "" and s["ANTHROPIC_API_KEY"]["source"] == "none"


def test_no_plaintext(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET_ENV)
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET_STORE)
    ss._provided["ANTHROPIC_API_KEY"] = SECRET_STORE
    r = client.get("/api/settings")
    assert flat(r.json())["ANTHROPIC_API_KEY"]["source"] == "store"
    for secret in (SECRET_ENV, SECRET_STORE):
        for i in range(len(secret) - 4):
            assert secret[i:i + 5] not in r.text


def test_non_secret_full(client, monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_MAX_DEBATE_ROUNDS", "3")
    s = flat(client.get("/api/settings").json())
    assert s["TRADINGAGENTS_MAX_DEBATE_ROUNDS"]["value"] == "3"
    assert s["TRADINGAGENTS_MAX_TOOL_ROUNDS"]["value"] == ""


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_is_not_set(client, monkeypatch, blank):
    monkeypatch.setenv("OPENAI_API_KEY", blank)
    s = flat(client.get("/api/settings").json())["OPENAI_API_KEY"]
    assert (s["source"], s["is_set"], s["value"]) == ("none", False, "")


def test_public_host_with_and_without_jwt(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET_ENV)
    verifier = AccessVerifier(TEAM, AUD, lambda: [jwk(KEY, "k1")], lambda: NOW)
    c = TestClient(make_app(tmp_path, (PUB,), verifier), base_url="http://127.0.0.1")
    r = c.get("/api/settings", headers={"Host": PUB, "Cf-Access-Jwt-Assertion": token(KEY)})
    assert r.status_code == 200
    assert flat(r.json())["OPENAI_API_KEY"]["value"] == "••••abcd"
    assert SECRET_ENV not in r.text
    r = c.get("/api/settings", headers={"Host": PUB})
    assert r.status_code == 403 and r.json() == {"error": "cloudflare access required"}


def test_remote_writes_flag_stored(tmp_path):
    assert make_app(tmp_path).state.settings_remote_writes is False
    app = ui_app.create_app({}, "VN30", dist=tmp_path, settings_remote_writes=True)
    assert app.state.settings_remote_writes is True


@pytest.mark.parametrize("raw,expected", [(None, False), ("true", True), ("TRUE", True), ("1", True),
                                          ("yes", False), ("on", False), ("0", False), ("", False)])
def test_remote_writes_env_parsing(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("TRADINGAGENTS_UI_SETTINGS_REMOTE_WRITES", raising=False)
    else:
        monkeypatch.setenv("TRADINGAGENTS_UI_SETTINGS_REMOTE_WRITES", raw)
    assert dc.build_default_config()["ui_settings_remote_writes"] is expected


def test_get_ignores_guard_header_and_origin(client):
    r = client.get("/api/settings", headers={"Origin": "http://evil.example"})
    assert r.status_code == 200 and "groups" in r.json()
