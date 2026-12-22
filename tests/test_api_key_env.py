"""Tests for the canonical provider->env-var mapping and the CLI key-prompt helper."""

from __future__ import annotations

import os
import stat
from unittest.mock import patch

import pytest

from tradingagents import settings_store as ss
from tradingagents.llm_clients.api_key_env import PROVIDER_API_KEY_ENV, get_api_key_env

# ---- Mapping coverage -----------------------------------------------------


def test_every_select_llm_provider_choice_has_an_entry():
    """select_llm_provider() must not present a provider the mapping doesn't know about."""
    # Mirrors the dropdown order in cli/prompts.select_llm_provider so the two
    # stay in lockstep. Region-specific keys (qwen-cn / minimax-cn / glm-cn)
    # are reached via the secondary region prompt, so they must also be present.
    expected = {
        "openai", "google", "anthropic", "xai", "deepseek",
        "qwen", "qwen-cn",
        "glm", "glm-cn",
        "minimax", "minimax-cn",
        "openrouter", "azure", "ollama",
    }
    assert expected.issubset(PROVIDER_API_KEY_ENV.keys())


@pytest.mark.parametrize(
    "provider,env_var",
    [
        ("openai",     "OPENAI_API_KEY"),
        ("anthropic",  "ANTHROPIC_API_KEY"),
        ("google",     "GOOGLE_API_KEY"),
        ("azure",      "AZURE_OPENAI_API_KEY"),
        ("xai",        "XAI_API_KEY"),
        ("deepseek",   "DEEPSEEK_API_KEY"),
        ("qwen",       "DASHSCOPE_API_KEY"),
        ("qwen-cn",    "DASHSCOPE_CN_API_KEY"),
        ("glm",        "ZHIPU_API_KEY"),
        ("glm-cn",     "ZHIPU_CN_API_KEY"),
        ("minimax",    "MINIMAX_API_KEY"),
        ("minimax-cn", "MINIMAX_CN_API_KEY"),
        ("openrouter", "OPENROUTER_API_KEY"),
    ],
)
def test_known_providers_resolve(provider, env_var):
    assert get_api_key_env(provider) == env_var


def test_ollama_has_no_key():
    assert get_api_key_env("ollama") is None


def test_unknown_provider_returns_none():
    assert get_api_key_env("not-a-real-provider") is None


def test_case_insensitive_lookup():
    assert get_api_key_env("OpenAI") == "OPENAI_API_KEY"
    assert get_api_key_env("QWEN-CN") == "DASHSCOPE_CN_API_KEY"


# ---- ensure_api_key behavior ---------------------------------------------


def _answer(value):
    """A questionary prompt that answers ``value``."""
    return type("P", (), {"ask": staticmethod(lambda: value)})()


@pytest.fixture
def prompts():
    """cli.prompts, which reads the environment when it is called."""
    import cli.prompts as prompts_module
    return prompts_module


def test_ensure_api_key_returns_existing(monkeypatch, prompts):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-already-set")
    result = prompts.ensure_api_key("openai")
    assert result == "sk-already-set"


def test_ensure_api_key_no_op_for_ollama(monkeypatch, prompts):
    # Even with no env var set, ollama should not prompt and should return None.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with patch.object(prompts, "questionary") as mock_q:
        result = prompts.ensure_api_key("ollama")
    assert result is None
    mock_q.password.assert_not_called()


def test_ensure_api_key_unknown_provider_no_prompt(monkeypatch, prompts):
    with patch.object(prompts, "questionary") as mock_q:
        result = prompts.ensure_api_key("totally-fake-provider")
    assert result is None
    mock_q.password.assert_not_called()


def test_ensure_api_key_prompts_and_writes_to_env(monkeypatch, tmp_path, prompts):
    """When key is missing, user-pasted value must be written to .env AND os.environ."""
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)

    fake_prompt = type("P", (), {"ask": staticmethod(lambda: "sk-deepseek-test")})()
    with patch.object(prompts.questionary, "select", return_value=_answer("env")), \
         patch.object(prompts.questionary, "password", return_value=fake_prompt):
        result = prompts.ensure_api_key("deepseek")

    assert result == "sk-deepseek-test"
    assert os.environ["DEEPSEEK_API_KEY"] == "sk-deepseek-test"
    env_file = tmp_path / ".env"
    assert env_file.exists()
    assert "DEEPSEEK_API_KEY" in env_file.read_text()
    assert "sk-deepseek-test" in env_file.read_text()


def test_ensure_api_key_user_cancels_returns_none(monkeypatch, tmp_path, prompts):
    """Empty prompt response (user cancelled) must not write to .env."""
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)

    fake_prompt = type("P", (), {"ask": staticmethod(lambda: None)})()
    with patch.object(prompts.questionary, "select", return_value=_answer("env")), \
         patch.object(prompts.questionary, "password", return_value=fake_prompt):
        result = prompts.ensure_api_key("xai")

    assert result is None
    assert "XAI_API_KEY" not in os.environ
    # .env may or may not exist depending on find_dotenv's walk, but if it
    # does it must not contain the key.
    env_file = tmp_path / ".env"
    if env_file.exists():
        assert "XAI_API_KEY" not in env_file.read_text()


def test_ensure_api_key_updates_existing_env_file(monkeypatch, tmp_path, prompts):
    """An existing .env with other keys must be preserved on writeback."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=sk-existing\nOTHER=value\n")

    fake_prompt = type("P", (), {"ask": staticmethod(lambda: "sk-openrouter-new")})()
    with patch.object(prompts.questionary, "select", return_value=_answer("env")), \
         patch.object(prompts.questionary, "password", return_value=fake_prompt):
        prompts.ensure_api_key("openrouter")

    content = env_file.read_text()
    assert "OPENAI_API_KEY" in content and "sk-existing" in content
    assert "OTHER=value" in content
    assert "OPENROUTER_API_KEY" in content and "sk-openrouter-new" in content


def _prompt_key(prompts, monkeypatch, tmp_path, key="sk-typed-in"):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(prompts, "find_dotenv", lambda **k: "")
    with patch.object(prompts, "questionary") as mock_q:
        mock_q.select.return_value.ask.return_value = "env"
        mock_q.password.return_value.ask.return_value = key
        prompts.ensure_api_key("openai")


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_saved_key_file_is_owner_only(monkeypatch, prompts, tmp_path):
    # The prompt writes a real credential; the file must not be readable by
    # other local users whatever the umask is.
    old = os.umask(0o002)
    try:
        _prompt_key(prompts, monkeypatch, tmp_path)
    finally:
        os.umask(old)
    env = tmp_path / ".env"
    assert "sk-typed-in" in env.read_text()
    assert stat.S_IMODE(env.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_existing_key_file_is_tightened_before_writing(monkeypatch, prompts, tmp_path):
    env = tmp_path / ".env"
    env.write_text("OTHER=1\n")
    os.chmod(env, 0o664)
    _prompt_key(prompts, monkeypatch, tmp_path)
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert "OTHER=1" in env.read_text()


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_read_only_key_file_is_still_updated(monkeypatch, prompts, tmp_path):
    env = tmp_path / ".env"
    env.write_text("OTHER=1\n")
    os.chmod(env, 0o400)
    _prompt_key(prompts, monkeypatch, tmp_path)
    assert "sk-typed-in" in env.read_text()
    assert stat.S_IMODE(env.stat().st_mode) == 0o600


# ---- saving to the encrypted store ----------------------------------------


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An isolated store, and a working directory with no .env."""
    d = tmp_path / "home" / ".tradingagents"
    monkeypatch.setattr(ss, "SETTINGS_DIR", str(d))
    monkeypatch.setattr(ss, "STORE_FILE", str(d / "settings.enc"))
    monkeypatch.setattr(ss, "KEY_FILE", str(d / "settings.key"))
    monkeypatch.setattr(ss, "AUDIT_FILE", str(d / "settings-audit.log"))
    monkeypatch.setattr(ss, "_keyring", lambda: None)
    monkeypatch.setattr(ss, "_key_cache", None)
    monkeypatch.setattr(ss, "_provided", {})
    for name in (*ss.SETTINGS, "AZURE_OPENAI_API_KEY"):
        # setenv first, so the teardown also removes what the code under test sets
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
    return d


def _ask(prompts, choice, key, provider="openai"):
    with patch.object(prompts.questionary, "select", return_value=_answer(choice)) as select, \
         patch.object(prompts.questionary, "password", return_value=_answer(key)) as password:
        result = prompts.ensure_api_key(provider)
    return result, select, password


def test_store_is_offered_first_and_saves_there(home, prompts, tmp_path, capsys):
    result, select, password = _ask(prompts, "store", "  sk-typed-for-store  ")

    choices = select.call_args.kwargs["choices"]
    assert [c.value for c in choices] == ["store", "env"]
    assert select.call_args.kwargs["default"] == "store"
    assert "encrypted store" in password.call_args.args[0] and ".env" not in password.call_args.args[0]
    assert result == os.environ["OPENAI_API_KEY"] == "sk-typed-for-store"
    assert ss.stored_names() == {"OPENAI_API_KEY"}
    assert '"origin": "cli"' in (home / "settings-audit.log").read_text()
    assert not (tmp_path / ".env").exists()
    out = capsys.readouterr().out
    assert "encrypted store" in out and "sk-typed" not in out


def test_store_leaves_an_existing_env_file_alone(home, prompts, tmp_path):
    env = tmp_path / ".env"
    env.write_text("OTHER=1\n")
    _ask(prompts, "store", "sk-typed-for-store")
    assert env.read_text() == "OTHER=1\n"


@pytest.mark.parametrize(
    "choice,key",
    [(None, "sk-never-asked"), ("store", None), ("store", ""), ("store", "   "), ("env", None), ("env", "  ")],
)
def test_cancel_or_blank_saves_nothing(home, prompts, tmp_path, capsys, choice, key):
    result, _, password = _ask(prompts, choice, key)

    assert result is None
    assert password.called == (choice is not None)
    assert "OPENAI_API_KEY" not in os.environ
    assert not home.exists() and not (tmp_path / ".env").exists()
    assert "Skipped" in capsys.readouterr().out


def test_name_outside_the_registry_goes_to_env_without_a_choice(home, prompts, tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "find_dotenv", lambda **k: "")
    result, select, password = _ask(prompts, "store", "azure-typed-key", provider="azure")

    assert result == "azure-typed-key"
    select.assert_not_called()
    assert ".env" in password.call_args.args[0]
    assert "azure-typed-key" in (tmp_path / ".env").read_text()
    assert not home.exists()


@pytest.mark.parametrize("error", [ValueError, RuntimeError, ss.StoreError, OSError])
def test_store_failure_keeps_the_key_for_this_run(home, prompts, tmp_path, monkeypatch, capsys, error):
    def refuse(name, value, origin):
        raise error(f"[bold]broken[/bold] while writing {value.strip()}")

    monkeypatch.setattr(ss, "set_value", refuse)
    result, _, _ = _ask(prompts, "store", "sk-typed-for-store")

    assert result == os.environ["OPENAI_API_KEY"] == "sk-typed-for-store"
    assert not (tmp_path / ".env").exists()
    out = capsys.readouterr().out
    assert "[bold]broken[/bold]" in out and "not saved" in out
    assert "sk-typed" not in out


@pytest.mark.parametrize("value", [None, "local-key"])
def test_key_optional_provider_is_never_prompted(monkeypatch, prompts, value):
    monkeypatch.delenv("OPENAI_COMPATIBLE_API_KEY", raising=False)
    if value:
        monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", value)
    with patch.object(prompts, "questionary") as mock_q:
        assert prompts.ensure_api_key("openai_compatible") == value
    mock_q.select.assert_not_called()
    mock_q.password.assert_not_called()


def test_unreadable_store_is_left_alone_and_env_file_unchanged(home, prompts, tmp_path, capsys):
    home.mkdir(parents=True)
    (home / "settings.enc").write_bytes(b"not a token")
    env = tmp_path / ".env"
    env.write_text("OTHER=1\n")

    result, _, _ = _ask(prompts, "store", "sk-typed-for-store")

    assert result == os.environ["OPENAI_API_KEY"] == "sk-typed-for-store"
    assert (home / "settings.enc").read_bytes() == b"not a token"
    assert env.read_text() == "OTHER=1\n"
    out = capsys.readouterr().out
    assert "not saved" in out and "sk-typed" not in out


def test_env_choice_names_env_in_the_prompt_and_never_prints_the_key(home, prompts, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(prompts, "find_dotenv", lambda **k: "")
    result, _, password = _ask(prompts, "env", "sk-typed-for-env")

    assert result == "sk-typed-for-env"
    assert ".env" in password.call_args.args[0]
    assert "sk-typed" not in capsys.readouterr().out
    assert not home.exists()
