"""Being given a Sentinel: who proves it knows what the screen shows may hand over an address and a key.

Two ways, both end in POST /v1/claim. The application scans the QR code: it gets a one-time secret and the fingerprint of
the certificate of this server. Sentinel (web) gets the short code typed by an administrator: before it sends a key it
asks POST /v1/claim/challenge and checks that this server knows the code and that the proof belongs to the certificate it
is connected to, so a machine that only pretends to be a new dashboard gets nothing. The same is in Sentinel
(`dashboard_find.py`); change both together."""
import asyncio
import hashlib
import hmac
import json
import re
import ssl
from urllib.parse import urlsplit, urlunsplit

import aiohttp

ITERATIONS = 200_000            # a code is short: every guess from a recorded proof has to cost this much
SELECTOR = 2                    # characters of the code Sentinel names, so that only its proof has to be computed
MAX_ANSWER, TIMEOUT_S = 2 * 1024 * 1024, 8


class Refused(Exception):
    """The argument names the problem for who hands over."""


def derive(code, salt):
    return hashlib.pbkdf2_hmac("sha256", code.encode(), salt.encode(), ITERATIONS)


def proof(derived, nonce):
    return hmac.new(derived, nonce.encode(), hashlib.sha256).hexdigest()


def normal(url):
    """The same Sentinel written in two ways is one: scheme and host in lower case, without the default port."""
    p = urlsplit(url)
    host = f"[{p.hostname}]" if ":" in p.hostname else p.hostname
    port = "" if p.port in (None, {"https": 443, "http": 80}.get(p.scheme)) else f":{p.port}"
    return urlunsplit((p.scheme, host + port, p.path, "", ""))


def address(url):
    """"https://host[:port][/path]" of a Sentinel; anything else is refused."""
    url = str(url or "").strip().rstrip("/")
    try:
        p = urlsplit(url)
        p.port
    except ValueError:
        raise Refused("address") from None
    if p.scheme != "https" or not p.hostname or p.username is not None or p.query or p.fragment or len(url) > 200 \
            or any(c <= " " or c in '"<>\\' for c in url) or not url.isascii():
        raise Refused("address")
    return normal(url)


def fingerprint(value):
    """SHA-256 of a certificate as 64 hex digits; "AB:CD:…" is accepted too. "" stays."""
    text = str(value or "").replace(":", "").lower()
    if text and not re.fullmatch(r"[0-9a-f]{64}", text):
        raise Refused("fingerprint")
    return text


def handed(body):
    """What is handed over, checked: (url, key, secret for approvals or "", fingerprint or "", name)."""
    url = address(body.get("url"))
    key, approval = str(body.get("key", "")), str(body.get("approval") or "")
    if not re.fullmatch(r"[!-~]{8,200}", key) or approval and not re.fullmatch(r"[!-~]{32,200}", approval):
        raise Refused("key")
    name = re.sub(r"[\x00-\x1f\x7f]+", " ", str(body.get("name") or "")).strip()[:60]
    return url, key, approval, fingerprint(body.get("fingerprint")), name or urlsplit(url).hostname


async def check(url, key, pin, ca_bundle=""):
    """The handed Sentinel answers with this key. -> the fingerprint to pin, "" when its certificate is verified."""
    attempts = [(ssl.create_default_context(cafile=ca_bundle) if ca_bundle else True, "")]
    if pin:                                                     # an own certificate: only exactly that one
        attempts.append((aiohttp.Fingerprint(bytes.fromhex(pin)), pin))
    for context, used in attempts:
        try:
            async with aiohttp.ClientSession(trust_env=False, cookie_jar=aiohttp.DummyCookieJar()) as session:
                async with session.get(url + "/api/display", headers={"X-API-Key": key}, ssl=context, allow_redirects=False,
                                       timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as r:
                    # one read() gives only what has arrived: the answer is collected to its end
                    status, raw = r.status, bytearray()
                    async for chunk in r.content.iter_chunked(65536):
                        raw += chunk
                        if len(raw) > MAX_ANSWER:
                            raise Refused("answer")
        except (aiohttp.ClientConnectorCertificateError, aiohttp.ServerFingerprintMismatch, ssl.SSLError):
            continue
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError):
            raise Refused("unreachable") from None
        if status in (401, 403):
            raise Refused("refused_key")
        try:
            answer = json.loads(raw) if status == 200 else None
        except (ValueError, RecursionError):
            answer = None
        if not isinstance(answer, dict):
            raise Refused("answer")
        return used
    raise Refused("certificate")
