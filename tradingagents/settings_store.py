"""Registry of the settings that live in ``.env``, plus masking helpers.

Stream s1: the registry, the validators, ``mask`` and the settings-dir paths.
Nothing here returns a stored plaintext value.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable, Optional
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
    validator: Optional[Validator] = None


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

def mask(value: Optional[str]) -> str:
    """Masked form of a value: never more than its last 4 characters."""
    if not value:
        return ""
    if len(value) < _MASK_MIN_LEN:
        return PLACEHOLDER
    return PLACEHOLDER + value[-_MASK_TAIL:]
