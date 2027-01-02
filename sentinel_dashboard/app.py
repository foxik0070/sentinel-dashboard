"""The web side: the page, pairing of a display and its state. A display only asks; nothing is pushed to it."""
import asyncio
import hashlib
import ipaddress
import json
import logging
import re
import secrets
import time
from pathlib import Path

from aiohttp import web

from . import VERSION, approval, claim, config, lan
from .reader import Sentinel
from .state import Builder, apply
from .store import ADDED, CODE_S, CONSOLE, MAX_LINKED, Store, StoreError, network

log = logging.getLogger("sentinel-dashboard")

STATIC = Path(__file__).resolve().parent / "static"
FILES = {"app.css": "text/css", "app.js": "text/javascript", "globe.js": "text/javascript", "i18n.js": "text/javascript",
         "world.js": "text/javascript", "icon.svg": "image/svg+xml",
         "qrcode.min.js": "text/javascript", "approve.js": "text/javascript", "approve.css": "text/css",
         "claim.js": "text/javascript",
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
MAX_REFUSED = 10                 # wrong approvals and claims a minute for one network
WRONG_S = 1                      # a wrong claim answers slowly
ADD = web.AppKey("add", object)              # starts to read a Sentinel that was just handed over
CLAIMING = web.AppKey("claiming", asyncio.Lock)
DERIVING = web.AppKey("deriving", asyncio.Lock)   # one proof at a time: never more than one core
FINGERPRINT = web.AppKey("fingerprint", str)      # of the own certificate, "" without tls
ANNOUNCER = web.AppKey("announcer", object)
DERIVED = web.AppKey("derived", dict)             # (code, salt) -> key of the proof
HOST = re.compile(r"(\[[0-9A-Fa-f:]+\]|[A-Za-z0-9.-]{1,253})(:[0-9]{1,5})?")


def page_version():
    """Changes whenever a file of the page changes: a display then loads the new one by itself."""
    digest = hashlib.sha256()
    for name in ("index.html", "approve.html", "claim.html", *FILES):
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


def _clean(value):
    """Text of a header or cookie that can be hashed and stored: bytes that are no UTF-8 are replaced."""
    return value.encode(errors="replace").decode()


def _display(request):
    display = request.app[STORE].check(_clean(request.cookies.get(COOKIE, "")))
    if not display:
        raise web.HTTPUnauthorized(text="not paired")
    return display


def _effective(request, display):
    """The display with what the Sentinel that controls it says."""
    store = request.app[STORE]
    known = {s.id for s in request.app[CFG].sentinels}
    first = store.first(display["sentinels"], known)
    return apply(display, store.remote(first), first)


def _unreachable(*args, **kwargs):
    raise OSError("not reachable from the network")


async def index(request):
    return web.Response(body=(STATIC / "index.html").read_bytes(), content_type="text/html", charset="utf-8")


async def static(request):
    name = request.match_info["name"]
    if name not in FILES:
        raise web.HTTPNotFound()
    return web.FileResponse(STATIC / name, headers={"Content-Type": FILES[name]})


async def state(request):
    display = _display(request)
    request.app[STORE].seen(display, address(request), _clean(request.headers.get("X-Page", "")))
    body = json.dumps(request.app[BUILDER].build(_effective(request, display)), separators=(",", ":"), ensure_ascii=False).encode()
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


def _proxied(request):
    """A trusted proxy passed the request on: its name and certificate are the ones a browser sees."""
    try:
        peer = ipaddress.ip_address(request.remote or "")
    except ValueError:
        return False
    return "X-Forwarded-For" in request.headers and any(peer in net for net in request.app[CFG].trusted_proxies)


def advertised(request):
    """-> (address of this dashboard as a phone reaches it or "", fingerprint to pin or "")."""
    cfg, host = request.app[CFG], request.host
    if not HOST.fullmatch(host):
        return "", ""
    name = (host[1:].split("]")[0] if host.startswith("[") else host.split(":")[0]).lower()
    local = name in ("localhost", "::1") or name.startswith("127.")
    if _proxied(request) or not cfg.tls:
        return ("" if local else f"https://{host}"), ""
    if local:                                   # the screen of this machine: others come by its network address
        ip = lan.address()
        return (f"https://{ip}:{cfg.port}" if ip else ""), request.app[FINGERPRINT]
    return f"https://{host}", request.app[FINGERPRINT]


def _claim_offer(request, adds=""):
    """A new code, with the secret for the QR code, for a screen that waits for a Sentinel."""
    secret = secrets.token_urlsafe(24)
    code, poll = request.app[STORE].open_code(address(request), browser=_clean(request.headers.get("User-Agent", "")),
                                              secret=secret, adds=adds)
    url, pin = advertised(request)
    qr = f"{url}/p#v=1&s={secret}&c={code}" + (f"&fp={pin}" if pin else "") if url else ""
    return {"code": f"{code[:4]}-{code[4:]}", "poll": poll, "expires_in": CODE_S, "claim": True, "qr": qr}


async def pair_open(request):
    _same_origin(request)
    if not request.app[CFG].sentinels:
        offer = _claim_offer(request)
        if request.app[CFG].claim_from_console:     # the code of this screen hands nothing over: only the console's does
            offer.update(console=True, qr="")
        return web.json_response(offer)
    code, poll = request.app[STORE].open_code(address(request), browser=_clean(request.headers.get("User-Agent", "")))
    return web.json_response({"code": f"{code[:4]}-{code[4:]}", "poll": poll, "expires_in": CODE_S, "claim": False,
                              "sentinel": any(s.secret for s in request.app[CFG].sentinels)})


async def add_open(request):
    """A paired full display asks for one more Sentinel; nobody else in the network can."""
    _same_origin(request)
    display = _display(request)
    if _effective(request, display)["mode"] != "full":
        raise web.HTTPForbidden(text="a public display adds nothing")
    if len(request.app[STORE].linked()) >= MAX_LINKED:
        raise web.HTTPConflict(text="no more Sentinels")
    return web.json_response(_claim_offer(request, display["id"]))


async def pair_poll(request):
    _same_origin(request)
    try:                                    # LookupError: also a charset nobody knows
        token = str((await request.json())["poll"])
        token.encode()
    except (ValueError, LookupError, TypeError, RecursionError):
        raise web.HTTPBadRequest(text="bad request") from None
    key = request.app[STORE].poll(token)
    if key is None:
        raise web.HTTPGone(text="the code has expired")
    if not key:
        return web.json_response({"waiting": True}, status=202)
    if key == ADDED:
        return web.json_response({"added": True})
    response = web.json_response({"paired": True})
    _set_cookie(response, key)
    return response


async def approve_page(request):
    return web.Response(body=(STATIC / "approve.html").read_bytes(), content_type="text/html", charset="utf-8")


def _limited(request):
    """Counts an attempt at once, before anything is waited for: requests sent together see one another. Too many of them
    end with 429 for that network only: a limit for all together would let anybody lock the owner out.
    -> a function that takes the attempt back when it was right."""
    now, refused, who = time.monotonic(), request.app[REFUSED], network(address(request))
    for old in [a for a, times in refused.items() if now - times[-1] >= 60]:
        del refused[old]
    recent = [t for t in refused.get(who, []) if now - t < 60]
    if len(recent) >= MAX_REFUSED:
        raise web.HTTPTooManyRequests(text="too many attempts", headers={"Retry-After": "60"})

    refused[who] = [*recent, now]

    def forgive():
        times = refused.get(who, [])
        if now in times:
            times.remove(now)
        if not times:
            refused.pop(who, None)
    return forgive


async def _approval(request):
    """The signed approval of a request, checked, with the display that waits for it."""
    _same_origin(request)
    forgive = _limited(request)
    try:
        assertion = (await request.json())["assertion"]
    except (ValueError, LookupError, TypeError, RecursionError):
        raise web.HTTPBadRequest(text="bad request") from None
    found = approval.verify(assertion, request.app[CFG].sentinels)
    waiting = found and request.app[STORE].waiting(found[1]["code"])
    if not waiting:
        raise web.HTTPForbidden(text="the approval is not valid")
    forgive()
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


# ── being given a Sentinel (claim.py) ─────────────────────────────────────
async def _json(request):
    try:
        body = await request.json()
        json.dumps(body, ensure_ascii=False).encode()      # half a surrogate pair cannot be stored or hashed
    except (ValueError, LookupError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="bad request")
    return body


async def claim_page(request):
    return web.Response(body=(STATIC / "claim.html").read_bytes(), content_type="text/html", charset="utf-8")


async def claim_challenge(request):
    """Proof that this server knows a code that waits, bound to the certificate the asker sees."""
    _same_origin(request)
    _limited(request)                       # every challenge counts: it is what a guesser would record
    body = await _json(request)
    nonce, selector = str(body.get("nonce", "")), str(body.get("selector", "")).upper()
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,100}", nonce) or len(selector) != claim.SELECTOR:
        raise web.HTTPBadRequest(text="bad request")
    own = "" if _proxied(request) else request.app[FINGERPRINT]
    salt = f"fp:{own}" if own else f"host:{request.host.lower()}"
    if len(salt) > 260 or not salt.isprintable():
        raise web.HTTPBadRequest(text="bad request")
    claimed, console = bool(request.app[CFG].sentinels), request.app[CFG].claim_from_console
    waiting = [code for code, adds, address in request.app[STORE].open_codes()
               if adds or not claimed and (not console or address == CONSOLE)]
    derived, proofs = request.app[DERIVED], []
    async with request.app[DERIVING]:
        for old in [k for k in derived if k[0] not in waiting or len(derived) > 100]:
            del derived[old]
        for code in [c for c in waiting if c.startswith(selector)][:3]:
            if (code, salt) not in derived:
                derived[code, salt] = await asyncio.get_running_loop().run_in_executor(None, claim.derive, code, salt)
            proofs.append(claim.proof(derived[code, salt], nonce))
    return web.json_response({"proofs": proofs, "bound": "fp" if own else "host"})


async def claim_take(request):
    _same_origin(request)
    forgive = _limited(request)
    body = await _json(request)
    store, cfg = request.app[STORE], request.app[CFG]
    proof = {"code": str(body.get("code") or ""), "secret": str(body.get("secret") or "")}

    def usable():
        row = store.claimable(**proof)
        if row and (row["adds"] or not cfg.sentinels and (not cfg.claim_from_console or row["address"] == CONSOLE)):
            return row
    if not usable():                        # slow for who guesses, outside the lock: the others do not wait for it
        await asyncio.sleep(WRONG_S)
        raise web.HTTPForbidden(text="the code is not valid")      # one answer for every reason
    async with request.app[CLAIMING]:       # a code is used once, also by two at the same moment
        if not usable():
            raise web.HTTPForbidden(text="the code is not valid")
        try:
            url, key, approve_secret, pin, name = claim.handed(body)
            linked = {r["id"]: claim.normal(r["url"]) for r in store.linked()}
            if any(claim.normal(s.url) == url and s.id not in linked for s in cfg.sentinels):
                raise claim.Refused("known")            # a Sentinel of the file is changed in the file
            if len(linked) >= MAX_LINKED and url not in linked.values():
                raise claim.Refused("many")
            pin = await claim.check(url, key, pin)
        except claim.Refused as e:
            return web.json_response({"error": str(e)}, status=502)
        # the Sentinel was asked for seconds: a code that ended meanwhile stores nothing, one that holds is used as of now
        now = time.time()
        row = store.claimable(**proof, now=now)
        if not row:
            raise web.HTTPForbidden(text="the code is not valid")
        sid = request.app[ADD](name, url, "", key, approve_secret, pin)
        code = row["code"]
        if row["adds"]:
            store.added(code, row["adds"], sid, now)
        elif row["address"] == CONSOLE:
            store.drop_codes()              # no screen waits for this code; the screens ask anew
        else:
            lang = body.get("lang")
            store.approve(code, name=store.waiting(code, now)["address"], mode="full", sentinels=[sid],
                          lang=lang if lang in ("cs", "en") else "cs", approved_by=f"claim@{sid}", now=now)
            store.drop_other_codes(code)
    forgive()
    log.info("Sentinel %s handed over by %s (%s)", sid, address(request), url)
    return web.json_response({"linked": name})


async def page_error(request):
    """A page that broke says so once; at most one line a minute for a display."""
    display = _display(request)
    last = request.app[ERRORS]
    if time.monotonic() - last.get(display["id"], -60) >= 60:
        last[display["id"]] = time.monotonic()
        message = re.sub(r"[^ -~]", "?", (await request.text())[:200])
        log.warning("display %s: error in the page: %s", display["id"], message)
    return web.Response(status=204)


def create(cfg, store=None, readers=None, run_readers=True, announcer=None):
    own = lan.certificate(cfg.data_dir)[2] if cfg.tls else ""
    store = store or Store(cfg.database)
    added = config.add_linked(cfg, store.linked())
    if readers is None:
        readers = [Sentinel(s, store.languages) for s in cfg.sentinels]
    else:
        readers += [Sentinel(s, store.languages) for s in added]
    app = web.Application(middlewares=[headers], client_max_size=4096)
    app[CFG], app[STORE], app[ERRORS], app[REFUSED], app[DERIVED] = cfg, store, {}, {}, {}
    app[FINGERPRINT], app[CLAIMING], app[DERIVING] = own, asyncio.Lock(), asyncio.Lock()
    # only a dashboard that others can reach is announced
    reachable = cfg.tls and not ipaddress.ip_address(cfg.listen).is_loopback
    app[ANNOUNCER] = announcer or (lan.Announcer(cfg.port) if reachable else lan.Announcer(cfg.port, _unreachable))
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
    app.router.add_post("/v1/add", add_open)
    app.router.add_get("/p", claim_page)
    app.router.add_post("/v1/claim/challenge", claim_challenge)
    app.router.add_post("/v1/claim", claim_take)
    tasks = []

    def settings_of(reader):
        sid = reader.cfg.id
        reader.controls = lambda: store.controls(sid, {s.id for s in cfg.sentinels})
        reader.keep = lambda settings: store.keep_remote(sid, settings)
        reader.languages = lambda: store.languages({s.id for s in cfg.sentinels})
    for reader in readers:
        settings_of(reader)

    def add(name, url, ca_bundle, key, secret, pin=""):
        old = next((r for r in store.linked() if claim.normal(r["url"]) == url), None)
        ids = {s.id for s in cfg.sentinels} | {r["id"] for r in store.linked()}
        ids |= store.used_ids()
        sid = old["id"] if old else next(f"linked-{n}" for n in range(1, 10000) if f"linked-{n}" not in ids)
        store.link(sid, name, url, ca_bundle, key, secret, pin)
        if old:                                     # linked again: the reader of the old key goes
            cfg.sentinels[:] = [s for s in cfg.sentinels if s.id != sid]
            for i, reader in enumerate(readers):
                if reader.cfg.id == sid:
                    del readers[i]
                    if run_readers:
                        tasks.pop(i).cancel()
                    break
        reader = Sentinel(config.add_linked(cfg, [r for r in store.linked() if r["id"] == sid])[0], store.languages)
        settings_of(reader)
        readers.append(reader)
        if run_readers:
            tasks.append(asyncio.create_task(reader.run()))
        return sid
    app[ADD] = add

    async def reading(app):
        if run_readers:
            tasks.extend(asyncio.create_task(r.run()) for r in readers)      # in the order of `readers`

        async def watch():                  # new findings are noticed also when no display asks
            while True:
                app[BUILDER].alarms.update(readers, time.time())
                app[ANNOUNCER].set(True)     # always: a television may look for a paired dashboard too
                await asyncio.sleep(5)
        watcher = asyncio.create_task(watch())
        yield
        for task in (*tasks, watcher):
            task.cancel()
        await asyncio.gather(*tasks, watcher, return_exceptions=True)
        app[ANNOUNCER].set(False)
        store.close()

    app.cleanup_ctx.append(reading)
    log.info("Sentinel Dashboard %s, %d Sentinel(s)", VERSION, len(readers))
    return app
