"""The UI's web server: read-only routes over ``views``, a server-sent event stream that carries
the overview after each scan, change of phase and new record, and the React build. The CLI binds it to 127.0.0.1; it has no
route that places an order. Writes: the TCBS login and the settings routes (``PUT`` and ``DELETE``
``/api/settings/{name}``, over ``settings_store``). The settings writes are loopback-only by default
(a switch turns that off), need the ``X-TradingAgents-Settings: 1`` header and a matching Origin, and
refuse keys held by the environment or ``.env``. The run routes refuse a request from another site.
``GET /api/settings`` lists every setting with its source; no settings route ever returns a secret in plaintext."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from tradingagents import rank, settings_store
from tradingagents.ui import views

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
DIST = Path(__file__).resolve().parents[2] / "ui" / "dist"
POLL_S = 1.0          # how often the stream looks at ``views.signature`` (memory and file times, no request)
KEEPALIVE_S = 15.0
BUSY = "Đang có lệnh khác chạy. Mỗi lúc chỉ chạy một lệnh."


def parse_moves(params) -> dict:
    """``all=<pct>``, ``pct.<CODE>=<pct>``, ``price.<CODE>=<VND>`` as ``views.account``'s moves;
    anything else, or a value that is not a number, is a 400."""
    moves: dict = {"all_pct": None, "pct": {}, "price": {}}
    for key, value in params.items():
        try:
            number = float(value)
        except ValueError:
            raise HTTPException(400, f"{key}: không phải số") from None
        if not math.isfinite(number):
            raise HTTPException(400, f"{key}: không phải số hữu hạn")
        if (key == "all" or key.startswith("pct.")) and number <= -100:
            raise HTTPException(400, f"{key}: phải lớn hơn -100%")
        if key.startswith("price.") and number <= 0:
            raise HTTPException(400, f"{key}: giá phải dương")
        if key == "all":
            moves["all_pct"] = number
        elif key.startswith("pct.") and len(key) > 4:
            moves["pct"][key[4:].upper()] = number
        elif key.startswith("price.") and len(key) > 6:
            moves["price"][key[6:].upper()] = number
        else:
            raise HTTPException(400, f"tham số không hợp lệ: {key}")
    return moves


async def sse_stream(version: Callable[[], object], build: Callable[[], dict],
                     disconnected: Callable[[], Awaitable[bool]], sleep=asyncio.sleep,
                     poll_s: float = POLL_S, keepalive_s: float = KEEPALIVE_S) -> AsyncIterator[str]:
    """The overview each time ``version`` gives another value, and a comment now and then so that
    nothing between the browser and here closes a quiet connection."""
    seen, quiet = version(), 0.0
    while not await disconnected():
        await sleep(poll_s)
        v = version()
        if v != seen:
            seen, quiet = v, 0.0
            payload = await asyncio.to_thread(build)
            chart = payload.pop("_chart", None)  # the chart rides on the build, and goes out as its own event
            try:
                text = json.dumps(payload, ensure_ascii=False, default=str, allow_nan=False)
            except ValueError:
                logger.warning("overview not sent: it holds a value JSON cannot carry")
                continue
            yield "event: overview\ndata: " + text + "\n\n"
            if chart is not None:
                try:
                    yield "event: chart\ndata: " + json.dumps(chart, ensure_ascii=False, default=str,
                                                              allow_nan=False) + "\n\n"
                except ValueError:
                    logger.warning("chart not sent: it holds a value JSON cannot carry")
        else:
            quiet += poll_s
            if quiet >= keepalive_s:
                quiet = 0.0
                yield ": keepalive\n\n"


async def _sse_with_replay(version: Callable[[], object], build: Callable[[], dict],
                           disconnected: Callable[[], Awaitable[bool]],
                           poll_s: float = POLL_S, keepalive_s: float = KEEPALIVE_S) -> AsyncIterator[str]:
    seen, quiet = version(), 0.0
    while not await disconnected():
        await asyncio.sleep(poll_s)
        v = version()
        if v != seen:
            seen, quiet = v, 0.0
            payload = await asyncio.to_thread(build)
            chart = payload.pop("_chart", None)
            replay_snap = payload.pop("_replay", None)
            try:
                text = json.dumps(payload, ensure_ascii=False, default=str, allow_nan=False)
            except ValueError:
                logger.warning("overview not sent: it holds a value JSON cannot carry")
                continue
            yield "event: overview\ndata: " + text + "\n\n"
            if chart is not None:
                try:
                    yield "event: chart\ndata: " + json.dumps(chart, ensure_ascii=False, default=str,
                                                              allow_nan=False) + "\n\n"
                except ValueError:
                    logger.warning("chart not sent: it holds a value JSON cannot carry")
            if replay_snap is not None:
                try:
                    yield "event: replay\ndata: " + json.dumps(replay_snap, ensure_ascii=False, default=str,
                                                               allow_nan=False) + "\n\n"
                except ValueError:
                    logger.warning("replay not sent: it holds a value JSON cannot carry")
        else:
            quiet += poll_s
            if quiet >= keepalive_s:
                quiet = 0.0
                yield ": keepalive\n\n"


class _AccessGate:
    """Pure ASGI middleware: a request on a public host name needs a valid Cloudflare Access JWT."""

    def __init__(self, app, public_hosts: tuple[str, ...], access):
        self.app = app
        self.public = frozenset(public_hosts)
        self.access = access

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        host = headers.get(b"host", b"").decode("latin-1").strip().lower()
        if host.startswith("["):
            host = host[:host.find("]") + 1] if "]" in host else host
        else:
            host = host.split(":", 1)[0]
        if host.rstrip(".") not in self.public and host not in self.public:
            await self.app(scope, receive, send)
            return
        try:
            raw = headers.get(b"cf-access-jwt-assertion")
            token = raw.decode("latin-1") if raw is not None else None
            ok = await run_in_threadpool(self.access.verify, token) is True
        except Exception:  # noqa: BLE001 - any failure of the check is a refusal, never a 500
            ok = False
        if ok:
            # the host check inside compares case-sensitively: hand it the normalised name
            scope = dict(scope)
            scope["headers"] = [(k, host.encode("latin-1") if k == b"host" else v) for k, v in scope["headers"]]
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await JSONResponse(status_code=403, content={"error": "cloudflare access required"})(scope, receive, send)


def _setting_view(name: str) -> dict:
    """One setting as the API shows it: a secret only masked, a blank value as not set."""
    setting = settings_store.SETTINGS[name]
    src = settings_store.source(name)
    current = os.environ.get(name, "") if src != "none" else ""
    return {"name": name, "description": setting.description, "secret": setting.secret, "source": src,
            "is_set": src != "none", "value": settings_store.mask(current) if setting.secret else current}


# Settings whose change is only picked up by a restart of the server (shared by PUT and DELETE).
SETTINGS_RESTART_KEYS = frozenset({
    "TRADINGAGENTS_UI_ALLOWED_HOSTS", "TRADINGAGENTS_CF_ACCESS_TEAM", "TRADINGAGENTS_CF_ACCESS_AUD"})
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})
_GUARD_HEADER = "x-tradingagents-settings"


def _request_host(raw: str) -> str:
    host = raw.strip().lower()
    if host.startswith("["):
        host = host[:host.find("]") + 1] if "]" in host else host
    else:
        host = host.split(":", 1)[0]
    return host.rstrip(".")


def _foreign_origin(headers) -> bool:
    """An Origin that is not the host the request was sent to; the scheme may differ behind a proxy."""
    origin = headers.get("origin")
    return origin is not None and urlsplit(origin).netloc.lower() != headers.get("host", "").strip().lower()


def run_guard(request: Request) -> None:
    """Refuse a command another site had the browser send (403); a script sends neither header."""
    if _foreign_origin(request.headers) or request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Yêu cầu chạy lệnh phải đến từ trang TradingAgents.")


def settings_write_guard(request: Request) -> None:
    """Refuse a settings write unless it is local, carries the guard header and a matching Origin (403)."""
    headers = request.headers
    raw_host = headers.get("host", "")
    loopback = (_request_host(raw_host) in _LOOPBACK_HOSTS and "cf-access-jwt-assertion" not in headers
                and "cf-connecting-ip" not in headers)
    if not loopback and not getattr(request.app.state, "settings_remote_writes", False):
        raise HTTPException(403, "Chỉ có thể thay đổi cài đặt từ chính máy chạy dịch vụ (127.0.0.1 / localhost).")
    if headers.get(_GUARD_HEADER) != "1":
        raise HTTPException(403, "Thiếu header X-TradingAgents-Settings: 1; yêu cầu bị từ chối.")
    if _foreign_origin(headers):
        raise HTTPException(403, "Origin của yêu cầu không khớp với máy chủ; yêu cầu bị từ chối.")


def settings_write_result(name: str) -> dict:
    """The body of a successful settings write."""
    view = _setting_view(name)
    return {"name": name, "source": view["source"], "is_set": view["is_set"], "value": view["value"],
            "restart_required": name in SETTINGS_RESTART_KEYS}


def create_app(config: dict, basket: str = "VN30", loop=None, now: Callable = rank.hanoi_now,
               dist: Path = DIST, allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost"),
               replay=None, runner=None, public_hosts: tuple[str, ...] = (), access=None,
               settings_remote_writes: bool = False) -> FastAPI:
    public = tuple(h.strip().lower() for h in public_hosts if h and h.strip())
    if public and access is None:
        raise ValueError("public_hosts needs an AccessVerifier: a public host name is never served unchecked")
    app = FastAPI(title="TradingAgents", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*allowed_hosts, *public])  # against DNS rebinding
    if public:
        app.add_middleware(_AccessGate, public_hosts=public, access=access)  # outermost: covers every path

    @app.get("/api/overview")
    def overview():
        return views.overview(config, basket, loop, now())

    @app.get("/api/account")
    def account():
        return views.account(config, basket, loop, now())

    @app.get("/api/account/whatif")
    def whatif(request: Request):
        return views.account(config, basket, loop, now(), moves=parse_moves(request.query_params))

    @app.get("/api/status")
    def status():
        return views.status(config, loop, now(), basket, runner)

    @app.get("/api/tasks")
    def tasks():
        return views.tasks(config, basket, loop, now(), runner)

    @app.get("/api/chart/{symbol}")
    def chart_view(symbol: str, tf: str = "day", days: int | None = None):
        data = views.chart(config, basket, symbol.upper(), loop, now(), tf=tf, days=days)
        if data is None:
            return JSONResponse(status_code=404, content={"detail": "Mã không trong danh mục hoặc kế hoạch"})
        return data

    @app.get("/api/events")
    async def events(request: Request, symbol: str | None = None):
        sym = symbol.upper() if symbol else None

        def version():
            return views.signature(config, basket, loop, now())

        if replay is not None:
            def build_with_replay():
                payload = views.overview(config, basket, loop, now())
                if sym:
                    chart_data = views.chart(config, basket, sym, loop, now())
                    if chart_data is not None:
                        payload["_chart"] = chart_data
                snap = replay.snapshot()
                if snap.get("status") != "idle":
                    payload["_replay"] = snap
                return payload

            stream = _sse_with_replay(lambda: (replay.version, version()), build_with_replay, request.is_disconnected)
        else:
            def build():
                payload = views.overview(config, basket, loop, now())
                if sym:
                    chart_data = views.chart(config, basket, sym, loop, now())
                    if chart_data is not None:
                        payload["_chart"] = chart_data
                return payload

            stream = sse_stream(version, build, request.is_disconnected)
        return StreamingResponse(stream, media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # -- Replay / Backtest routes -----------------------------------------------

    @app.get("/api/replay")
    def replay_state():
        if replay is None:
            return {"status": "idle"}
        return replay.snapshot()

    @app.post("/api/replay/start")
    async def replay_start(request: Request):
        if replay is None:
            raise HTTPException(503, "replay engine not configured")
        body = await request.json() if await request.body() else {}
        capital = body.get("capital", 10_000_000)
        speed = body.get("speed", 1)
        replay.start(config, basket, capital=capital, speed=speed)
        return replay.snapshot()

    @app.post("/api/replay/pause")
    def replay_pause():
        if replay is None:
            raise HTTPException(503, "replay engine not configured")
        replay.pause()
        return replay.snapshot()

    @app.post("/api/replay/resume")
    def replay_resume():
        if replay is None:
            raise HTTPException(503, "replay engine not configured")
        replay.resume()
        return replay.snapshot()

    @app.post("/api/replay/speed")
    async def replay_speed(request: Request):
        if replay is None:
            raise HTTPException(503, "replay engine not configured")
        body = await request.json()
        replay.set_speed(body.get("speed", 1))
        return replay.snapshot()

    @app.post("/api/replay/seek")
    async def replay_seek(request: Request):
        if replay is None:
            raise HTTPException(503, "replay engine not configured")
        body = await request.json()
        replay.seek(body.get("day_index", 0))
        return replay.snapshot()

    @app.post("/api/replay/stop")
    def replay_stop():
        if replay is None:
            raise HTTPException(503, "replay engine not configured")
        replay.stop()
        return replay.snapshot()

    # -- TCBS login routes -----------------------------------------------------

    @app.get("/api/login/tcbs/ready")
    def login_ready():
        from tradingagents.dataflows.vendors import tcbs
        return {"has_api_key": bool(os.environ.get("TCBS_API_KEY") or tcbs.stored_api_key())}

    @app.post("/api/login/tcbs")
    async def login_tcbs(request: Request):
        from tradingagents.dataflows.errors import VendorNotConfiguredError, VendorUnavailableError
        from tradingagents.dataflows.vendors import tcbs
        body = await request.json() if await request.body() else {}
        otp = (body.get("otp") or "").strip()
        if not otp:
            raise HTTPException(400, "OTP is required")
        api_key = os.environ.get("TCBS_API_KEY") or tcbs.stored_api_key()
        if not api_key:
            raise HTTPException(400, "No API key found. Run `tradingagents login` from the CLI first.")
        try:
            record = tcbs.sign_in(api_key, otp)
        except VendorNotConfiguredError as exc:
            raise HTTPException(401, str(exc)) from None
        except VendorUnavailableError as exc:
            raise HTTPException(503, str(exc)) from None
        return {"ok": True, "expires_at": record.get("api_key_expires")}

    # -- Report routes ---------------------------------------------------------

    @app.get("/api/reports")
    def report_list():
        from tradingagents.ui import reports as rpt
        return rpt.list_reports(config)

    @app.get("/api/reports/{name}/tree")
    def report_tree(name: str):
        from tradingagents.ui import reports as rpt
        try:
            return rpt.report_tree(config, name)
        except ValueError:
            raise HTTPException(400, "invalid name") from None
        except FileNotFoundError:
            raise HTTPException(404, "report not found") from None

    @app.get("/api/reports/{name}/full")
    def report_full(name: str):
        from tradingagents.ui import reports as rpt
        try:
            return {"content": rpt.read_report_full(config, name)}
        except ValueError:
            raise HTTPException(400, "invalid name") from None
        except FileNotFoundError:
            raise HTTPException(404, "report not found") from None

    @app.get("/api/reports/{name}/{path:path}")
    def report_file(name: str, path: str):
        from tradingagents.ui import reports as rpt
        try:
            return {"content": rpt.read_report_file(config, name, path)}
        except ValueError:
            raise HTTPException(400, "invalid path") from None
        except FileNotFoundError:
            raise HTTPException(404, "file not found") from None

    @app.get("/api/reports/{filename}")
    def report_read(filename: str):
        from tradingagents.ui import reports as rpt
        try:
            return {"content": rpt.read_report(config, filename)}
        except ValueError:
            raise HTTPException(400, "invalid filename") from None
        except FileNotFoundError:
            raise HTTPException(404, "report not found") from None

    # -- Run command routes ----------------------------------------------------

    @app.get("/api/run")
    def run_status():
        if runner is None:
            return {"status": "idle", "command": None, "started_at": None, "finished_at": None, "error": None,
                    "ticker": None}
        return runner.status(texts=True)

    @app.get("/api/run/log")
    def run_log(since: int = 0):
        if runner is None:
            return {"lines": [], "total": 0}
        return runner.log(since)

    @app.post("/api/run/research", dependencies=[Depends(run_guard)])
    async def run_research(request: Request):
        if runner is None:
            raise HTTPException(503, "runner not configured")
        body = await request.json() if await request.body() else {}
        ticker = (body.get("ticker") or "").strip().upper()
        if not ticker:
            raise HTTPException(400, "ticker is required")
        if not re.fullmatch(r"[A-Z0-9]{3}(\.VN)?", ticker):
            raise HTTPException(400, "Mã không hợp lệ")
        try:
            return runner.start("research", config, basket, ticker=ticker.removesuffix(".VN") + ".VN")
        except RuntimeError:
            raise HTTPException(409, BUSY) from None

    @app.post("/api/run/{command}", dependencies=[Depends(run_guard)])
    def run_command(command: str):
        if runner is None:
            raise HTTPException(503, "runner not configured")
        kwargs = {}
        if command == "collect":
            allowed, no_session = views.collect_gate(loop, now())
            if not allowed:
                raise HTTPException(409, "Chạy được sau 15:00")
            if no_session:
                kwargs["no_session"] = True
        try:
            return runner.start(command, config, basket, **kwargs)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        except RuntimeError:
            raise HTTPException(409, BUSY) from None

    app.state.settings_remote_writes = settings_remote_writes

    @app.get("/api/settings")
    def settings_list():
        by_group: dict[str, list] = {g: [] for g in settings_store.GROUPS}
        for name, setting in settings_store.SETTINGS.items():
            by_group[setting.group].append(_setting_view(name))
        return {"groups": [{"group": g, "settings": by_group[g]} for g in settings_store.GROUPS]}

    @app.put("/api/settings/{name}", dependencies=[Depends(settings_write_guard)])
    async def settings_put(name: str, request: Request):
        if name not in settings_store.SETTINGS:
            raise HTTPException(404, "Không có cài đặt này.")
        try:
            body = json.loads(await request.body())
        except ValueError:
            body = None
        value = body.get("value") if isinstance(body, dict) else None
        if not isinstance(value, str):
            raise HTTPException(400, 'Nội dung yêu cầu phải là JSON {"value": "<chuỗi>"}.')
        if settings_store.source(name) in ("env", "dotenv"):
            raise HTTPException(409, f"{name} đang được đặt trong .env hoặc biến môi trường; "
                                     "hãy xóa nó khỏi .env (hoặc môi trường) trước rồi mới đổi ở đây.")
        try:
            await run_in_threadpool(settings_store.set_value, name, value, "ui")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from None
        return settings_write_result(name)

    @app.delete("/api/settings/{name}", dependencies=[Depends(settings_write_guard)])
    async def settings_delete(name: str):
        if name not in settings_store.SETTINGS:
            raise HTTPException(404, "Không có cài đặt này.")
        try:
            await run_in_threadpool(settings_store.unset, name, "ui")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from None
        return settings_write_result(name)

    if (Path(dist) / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
    return app
