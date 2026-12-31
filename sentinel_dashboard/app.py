"""The web side: the page, pairing of a display and its state. A display only asks; nothing is pushed to it."""
import asyncio
import hashlib
import ipaddress
import json
import logging
import re
import time
from pathlib import Path

from aiohttp import web

from . import VERSION, approval
from .reader import Sentinel
from .state import Builder
from .store import CODE_S, Store, StoreError

log = logging.getLogger("sentinel-dashboard")

STATIC = Path(__file__).resolve().parent / "static"
FILES = {"app.css": "text/css", "app.js": "text/javascript", "globe.js": "text/javascript", "i18n.js": "text/javascript",
         "world.js": "text/javascript", "icon.svg": "image/svg+xml",
         "qrcode.min.js": "text/javascript", "approve.js": "text/javascript", "approve.css": "text/css",
         "fonts/Roboto-Regular.ttf": "font/ttf", "fonts/Roboto-Medium.ttf": "font/ttf",
         "fonts/Roboto-Bold.ttf": "font/ttf"}
COOKIE, COOKIE_S = "display", 400 * 24 * 3600
HEADERS = {"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}

STORE = web.AppKey("store", Store)
BUILDER = web.AppKey("builder", Builder)
CFG = web.AppKey("cfg", object)
ERRORS = web.AppKey("errors", dict)
REFUSED = web.AppKey("refused", dict)
MAX_REFUSED = 10                 # wrong approvals a minute for an address


def page_version():
    """Changes whenever a file of the page changes: a display then loads the new one by itself."""
    digest = hashlib.sha256()
    for name in ("index.html", "approve.html", *FILES):
        digest.update((STATIC / name).read_bytes())
    return digest.hexdigest()[:12]


def address(request):
    """The address of the display; X-Forwarded-For counts only when a trusted proxy sent it."""
    peer = request.remote or ""
    trusted = request.app[CFG].trusted_proxies
    try:
        if any(ipaddress.ip_address(peer) in net for net in trusted):
            forwarded = request.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
            if forwarded:
                return str(ipaddress.ip_address(forwarded))
    except ValueError:
        pass
    return peer


def _set_cookie(response, key):
    response.set_cookie(COOKIE, key, max_age=COOKIE_S, path="/v1/", httponly=True, secure=True, samesite="Strict")


@web.middleware
async def headers(request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as e:
        e.headers.update(HEADERS)
        raise
    response.headers.update(HEADERS)
    return response


def _display(request):
    display = request.app[STORE].check(request.cookies.get(COOKIE))
    if not display:
        raise web.HTTPUnauthorized(text="not paired")
    return display


async def index(request):
    return web.Response(body=(STATIC / "index.html").read_bytes(), content_type="text/html", charset="utf-8")


async def static(request):
    name = request.match_info["name"]
    if name not in FILES:
        raise web.HTTPNotFound()
    return web.FileResponse(STATIC / name, headers={"Content-Type": FILES[name]})


async def state(request):
    display = _display(request)
    request.app[STORE].seen(display, address(request), request.headers.get("X-Page", ""))
    body = json.dumps(request.app[BUILDER].build(display), separators=(",", ":"), ensure_ascii=False).encode()
    etag = f'"{hashlib.sha256(body).hexdigest()[:24]}"'
    if request.headers.get("If-None-Match") == etag:
        response = web.Response(status=304)
    else:
        response = web.Response(body=body, content_type="application/json")
        _set_cookie(response, request.cookies[COOKIE])
    response.headers["ETag"] = etag
    return response


def _same_origin(request):
    if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
        raise web.HTTPForbidden(text="another site")


async def pair_open(request):
    _same_origin(request)
    try:
        code, poll = request.app[STORE].open_code(address(request), browser=request.headers.get("User-Agent", ""))
    except StoreError as e:
        raise web.HTTPTooManyRequests(text=str(e), headers={"Retry-After": "60"}) from None
    return web.json_response({"code": f"{code[:4]}-{code[4:]}", "poll": poll, "expires_in": CODE_S,
                              "sentinel": any(s.secret for s in request.app[CFG].sentinels)})


async def pair_poll(request):
    _same_origin(request)
    try:
        token = str((await request.json())["poll"])
    except (ValueError, KeyError, TypeError, RecursionError):
        raise web.HTTPBadRequest(text="bad request") from None
    key = request.app[STORE].poll(token)
    if key is None:
        raise web.HTTPGone(text="the code has expired")
    if not key:
        return web.json_response({"waiting": True}, status=202)
    response = web.json_response({"paired": True})
    _set_cookie(response, key)
    return response


async def approve_page(request):
    return web.Response(body=(STATIC / "approve.html").read_bytes(), content_type="text/html", charset="utf-8")


async def _approval(request):
    """The signed approval of a request, checked, with the display that waits for it."""
    _same_origin(request)
    now, refused, who = time.monotonic(), request.app[REFUSED], address(request)
    for old in [a for a, times in refused.items() if now - times[-1] >= 60]:
        del refused[old]
    recent = [t for t in refused.get(who, []) if now - t < 60]
    if len(recent) >= MAX_REFUSED:
        raise web.HTTPTooManyRequests(text="too many attempts", headers={"Retry-After": "60"})
    try:
        assertion = (await request.json())["assertion"]
    except (ValueError, KeyError, TypeError, RecursionError):
        raise web.HTTPBadRequest(text="bad request") from None
    found = approval.verify(assertion, request.app[CFG].sentinels)
    waiting = found and request.app[STORE].waiting(found[1]["code"])
    if not waiting:
        refused[who] = [*recent, now]
        raise web.HTTPForbidden(text="the approval is not valid")
    return (*found, waiting)


async def approve_show(request):
    sentinel, signed, waiting = await _approval(request)
    code = signed["code"]
    return web.json_response({**{k: signed[k] for k in approval.TEXTS}, "code": f"{code[:4]}-{code[4:]}",
                              "sound": signed["sound"], "weak": signed["weak"], "sentinel": sentinel.name, "display": waiting})


async def approve_confirm(request):
    sentinel, signed, _ = await _approval(request)
    try:
        display = request.app[STORE].approve(
            signed["code"], name=signed["name"], mode=signed["mode"], sentinels=[sentinel.id], lang=signed["lang"],
            layout=signed["layout"], night=signed["night"], sound=signed["sound"], weak=signed["weak"],
            approved_by=f"{signed['by']}@{sentinel.id}")
    except StoreError as e:
        raise web.HTTPConflict(text=str(e)) from None
    log.info("display %s approved by %r from Sentinel %s (%s)", display, signed["by"], sentinel.id, signed["mode"])
    return web.json_response({"paired": display})


async def page_error(request):
    """A page that broke says so once; at most one line a minute for a display."""
    display = _display(request)
    last = request.app[ERRORS]
    if time.monotonic() - last.get(display["id"], -60) >= 60:
        last[display["id"]] = time.monotonic()
        message = re.sub(r"[^ -~]", "?", (await request.text())[:200])
        log.warning("display %s: error in the page: %s", display["id"], message)
    return web.Response(status=204)


def create(cfg, store=None, readers=None, run_readers=True):
    store = store or Store(cfg.database)
    readers = readers or [Sentinel(s, store.languages) for s in cfg.sentinels]
    app = web.Application(middlewares=[headers], client_max_size=4096)
    app[CFG], app[STORE], app[ERRORS], app[REFUSED] = cfg, store, {}, {}
    app[BUILDER] = Builder(readers, cfg.home, page_version())
    app.router.add_get("/", index)
    app.router.add_get("/static/{name:.+}", static)
    app.router.add_get("/v1/state", state)
    app.router.add_post("/v1/pair", pair_open)
    app.router.add_post("/v1/pair/poll", pair_poll)
    app.router.add_post("/v1/error", page_error)
    app.router.add_get("/approve", approve_page)
    app.router.add_post("/v1/approve", approve_show)
    app.router.add_post("/v1/approve/confirm", approve_confirm)

    async def reading(app):
        tasks = [asyncio.create_task(r.run()) for r in readers] if run_readers else []

        async def watch():                  # new findings are noticed also when no display asks
            while True:
                app[BUILDER].alarms.update(readers, time.time())
                await asyncio.sleep(5)
        tasks.append(asyncio.create_task(watch()))
        yield
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        store.close()

    app.cleanup_ctx.append(reading)
    log.info("Sentinel Dashboard %s, %d Sentinel(s)", VERSION, len(readers))
    return app
