"""An approval of a new display signed by a Sentinel (`/dashboard/approve` there, `dashboard_pair.py`).

Format: `sdp1.<payload>.<signature>`, both base64url, signature = HMAC-SHA256 over `sdp1.<payload>` with the secret shared
with that Sentinel. Whose secret verifies it says which Sentinel approved, and the display gets that one only.
"""
import base64
import hashlib
import hmac
import json
import time

from .store import MODES

MAX_LENGTH = 1024
MAX_AHEAD_S = 600           # Sentinel signs for 3 minutes; the rest is for clocks that differ
TEXTS = ("code", "name", "mode", "lang", "layout", "night", "by")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def verify(assertion, sentinels, now=None):
    """-> (configuration of the approving Sentinel, the signed values) or None."""
    now = now or time.time()
    if not isinstance(assertion, str) or len(assertion) > MAX_LENGTH or not assertion.isascii():
        return None
    parts = assertion.split(".")
    if len(parts) != 3 or parts[0] != "sdp1":
        return None
    body = f"{parts[0]}.{parts[1]}".encode()
    try:
        signature = _unb64(parts[2])
        for s in sentinels:
            if s.secret and hmac.compare_digest(signature, hmac.new(s.secret.encode(), body, hashlib.sha256).digest()):
                p = json.loads(_unb64(parts[1]))
                break
        else:
            return None
        if p["mode"] not in MODES or not all(isinstance(p[k], str) for k in TEXTS) or not all(isinstance(p[k], bool) for k in ("sound", "weak")) \
                or not isinstance(p["exp"], int) or not now < p["exp"] <= now + MAX_AHEAD_S:
            return None
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    return s, p
