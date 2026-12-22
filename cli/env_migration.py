"""Move the registry settings of a ``.env`` file into the encrypted store.

No prompts and no printing: ``tradingagents settings migrate`` does both.

``plan(env_path) -> Plan``
    Reads the file and writes nothing. ``env_path`` must exist (the caller
    handles "no .env"). Fields of ``Plan``:

    * ``path``: ``env_path`` as given.
    * ``moves``: list of ``Move(name, value, secret, replaces)`` in registry
      order. ``value`` is what a fresh load of the file would give, stripped;
      show it only through ``settings_store.mask`` when ``secret``.
      ``replaces`` is True when the store already holds the name.
    * ``stays``: list of ``Stay(name, reason)``; ``reason`` is Vietnamese and
      never holds a value.
    * ``original``: the file's bytes.

    An empty ``moves`` means there is nothing to do: do not call ``apply``.

``apply(plan) -> Result``
    Backs ``.env`` up, stores every move with audit origin 'cli', then rewrites
    ``.env``. ``Result.backup`` is the backup's path; ``Result.warnings`` is a
    list of Vietnamese lines (a moved secret still present in a preserved line).

Both raise ``MigrationError``, whose message is Vietnamese, holds no value and
is ready to print. From ``apply`` it says that ``.env`` was left unchanged and,
once a backup exists, where it is (also in ``MigrationError.backup``). Running
the migration again completes a move that failed half way.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
from dataclasses import dataclass, field

from dotenv import dotenv_values, find_dotenv
from dotenv.main import DotEnv
from dotenv.parser import parse_stream
from dotenv.variables import Variable, parse_variables

from tradingagents import settings_store

# Read straight from .env by docker-compose.yml, which never sees the store.
_KEPT_FOR_DOCKER = "TRADINGAGENTS_DATA_DIR"


class MigrationError(Exception):
    """The migration was refused; ``.env`` is unchanged."""

    def __init__(self, message: str, backup: str | None = None) -> None:
        super().__init__(message)
        self.backup = backup


@dataclass(frozen=True)
class Move:
    name: str
    value: str = field(repr=False)
    secret: bool
    replaces: bool


@dataclass(frozen=True)
class Stay:
    name: str
    reason: str


@dataclass(frozen=True)
class Plan:
    path: str
    moves: list[Move]
    stays: list[Stay]
    original: bytes = field(repr=False)


@dataclass(frozen=True)
class Result:
    backup: str
    warnings: list[str]


def _read(path: str) -> tuple[bytes, str]:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
        return data, data.decode("utf-8")
    except UnicodeDecodeError:
        raise MigrationError(f"{path} không phải tệp UTF-8 nên không chuyển được.") from None
    except OSError as exc:
        raise MigrationError(f"Không đọc được {path}: {exc.__class__.__name__}.") from None


def _bindings(text: str):
    # newline="" keeps CRLF, so the rewritten file matches byte for byte.
    return list(parse_stream(io.StringIO(text, newline="")))


@contextlib.contextmanager
def _fresh_environ(names: set[str]):
    """Hide ``names``, so that ``${X}`` resolves as in a process that just started."""
    saved = {n: os.environ.pop(n) for n in names if n in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved)


def _values(text: str) -> dict[str, str | None]:
    # newline=None translates line endings, as opening the file does.
    return dotenv_values(stream=io.StringIO(text, newline=None))


def _enterprise_values(text: str, env: dict[str, str | None], moving: dict[str, str]) -> dict[str, str | None]:
    """.env.enterprise as loaded after the migration: the .env lines that stay
    are in the environment first and win over it (``override=False``)."""
    kept = {k: v for k, v in env.items() if k not in moving and v is not None and "\0" not in k + v}
    added = set(kept) - set(os.environ)
    os.environ.update(kept)
    try:
        return DotEnv(None, stream=io.StringIO(text, newline=None), override=False).dict()
    finally:
        for name in added:
            os.environ.pop(name, None)


def _refusal(name: str, value: str) -> str | None:
    """Why the value itself cannot be stored, or None."""
    if any(c in value for c in "\n\r\0"):
        return "giá trị có ký tự xuống dòng hoặc NUL."
    validator = settings_store.SETTINGS[name].validator
    if validator is not None:
        try:
            validator(value.strip())
        except ValueError as exc:
            return str(exc)
    return None


def plan(env_path: str) -> Plan:
    """What ``apply`` would move and what stays. Writes nothing."""
    original, text = _read(env_path)
    bindings = _bindings(text)
    enterprise_path = find_dotenv(".env.enterprise", usecwd=True)
    enterprise_text = _read(enterprise_path)[1] if enterprise_path else ""

    stays: dict[str, str] = {}
    moving: dict[str, str] = {}
    hidden = {b.key for b in bindings if b.key} | set(settings_store._provided)
    with _fresh_environ(hidden):
        values = _values(text)
        for name in settings_store.SETTINGS:
            value = values.get(name) or ""
            if not value.strip():
                continue
            if name == _KEPT_FOR_DOCKER:
                stays[name] = "docker-compose.yml đọc thẳng từ .env."
            elif reason := _refusal(name, value):
                stays[name] = reason
            else:
                moving[name] = value.strip()

        # Keeping a name can change what another line resolves to, which keeps
        # more names: repeat until nothing changes.
        count = -1
        while count != len(moving):
            count = len(moving)
            for binding in bindings:
                if not binding.key or binding.key in moving or not binding.value:
                    continue
                for atom in parse_variables(binding.value):
                    if isinstance(atom, Variable) and atom.name in moving:
                        del moving[atom.name]
                        stays[atom.name] = f"dòng {binding.key} trong .env đang tham chiếu tới nó."
            enterprise = _enterprise_values(enterprise_text, values, moving)
            for name in [n for n in moving if (enterprise.get(n) or "").strip()]:
                del moving[name]
                stays[name] = ".env.enterprise cũng đặt tên này và sẽ thay thế nếu dòng trong .env mất đi."

    try:
        stored = set(settings_store._read_store_or_raise())
    except RuntimeError as exc:
        raise MigrationError(str(exc)) from None

    return Plan(
        path=env_path,
        moves=[
            Move(n, moving[n], settings_store.SETTINGS[n].secret, n in stored)
            for n in settings_store.SETTINGS
            if n in moving
        ],
        stays=[Stay(n, stays[n]) for n in settings_store.SETTINGS if n in stays],
        original=original,
    )


def _rewrite(planned: Plan) -> tuple[bytes, list[str]]:
    """The new file content and the warnings about secrets it still holds."""
    moved = {m.name for m in planned.moves}
    secrets = {m.name: {m.value} for m in planned.moves if m.secret}
    parts: list[str] = []
    original = planned.original.decode("utf-8")
    for binding in _bindings(original):
        chunk = binding.original.string
        if binding.key not in moved:
            parts.append(chunk)
            continue
        if binding.key in secrets and (binding.value or "").strip():
            secrets[binding.key].add(binding.value.strip())
        # The chunk may start with blank lines and ends with its line ending.
        lead = re.match(r"\s*", chunk).group(0)
        ending = re.search(r"(?:\r\n|\n|\r)?\Z", chunk).group(0)
        parts.append(f"{lead}# {binding.key}: đã chuyển vào kho cài đặt mã hóa.{ending}")
    text = "".join(parts)
    # python-dotenv's parser may drop a byte order mark; the file keeps it.
    if original.startswith("﻿") and not text.startswith("﻿"):
        text = "﻿" + text

    warnings = []
    for number, line in enumerate(re.split(r"\r\n|\n|\r", text), start=1):
        for name, values in secrets.items():
            if any(value in line for value in values):
                warnings.append(
                    f"Dòng {number} của .env vẫn còn giá trị của {name}; dòng này được giữ nguyên, hãy tự xóa."
                )
    return text.encode("utf-8"), warnings


def _write_backup(path: str, data: bytes) -> str:
    """Copy ``data`` to the first free ``<path>.bak[.N]``, 0600 from creation."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    number = 0
    while True:
        backup = f"{path}.bak.{number}" if number else f"{path}.bak"
        number += 1
        if os.path.lexists(backup):
            continue
        try:
            fd = os.open(backup, flags, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, "wb") as handle:
                if hasattr(os, "fchmod"):
                    os.fchmod(handle.fileno(), 0o600)  # whatever the umask
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(backup)
            raise
        return backup


def apply(planned: Plan) -> Result:
    """Back up, store every move, then rewrite ``.env`` whole or not at all."""
    unchanged = f"{planned.path} được giữ nguyên."
    if not planned.moves:
        raise MigrationError(f"Không có cài đặt nào để chuyển; {unchanged}")
    try:
        current = _read(planned.path)[0]
    except MigrationError as exc:
        raise MigrationError(f"{exc} {unchanged}") from None
    if current != planned.original:
        raise MigrationError(f"{planned.path} đã thay đổi sau khi xem trước; {unchanged} Hãy chạy lại.")
    data, warnings = _rewrite(planned)

    try:
        backup = _write_backup(planned.path, planned.original)
    except OSError as exc:
        raise MigrationError(f"Không ghi được bản sao lưu ({exc.__class__.__name__}); {unchanged}") from None

    kept = f"{unchanged} Bản sao lưu: {backup}. Chạy lại để hoàn tất."
    for move in planned.moves:
        try:
            settings_store.set_value(move.name, move.value, "cli")
        except Exception as exc:  # noqa: BLE001 — any failure to store must leave .env alone
            # RuntimeError carries the store's own message; others may not be safe to show.
            why = str(exc) if isinstance(exc, RuntimeError) else exc.__class__.__name__
            raise MigrationError(f"Không lưu được {move.name}: {why} {kept}", backup) from None

    try:
        settings_store._write_atomic(os.path.realpath(planned.path), data)
    except OSError as exc:
        raise MigrationError(
            f"Không ghi lại được .env ({exc.__class__.__name__}); {kept}", backup
        ) from None
    return Result(backup, warnings)
