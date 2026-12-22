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


# ---- PUT /api/settings/{name} ----

LEAK = "sk-SECRET-should-not-leak-123"
HDR = {"X-TradingAgents-Settings": "1"}


def put(c, name="OPENAI_API_KEY", value=LEAK, headers=HDR, **kw):
    if "content" in kw:
        return c.put(f"/api/settings/{name}", headers=headers, **kw)
    return c.put(f"/api/settings/{name}", headers=headers, json={"value": value})


def audit_lines():
    try:
        return open(ss.AUDIT_FILE).read().splitlines()
    except FileNotFoundError:
        return []


def assert_untouched(name="OPENAI_API_KEY"):
    import os
    import pathlib
    assert name not in os.environ and audit_lines() == []
    assert not pathlib.Path(ss.STORE_FILE).exists()


@pytest.fixture
def pub_client(tmp_path):
    verifier = AccessVerifier(TEAM, AUD, lambda: [jwk(KEY, "k1")], lambda: NOW)
    return TestClient(make_app(tmp_path, (PUB,), verifier), base_url="http://127.0.0.1")


def test_public_host_write_refused_even_with_jwt(pub_client):
    h = {**HDR, "Cf-Access-Jwt-Assertion": token(KEY), "Origin": f"https://{PUB}", "Host": PUB}
    r = pub_client.put("/api/settings/OPENAI_API_KEY", headers=h, json={"value": LEAK})
    assert r.status_code == 403 and "127.0.0.1" in r.json()["detail"] and LEAK not in r.text
    assert_untouched()


@pytest.mark.parametrize("extra", [{"Cf-Access-Jwt-Assertion": "x"}, {"Cf-Connecting-IP": "1.2.3.4"}])
def test_loopback_with_cloudflare_headers_refused(client, extra):
    r = put(client, headers={**HDR, **extra})
    assert r.status_code == 403 and "127.0.0.1" in r.json()["detail"]
    assert_untouched()


def test_remote_writes_lets_public_through(tmp_path):
    verifier = AccessVerifier(TEAM, AUD, lambda: [jwk(KEY, "k1")], lambda: NOW)
    (tmp_path / "index.html").write_text("x")
    app = ui_app.create_app({"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}, "VN30",
                            dist=tmp_path, public_hosts=(PUB,), access=verifier, settings_remote_writes=True)
    c = TestClient(app, base_url="http://127.0.0.1")
    jwt = {"Cf-Access-Jwt-Assertion": token(KEY), "Host": PUB}
    assert c.put("/api/settings/OPENAI_API_KEY", headers=jwt, json={"value": LEAK}).status_code == 403  # no header
    r = c.put("/api/settings/OPENAI_API_KEY", headers={**jwt, **HDR}, json={"value": LEAK})
    assert r.status_code == 200 and r.json()["source"] == "store"


@pytest.mark.parametrize("hdrs", [{}, {"X-TradingAgents-Settings": "0"}, {"X-TradingAgents-Settings": "true"},
                                  {"X-TradingAgents-Settings": ""}])
def test_guard_header_required(client, hdrs):
    r = put(client, headers=hdrs)
    assert r.status_code == 403 and LEAK not in r.text
    assert_untouched()


def test_guard_before_name_lookup(client):
    assert put(client, name="FOO_BAR", headers={}).status_code == 403


@pytest.mark.parametrize("origin", ["http://evil.example", "http://127.0.0.1:9999", "null"])
def test_foreign_origin_refused(client, origin):
    r = put(client, headers={**HDR, "Origin": origin, "Host": "127.0.0.1:8700"})
    assert r.status_code == 403
    assert_untouched()


def test_matching_or_missing_origin_passes(client):
    r = put(client, headers={**HDR, "Origin": "http://localhost:8700", "Host": "localhost:8700"})
    assert r.status_code == 200
    assert put(client, value="sk-another-key-123456").status_code == 200


def test_unknown_name_404(client):
    for n in ("FOO_BAR", "openai_api_key"):
        r = put(client, name=n)
        assert r.status_code == 404 and LEAK not in r.text
    assert_untouched()


@pytest.mark.parametrize("kw", [{"content": b"not json"}, {"content": b"[1]"}, {"content": b"{}"},
                                {"content": b'{"value": 5}'}, {"content": b'{"value": null}'}, {"content": b""}])
def test_bad_bodies_400(client, kw):
    r = put(client, **kw)
    assert r.status_code == 400
    assert_untouched()


def test_env_sourced_409(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET_ENV)
    r = put(client)
    assert r.status_code == 409 and "OPENAI_API_KEY" in r.json()["detail"] and ".env" in r.json()["detail"]
    assert LEAK not in r.text and SECRET_ENV not in r.text
    assert audit_lines() == []


def test_dotenv_sourced_409(client, monkeypatch):
    monkeypatch.setattr(ss, "source", lambda n: "dotenv")
    assert put(client).status_code == 409


@pytest.mark.parametrize("name,value", [("TRADINGAGENTS_MAX_DEBATE_ROUNDS", "abc"), ("OLLAMA_BASE_URL", "not a url"),
                                        ("OPENAI_API_KEY", ""), ("OPENAI_API_KEY", "   "),
                                        ("OPENAI_API_KEY", "a\nb")])
def test_invalid_values_400(client, name, value):
    r = put(client, name=name, value=value)
    assert r.status_code == 400 and r.json()["detail"]
    assert audit_lines() == []


def test_success_path(client):
    import json
    import os
    r = put(client, value=f"  {LEAK}  ")
    assert r.status_code == 200
    assert r.json() == {"name": "OPENAI_API_KEY", "source": "store", "is_set": True, "value": "••••-123",
                        "restart_required": False}
    assert LEAK not in r.text
    assert os.environ["OPENAI_API_KEY"] == LEAK
    assert flat(client.get("/api/settings").json())["OPENAI_API_KEY"]["source"] == "store"
    lines = audit_lines()
    assert len(lines) == 1 and LEAK not in lines[0]
    rec = json.loads(lines[0])
    assert (rec["name"], rec["action"], rec["origin"]) == ("OPENAI_API_KEY", "set", "ui")


def test_non_secret_value_full(client):
    assert put(client, name="TRADINGAGENTS_MAX_DEBATE_ROUNDS", value="4").json()["value"] == "4"


def test_runtime_error_503(client, monkeypatch):
    def boom(*_a):
        raise RuntimeError("Kho cài đặt không đọc được.")
    monkeypatch.setattr(ss, "set_value", boom)
    r = put(client)
    assert r.status_code == 503 and r.json()["detail"] == "Kho cài đặt không đọc được."


@pytest.mark.parametrize("name,value,flag", [
    ("TRADINGAGENTS_UI_ALLOWED_HOSTS", "a.example.com", True),
    ("TRADINGAGENTS_CF_ACCESS_TEAM", "myteam", True),
    ("TRADINGAGENTS_CF_ACCESS_AUD", "a" * 20, True),
    ("TRADINGAGENTS_MAX_DEBATE_ROUNDS", "2", False)])
def test_restart_required(client, name, value, flag):
    r = put(client, name=name, value=value)
    assert r.status_code == 200, r.text
    assert r.json()["restart_required"] is flag


def test_no_echo_in_any_outcome(client, monkeypatch, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    outs = [put(client, headers={}), put(client, name="NOPE"), put(client, content=LEAK.encode()),
            put(client, name="OLLAMA_BASE_URL"), put(client)]
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET_ENV)
    outs.append(put(client, name="ANTHROPIC_API_KEY"))

    def boom(*_a):
        raise RuntimeError("hỏng")
    monkeypatch.setattr(ss, "set_value", boom)
    outs.append(put(client, name="GOOGLE_API_KEY"))
    assert [r.status_code for r in outs] == [403, 404, 400, 400, 200, 409, 503]
    for r in outs:
        assert LEAK not in r.text
    assert all(LEAK not in rec.getMessage() and LEAK not in str(rec.args) for rec in caplog.records)


# ---- DELETE /api/settings/{name} ----

def delete(c, name="OPENAI_API_KEY", headers=HDR):
    return c.delete(f"/api/settings/{name}", headers=headers)


def test_delete_guards(client, pub_client):
    assert delete(client, headers={}).status_code == 403
    assert delete(client, headers={**HDR, "Origin": "http://evil.example"}).status_code == 403
    assert delete(pub_client, headers={**HDR, "Host": PUB}).status_code == 403
    assert audit_lines() == []


def test_delete_unknown_404(client):
    assert delete(client, "FOO_BAR").status_code == 404
    assert audit_lines() == []


def test_delete_store_key(client):
    import json
    import os
    put(client)
    r = delete(client)
    assert r.status_code == 200
    assert r.json() == {"name": "OPENAI_API_KEY", "source": "none", "is_set": False, "value": "",
                        "restart_required": False}
    assert "OPENAI_API_KEY" not in os.environ and ss.source("OPENAI_API_KEY") == "none"
    rec = json.loads(audit_lines()[-1])
    assert (rec["action"], rec["origin"]) == ("unset", "ui")


def test_delete_idempotent_with_audit(client):
    import json
    assert delete(client).status_code == 200
    assert delete(client).status_code == 200
    recs = [json.loads(x) for x in audit_lines()]
    assert [(r["action"], r["origin"]) for r in recs] == [("unset", "ui")] * 2


def test_delete_env_key_unchanged(client, monkeypatch):
    import os
    monkeypatch.setenv("OPENAI_API_KEY", SECRET_ENV)
    r = delete(client)
    assert r.status_code == 200 and r.json()["source"] == "env" and r.json()["is_set"] is True
    assert os.environ["OPENAI_API_KEY"] == SECRET_ENV and SECRET_ENV not in r.text


def test_delete_env_key_removes_stored_copy(client, monkeypatch):
    put(client)
    assert ss.source("OPENAI_API_KEY") == "store"
    monkeypatch.setenv("OPENAI_API_KEY", SECRET_ENV)
    r = delete(client)
    assert r.status_code == 200 and r.json()["source"] == "env"
    import os
    assert os.environ["OPENAI_API_KEY"] == SECRET_ENV
    assert "OPENAI_API_KEY" not in ss._read_store()


def test_delete_runtime_error_503(client, monkeypatch):
    def boom(*_a):
        raise RuntimeError("Kho cài đặt không đọc được.")
    monkeypatch.setattr(ss, "unset", boom)
    r = delete(client)
    assert r.status_code == 503 and r.json()["detail"] == "Kho cài đặt không đọc được."


def test_delete_restart_required(client):
    assert delete(client, "TRADINGAGENTS_UI_ALLOWED_HOSTS").json()["restart_required"] is True
    assert delete(client, "TRADINGAGENTS_MAX_DEBATE_ROUNDS").json()["restart_required"] is False
