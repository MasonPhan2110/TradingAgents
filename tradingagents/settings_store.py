"""Registry of the settings that live in ``.env``, plus masking helpers.

Stream s1: the registry, the validators, ``mask`` and the settings-dir paths.
Nothing here returns a stored plaintext value.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import uuid
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlparse

G_LLM = "Nhà cung cấp LLM"
G_DATA = "Dữ liệu thị trường"
G_TELEGRAM = "Telegram"
G_MODEL = "Mô hình"
G_PATH = "Đường dẫn"
G_WEB = "Truy cập web"
GROUPS = (G_LLM, G_DATA, G_TELEGRAM, G_MODEL, G_PATH, G_WEB)

PLACEHOLDER = "••••"
_MASK_MIN_LEN = 12
_MASK_TAIL = 4


# --- settings dir -----------------------------------------------------------

def _resolve_dir() -> str:
    override = os.environ.get("TRADINGAGENTS_SETTINGS_DIR", "")
    if override.strip():
        return os.path.expanduser(override.strip())
    return os.path.join(os.path.expanduser("~"), ".tradingagents")


SETTINGS_DIR = _resolve_dir()
STORE_FILE = os.path.join(SETTINGS_DIR, "settings.enc")
KEY_FILE = os.path.join(SETTINGS_DIR, "settings.key")
AUDIT_FILE = os.path.join(SETTINGS_DIR, "settings-audit.log")


# --- validators (raise ValueError naming the setting, never a secret value) --

Validator = Callable[[str], None]


def _fail(name: str, what: str) -> ValueError:
    return ValueError(f"{name}: giá trị không hợp lệ, cần {what}.")


def _integer(name: str) -> Validator:
    def check(value: str) -> None:
        if not re.fullmatch(r"[+-]?\d+", value.strip()):
            raise _fail(name, "một số nguyên")
    return check


def _number(name: str) -> Validator:
    def check(value: str) -> None:
        try:
            float(value.strip())
        except ValueError:
            raise _fail(name, "một số") from None
    return check


def _url(name: str) -> Validator:
    def check(value: str) -> None:
        v = value.strip()
        try:
            parsed = urlparse(v)
            ok = parsed.scheme in ("http", "https") and bool(parsed.hostname) and not re.search(r"\s", v)
        except ValueError:
            ok = False
        if not ok:
            raise _fail(name, "một URL http hoặc https có tên máy chủ")
    return check


def _int_list(name: str) -> Validator:
    def check(value: str) -> None:
        parts = [p.strip() for p in value.split(",")]
        if not all(re.fullmatch(r"\d+", p) for p in parts):
            raise _fail(name, "danh sách số nguyên cách nhau bằng dấu phẩy")
    return check


_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOST_RE = re.compile(rf"(?=.{{1,253}}$){_LABEL}(\.{_LABEL})*")


def _host_list(name: str) -> Validator:
    def check(value: str) -> None:
        parts = [p.strip() for p in value.split(",")]
        if not all(_HOST_RE.fullmatch(p) for p in parts):
            raise _fail(name, "danh sách tên miền cách nhau bằng dấu phẩy")
    return check


def _boolean(name: str) -> Validator:
    def check(value: str) -> None:
        if value.strip().lower() not in ("true", "false", "1", "0"):
            raise _fail(name, "true, false, 1 hoặc 0")
    return check


_KINDS = {
    "int": _integer, "num": _number, "url": _url, "ints": _int_list,
    "hosts": _host_list, "bool": _boolean,
}


# --- registry ---------------------------------------------------------------

@dataclass(frozen=True)
class Setting:
    name: str
    group: str
    secret: bool
    description: str
    validator: Validator | None = None


_SECRET_EXTRA = frozenset(
    {"TCBS_TOKEN", "AWS_BEARER_TOKEN_BEDROCK", "TELEGRAM_BOT_TOKEN", "TRADINGAGENTS_CF_ACCESS_AUD"}
)

# (name, group, description, validator kind)
_ROWS = (
    ("OPENAI_API_KEY", G_LLM, "Khóa API OpenAI.", None),
    ("GOOGLE_API_KEY", G_LLM, "Khóa API Google (Gemini).", None),
    ("ANTHROPIC_API_KEY", G_LLM, "Khóa API Anthropic (Claude).", None),
    ("XAI_API_KEY", G_LLM, "Khóa API xAI (Grok).", None),
    ("DEEPSEEK_API_KEY", G_LLM, "Khóa API DeepSeek.", None),
    ("DASHSCOPE_API_KEY", G_LLM, "Khóa API DashScope (Qwen, quốc tế).", None),
    ("DASHSCOPE_CN_API_KEY", G_LLM, "Khóa API DashScope (Qwen, Trung Quốc).", None),
    ("ZHIPU_API_KEY", G_LLM, "Khóa API Zhipu (GLM, quốc tế).", None),
    ("ZHIPU_CN_API_KEY", G_LLM, "Khóa API Zhipu (GLM, Trung Quốc).", None),
    ("MINIMAX_API_KEY", G_LLM, "Khóa API MiniMax (quốc tế).", None),
    ("MINIMAX_CN_API_KEY", G_LLM, "Khóa API MiniMax (Trung Quốc).", None),
    ("OPENROUTER_API_KEY", G_LLM, "Khóa API OpenRouter.", None),
    ("MISTRAL_API_KEY", G_LLM, "Khóa API Mistral.", None),
    ("MOONSHOT_API_KEY", G_LLM, "Khóa API Moonshot (Kimi).", None),
    ("GROQ_API_KEY", G_LLM, "Khóa API Groq.", None),
    ("NVIDIA_API_KEY", G_LLM, "Khóa API NVIDIA.", None),
    ("OPENAI_COMPATIBLE_API_KEY", G_LLM, "Khóa API của máy chủ tương thích OpenAI; máy chủ nội bộ không cần.", None),
    ("AWS_BEARER_TOKEN_BEDROCK", G_LLM, "Bearer token của AWS Bedrock.", None),
    ("AWS_DEFAULT_REGION", G_LLM, "Vùng AWS cho Bedrock, ví dụ us-west-2.", None),
    ("AWS_PROFILE", G_LLM, "Tên profile AWS dùng cho Bedrock.", None),
    ("OLLAMA_BASE_URL", G_LLM, "Địa chỉ máy chủ Ollama từ xa.", "url"),
    ("TYPESAFE_API_KEY", G_LLM, "Khóa API TypeSafe Jev (lọc bài StockTwits và Reddit).", None),
    ("TYPESAFE_DEFAULT_MODEL", G_LLM, "Mô hình mặc định của TypeSafe Jev.", None),
    ("TYPESAFE_BASE_URL", G_LLM, "Địa chỉ API của TypeSafe Jev (ví dụ qua OpenRouter).", "url"),
    ("SEC_EDGAR_USER_AGENT", G_DATA, "Tên và email liên hệ gửi cho SEC EDGAR.", None),
    ("FRED_API_KEY", G_DATA, "Khóa API FRED (dữ liệu vĩ mô của Fed).", None),
    ("TCBS_API_KEY", G_DATA, "Khóa API TCInvest để đăng nhập TCBS.", None),
    ("TCBS_TOKEN", G_DATA, "Token TCBS iFlash Open API.", None),
    ("TCBS_BASE_URL", G_DATA, "Địa chỉ TCBS iFlash Open API.", "url"),
    ("VNSTOCK_API_KEY", G_DATA, "Khóa API vnstock (báo cáo tài chính Việt Nam).", None),
    ("TRADINGAGENTS_DOCGRAPH_URL", G_DATA, "Địa chỉ máy chủ DocGraph lưu các phân tích cũ.", "url"),
    ("TRADINGAGENTS_BENCHMARK_TICKER", G_DATA, "Mã chuẩn để tính alpha, ví dụ SPY.", None),
    ("TELEGRAM_BOT_TOKEN", G_TELEGRAM, "Token bot Telegram lấy từ @BotFather.", None),
    ("TELEGRAM_ALLOWED_USERS", G_TELEGRAM, "Mã số người dùng Telegram được phép, cách nhau bằng dấu phẩy.", "ints"),
    ("TRADINGAGENTS_LLM_PROVIDER", G_MODEL, "Nhà cung cấp LLM mặc định.", None),
    ("TRADINGAGENTS_DEEP_THINK_LLM", G_MODEL, "Mô hình suy luận sâu.", None),
    ("TRADINGAGENTS_QUICK_THINK_LLM", G_MODEL, "Mô hình suy luận nhanh.", None),
    ("TRADINGAGENTS_DEEP_THINK_PROVIDER", G_MODEL, "Nhà cung cấp riêng cho mô hình suy luận sâu.", None),
    ("TRADINGAGENTS_QUICK_THINK_PROVIDER", G_MODEL, "Nhà cung cấp riêng cho mô hình suy luận nhanh.", None),
    ("TRADINGAGENTS_DEEP_THINK_BACKEND_URL", G_MODEL, "Địa chỉ riêng cho mô hình suy luận sâu.", "url"),
    ("TRADINGAGENTS_QUICK_THINK_BACKEND_URL", G_MODEL, "Địa chỉ riêng cho mô hình suy luận nhanh.", "url"),
    ("TRADINGAGENTS_LLM_BACKEND_URL", G_MODEL, "Địa chỉ API của nhà cung cấp LLM.", "url"),
    ("TRADINGAGENTS_OUTPUT_LANGUAGE", G_MODEL, "Ngôn ngữ của báo cáo.", None),
    ("TRADINGAGENTS_MAX_DEBATE_ROUNDS", G_MODEL, "Số vòng tranh luận tối đa.", "int"),
    ("TRADINGAGENTS_MAX_RISK_ROUNDS", G_MODEL, "Số vòng thảo luận rủi ro tối đa.", "int"),
    ("TRADINGAGENTS_MAX_TOOL_ROUNDS", G_MODEL, "Số vòng gọi công cụ tối đa.", "int"),
    ("TRADINGAGENTS_CHECKPOINT_ENABLED", G_MODEL, "Bật lưu điểm kiểm tra (true/false).", "bool"),
    ("TRADINGAGENTS_NO_UPDATE_CHECK", G_MODEL, "Tắt thông báo bản mới khi khởi động.", None),
    ("TRADINGAGENTS_TEMPERATURE", G_MODEL, "Nhiệt độ lấy mẫu của mô hình.", "num"),
    ("TRADINGAGENTS_LLM_MAX_RETRIES", G_MODEL, "Số lần thử lại của mỗi SDK LLM.", "int"),
    ("TRADINGAGENTS_MAX_TOKENS", G_MODEL, "Giới hạn số token đầu ra.", "int"),
    ("TRADINGAGENTS_OPENAI_REASONING_EFFORT", G_MODEL, "Mức suy luận của OpenAI.", None),
    ("TRADINGAGENTS_GOOGLE_THINKING_LEVEL", G_MODEL, "Mức suy nghĩ của Google.", None),
    ("TRADINGAGENTS_ANTHROPIC_EFFORT", G_MODEL, "Mức nỗ lực của Anthropic.", None),
    ("TRADINGAGENTS_DATA_DIR", G_PATH, "Thư mục dữ liệu trên máy chủ (Docker).", None),
    ("TRADINGAGENTS_RESULTS_DIR", G_PATH, "Thư mục kết quả.", None),
    ("TRADINGAGENTS_CACHE_DIR", G_PATH, "Thư mục bộ nhớ đệm.", None),
    ("TRADINGAGENTS_MEMORY_LOG_PATH", G_PATH, "Đường dẫn nhật ký bộ nhớ.", None),
    ("TRADINGAGENTS_FINAL_REPORTS_DIR", G_PATH, "Thư mục chứa bản sao các complete_report.md.", None),
    ("TRADINGAGENTS_DOCGRAPH_DIR", G_PATH, "Thư mục mã nguồn DocGraph.", None),
    ("TRADINGAGENTS_UI_ALLOWED_HOSTS", G_WEB, "Các tên miền được phép vào giao diện web, cách nhau bằng dấu phẩy.", "hosts"),
    ("TRADINGAGENTS_CF_ACCESS_TEAM", G_WEB, "Tên team Cloudflare Zero Trust.", None),
    ("TRADINGAGENTS_CF_ACCESS_AUD", G_WEB, "Mã AUD của ứng dụng Cloudflare Access.", None),
    ("TRADINGAGENTS_MARKET_STREAM", G_DATA,
     "Giao diện web theo dõi thị trường TCBS trong phiên và ghi vào market.db (true/false, mặc định bật).", "bool"),
)

SETTINGS: dict[str, Setting] = {
    name: Setting(
        name,
        group,
        name.endswith("_API_KEY") or name in _SECRET_EXTRA,
        desc,
        _KINDS[kind](name) if kind else None,
    )
    for name, group, desc, kind in _ROWS
}


# --- masking ----------------------------------------------------------------

def mask(value: str | None) -> str:
    """Masked form of a value: never more than its last 4 characters."""
    if not value:
        return ""
    if len(value) < _MASK_MIN_LEN:
        return PLACEHOLDER
    return PLACEHOLDER + value[-_MASK_TAIL:]


_REDACT_MIN_LEN = 8


def redact(text: str) -> str:
    """Replace every current secret value found in os.environ by its masked form.

    Reads only os.environ at call time; never touches the store, key file or audit log.
    """
    try:
        if not text:
            return text
        values = set()
        for name, setting in SETTINGS.items():
            if not setting.secret:
                continue
            v = (os.environ.get(name) or "").strip()
            if len(v) >= _REDACT_MIN_LEN:
                values.add(v)
        for v in sorted(values, key=len, reverse=True):
            text = text.replace(v, mask(v))
        return text
    except Exception:
        return text


_IDENTIFIERS = re.compile(r"\b\d{3}C\w+\b|\b\d{4}[A-Z]\d{5,}\b|\d{8,}")


def redact_ids(text: str) -> str:
    """``redact`` for logs and error text on a screen: custody codes, account numbers and long digit runs
    become ``***`` too. Not for reports, whose market caps and volumes are as long."""
    return _IDENTIFIERS.sub("***", redact(text))


# --- encrypted store (stream s2) ---------------------------------------------

ORIGINS = ("ui", "cli")
SCHEMA_VERSION = 1
KEYRING_SERVICE = "tradingagents"
KEYRING_USER = "settings"

_key_cache: bytes | None = None


class StoreError(Exception):
    """The store file exists but cannot be read or decrypted."""


def _write_atomic(path: str, data: bytes) -> None:
    """Write ``path`` whole at mode 0600 through a temp file beside it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f"{path}.{uuid.uuid4().hex}.tmp"
    # O_BINARY: without it Windows would translate the line endings of a rewritten .env.
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            if hasattr(os, "fchmod"):
                os.fchmod(handle.fileno(), 0o600)  # whatever the umask
            handle.write(data)
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)
        raise


def _keyring():
    """The usable ``keyring`` module, or None (not installed, or a fail/null backend)."""
    try:
        import keyring

        backend = keyring.get_keyring()
        name = type(backend).__name__.lower()
        module = type(backend).__module__.lower()
        if "fail" in name or "null" in name or ".fail" in module or ".null" in module:
            return None
        return keyring
    except Exception:
        return None


def _load_key() -> bytes:
    global _key_cache
    if _key_cache is not None:
        return _key_cache
    from cryptography.fernet import Fernet

    key: bytes | None = None
    kr = _keyring()
    if kr is not None:
        try:
            stored = kr.get_password(KEYRING_SERVICE, KEYRING_USER)
            if not stored:
                stored = Fernet.generate_key().decode("ascii")
                kr.set_password(KEYRING_SERVICE, KEYRING_USER, stored)
            key = stored.encode("ascii")
        except Exception:
            key = None
    if key is None:
        try:
            with open(KEY_FILE, "rb") as handle:
                key = handle.read().strip()
        except FileNotFoundError:
            key = Fernet.generate_key()
            _write_atomic(KEY_FILE, key)
    _key_cache = key
    return key


def _read_store() -> dict[str, str]:
    """Stored values; empty when there is no file; StoreError when it is unreadable."""
    try:
        with open(STORE_FILE, "rb") as handle:
            token = handle.read()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise StoreError(f"cannot read {STORE_FILE}: {exc.__class__.__name__}") from None
    try:
        from cryptography.fernet import Fernet

        payload = json.loads(Fernet(_load_key()).decrypt(token).decode("utf-8"))
        values = payload["values"]
        if payload.get("schema_version") != SCHEMA_VERSION or not isinstance(values, dict):
            raise ValueError("schema")
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items()):
            raise ValueError("types")
        return dict(values)
    except Exception as exc:
        raise StoreError(f"cannot decrypt {STORE_FILE}: {exc.__class__.__name__}") from None


def _write_store(values: dict[str, str]) -> None:
    from cryptography.fernet import Fernet

    payload = json.dumps({"schema_version": SCHEMA_VERSION, "values": values}).encode("utf-8")
    _write_atomic(STORE_FILE, Fernet(_load_key()).encrypt(payload))


def stored_names() -> set[str]:
    """Names held in the store, never their values."""
    return set(_read_store())


def _check_origin(name: str, origin: str) -> None:
    if origin not in ORIGINS:
        raise ValueError(f"{name}: origin phải là 'ui' hoặc 'cli'.")


def _audit(name: str, action: str, origin: str) -> None:
    """Append one value-free line to the audit log (0600)."""
    line = json.dumps(
        {"time": datetime.now(UTC).isoformat(), "name": name, "action": action, "origin": origin}
    )
    os.makedirs(os.path.dirname(AUDIT_FILE), exist_ok=True)
    fd = os.open(AUDIT_FILE, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, (line + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def set_value(name: str, value: str, origin: str) -> None:
    """Validate and store one setting, and expose it in this process."""
    _check_origin(name, origin)
    setting = SETTINGS.get(name) if isinstance(name, str) else None
    if setting is None:
        raise ValueError(f"{name}: tên cài đặt không được hỗ trợ.")
    if not isinstance(value, str):
        raise ValueError(f"{name}: giá trị phải là chuỗi.")
    if any(c in value for c in "\n\r\0"):
        raise ValueError(f"{name}: giá trị không được chứa ký tự xuống dòng hoặc NUL.")
    value = value.strip()
    if not value:
        raise ValueError(f"{name}: giá trị trống; dùng unset để xóa.")
    if setting.validator is not None:
        setting.validator(value)

    from tradingagents.dataflows.files import locked

    before = source(name)
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with locked(STORE_FILE):
        values = _read_store_or_raise()
        values[name] = value
        _write_store(values)
    if before in ("store", "none"):
        os.environ[name] = value
        _provided[name] = value
    _audit(name, "set", origin)


def unset(name: str, origin: str) -> None:
    """Remove one setting from the store (and from os.environ when it came from the store)."""
    _check_origin(name, origin)
    if not isinstance(name, str) or name not in SETTINGS:
        raise ValueError(f"{name}: tên cài đặt không được hỗ trợ.")

    from tradingagents.dataflows.files import locked

    before = source(name)
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with locked(STORE_FILE):
        values = _read_store_or_raise()
        if name in values:
            del values[name]
            _write_store(values)
    if before == "store":
        os.environ.pop(name, None)
        _provided.pop(name, None)
    _audit(name, "unset", origin)


# --- loading into the process (stream s3) ------------------------------------

# name -> the value this process put into os.environ; source() says 'store' only
# while os.environ still holds exactly that value.
_provided: dict[str, str] = {}


def unreadable_message() -> str:
    """The user-facing text for a store that cannot be read."""
    return (
        f"Không đọc được kho cài đặt {STORE_FILE}; "
        "hãy xóa tệp này nếu muốn tạo lại (các giá trị đã lưu sẽ mất)."
    )


def _read_store_or_raise() -> dict[str, str]:
    try:
        return _read_store()
    except StoreError:
        raise RuntimeError(unreadable_message()) from None


def load_into_environ() -> set[str]:
    """Put stored values into os.environ where it has none. Never raises; returns the names set."""
    try:
        values = _read_store()
    except StoreError:
        warnings.warn(
            f"Kho cài đặt {STORE_FILE} không đọc được và đã bị bỏ qua.", RuntimeWarning, stacklevel=2
        )
        return set()
    except Exception:
        warnings.warn(
            f"Kho cài đặt {STORE_FILE} gặp lỗi khi đọc và đã bị bỏ qua.", RuntimeWarning, stacklevel=2
        )
        return set()
    done: set[str] = set()
    for name, value in values.items():
        if name not in SETTINGS or not value.strip():
            continue
        if os.environ.get(name, "").strip():
            continue
        os.environ[name] = value
        _provided[name] = value
        done.add(name)
    return done


def _dotenv_names() -> set[str]:
    from dotenv import dotenv_values, find_dotenv

    names: set[str] = set()
    for filename in (".env", ".env.enterprise"):
        path = find_dotenv(filename, usecwd=True)
        if path:
            names |= {k for k, v in dotenv_values(path).items() if (v or "").strip()}
    return names


def source(name: str) -> str:
    """Where the current value of a setting comes from: env, dotenv, store or none."""
    if name not in SETTINGS:
        raise ValueError(f"{name}: tên cài đặt không được hỗ trợ.")
    current = os.environ.get(name, "")
    if not current.strip():
        return "none"
    if _provided.get(name) == current:
        return "store"
    if name in _dotenv_names():
        return "dotenv"
    return "env"
