"""One reader for each Sentinel, whatever the number of displays.

Only the fields a wall shows are kept, each forced to its type here; everything else of an answer is dropped at once.
Nothing of an answer is ever written to the log."""
import asyncio
import json
import logging
import re
import ssl
import time
from datetime import date, datetime, timedelta, timezone

import aiohttp

from . import VERSION
from .store import parse_night

log = logging.getLogger("sentinel-dashboard.reader")

TIMEOUT_S, MAX_ANSWER = 10, 2 * 1024 * 1024
SILENT_S, SILENT_FAILS = 60, 3
REFUSED_S = 300                  # a refused key or a bad certificate: ask again much later, not to get the key blocked
DROP_S = 24 * 3600
SEVERITIES = ("critical", "high", "medium", "low")
KINDS = ("disk", "offline", "backup", "service", "vulnerability", "login", "files", "attack", "other")
CARDS_NOT_MACHINES = ("alert", "hw", "overwatch")
# part -> seconds between two questions; "overview" and "agents" are what a Sentinel cannot be without
INTERVALS = {"overview": 20, "agents": 60, "duty": 600, "history": 300, "summary": 30, "countries": 300,
             "places": 300, "services": 60}
REQUIRED = ("overview", "agents")
OLD_WAY_S = 3600                 # a Sentinel without /api/display is asked for it again after this, it may have been upgraded
UNCHANGED = object()             # 304: the answer of /api/display is the same as the last one


class Refused(Exception):
    pass


class BadCertificate(Exception):
    pass


class Absent(Exception):
    """This Sentinel does not have the part (not set up, older version, not allowed to this key)."""


class Busy(Exception):
    def __init__(self, seconds):
        super().__init__(seconds)
        self.seconds = seconds


# ── forcing types ──────────────────────────────────────────────────────────
def num(value, default=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return value if -1e12 < value < 1e12 else default


def count(value):
    return max(0, int(num(value, 0)))


def text(value, limit=120):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", value).strip()[:limit] if isinstance(value, str) else ""


def rows(value, limit=2000):
    return [r for r in value[:limit] if isinstance(r, dict)] if isinstance(value, list) else []


def obj(value):
    return value if isinstance(value, dict) else {}


def unix(value):
    """An ISO time of Sentinel (UTC when it names no zone) as seconds; None when it is not one."""
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return int((t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp())


# ── one parser for each part ───────────────────────────────────────────────
def parse_overview(data):
    issues = obj(obj(data).get("issues"))
    if "podle_sev" not in issues:
        raise ValueError("not an overview")
    found = {}
    # todo: the oldest serious ones; od_posledne: what is new in the last hour
    for item in rows(obj(data.get("todo")).get("items"), 50) + rows(obj(data.get("od_posledne")).get("polozky"), 50):
        key = text(item.get("key") or item.get("id"), 300)
        if key and item.get("severity") in SEVERITIES[:2]:
            found[key] = {"key": key, "host": text(item.get("host"), 60), "title": text(item.get("text"), 160),
                          "sev": item["severity"], "since": unix(item.get("first_seen")),
                          "kind": item.get("kind") if item.get("kind") in KINDS else "other"}
    return {"counts": {s: count(obj(issues["podle_sev"]).get(s)) for s in SEVERITIES}, "findings": list(found.values())}


def parse_agents(data):
    if not isinstance(obj(data).get("agents"), list):
        raise ValueError("not a list of machines")
    out = []
    for a in rows(data["agents"]):
        name = text(a.get("hostname"), 60)
        # not a machine, or one that waits for approval
        if not name or a.get("category") in CARDS_NOT_MACHINES or a.get("approved") in (0, "0", False):
            continue
        load, worst = obj(a.get("load")), obj(a.get("issues")).get("worst")
        if a.get("status") == "ONLINE":
            state = worst if worst in SEVERITIES[:2] else "ok"
        else:
            state = "mute" if a.get("ignore_offline") else "off"
        out.append({"name": name, "state": state, "disk": num(load.get("disk")),
                    "disk_path": text(load.get("disk_path"), 60), "temp": num(load.get("temp_cpu"))})
    return out


def parse_duty(data):
    data = obj(data)

    def one(duty):
        duty = obj(duty)
        names = [text(obj(duty.get(level)).get("name"), 60) for level in ("l1", "l2")]
        note = text(duty.get("note"), 60)            # a note of the day (a holiday) is nobody
        return {"names": [] if note else [(f"L{i + 1}", n) for i, n in enumerate(names) if n], "note": note}

    try:
        tomorrow = (date.fromisoformat(str(data.get("today"))) + timedelta(days=1)).isoformat()
    except ValueError:
        raise ValueError("not a plan of duties") from None
    planned = data["tomorrow"] if "tomorrow" in data else next((d for d in rows(data.get("days"), 40) if d.get("day") == tomorrow), None)
    return {"today": one(data.get("current")), "tomorrow": one(planned), "tomorrow_day": tomorrow,
            "nobody": data.get("nobody") is True, "read": data.get("state") == "ok"}


def parse_history(data):
    hours = {}
    for r in rows(obj(data).get("history"), 3000):
        t, online = unix(r.get("ts")), num(r.get("online"))
        if t and online is not None:
            hours[t // 3600] = int(online)        # the rows come oldest first: the last one of the hour stays
    return hours


def parse_summary(data):
    d = obj(obj(data).get("data"))
    if "attacks_today" not in d:
        raise ValueError("not a summary")
    spark = d.get("spark_24h") if isinstance(d.get("spark_24h"), list) else []
    return {"today": count(d.get("attacks_today")), "yesterday_same": count(d.get("attacks_yesterday_same_time")),
            "last_hour": count(d.get("attacks_last_hour")),
            "spark": [count(x) for x in spark][-24:] if len(spark) >= 24 else []}


def parse_countries(data):
    d = obj(obj(data).get("data"))
    return [{"country": text(r.get("country"), 40), "n": count(r.get("n"))} for r in rows(d.get("rows"), 20)
            if text(r.get("country"), 40)]


def parse_places(data):
    """A view Alert does not have yet (DESIGN, missing 7): country code, rounded position, count for 24 h."""
    out = []
    for r in rows(obj(obj(data).get("data")).get("rows"), 60):
        code, lat, lon = text(r.get("code"), 2).upper(), num(r.get("lat")), num(r.get("lon"))
        if re.fullmatch(r"[A-Z]{2}", code) and lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180:
            out.append({"code": code, "lat": round(lat), "lon": round(lon), "n": count(r.get("n"))})
    return out


def parse_services(data):
    """A view Alert does not have yet (DESIGN, missing 6): name, state, since, uptime."""
    out = []
    for r in rows(obj(obj(data).get("data")).get("rows"), 200):
        out.append({"name": text(r.get("name"), 40), "up": r.get("state") == "up", "since": num(r.get("since")),
                    "uptime": num(r.get("uptime_30d"))})
    return out


PARSERS = {"overview": parse_overview, "agents": parse_agents, "duty": parse_duty, "history": parse_history,
           "summary": parse_summary, "countries": parse_countries, "places": parse_places, "services": parse_services}


def parse_display(data):
    """GET /api/display, everything in one answer: ({part: value}, parts Sentinel could not read this time). Each section
    goes through the parser of the same part asked for alone."""
    data = obj(data)
    if not data.get("v"):
        raise ValueError("not an answer for a display")
    wrap = {"overview": lambda v: v, "duty": lambda v: v, "agents": lambda v: {"agents": v}, "history": lambda v: {"history": v},
            "summary": lambda v: {"data": v}}
    parts = {p: PARSERS[p](wrap.get(p, lambda v: {"data": {"rows": v}})(data[p])) for p in PARSERS if p in data}
    return parts, {p for p in data.get("unread") or [] if p in PARSERS} if isinstance(data.get("unread"), list) else set()


PANELS = ("clock", "findings", "attacks", "duty", "machines", "details")


def parse_settings(value):
    """The settings made for this display in Sentinel: only what is known and well formed. None when there are none to say."""
    if not isinstance(value, dict):
        return None
    out = {}
    if value.get("lang") in ("cs", "en"):
        out["lang"] = value["lang"]
    if value.get("size") in ("larger", "smaller"):
        out["size"] = value["size"]
    out.update({k: value[k] for k in ("globe", "pulses", "weak", "sound") if isinstance(value.get(k), bool)})
    night = value.get("night")
    if night == "off" or isinstance(night, str) and parse_night(night):
        out["night"] = night
    if isinstance(value.get("hide"), list):
        out["hide"] = [p for p in PANELS if p in value["hide"]]
    if value.get("public"):                 # anything that is not plainly "no" hides the names
        out["public"] = True
    return out


class Sentinel:
    def __init__(self, cfg, languages=lambda: {"cs"}):
        self.cfg, self.languages = cfg, languages
        self.controls, self.keep = lambda: True, lambda settings: None       # settings made in this Sentinel
        self.data = {}              # part -> (when it was read, value)
        self.due = {}               # part -> when to ask again
        self.hold = 0               # nothing at all is asked before this (refused key, too many requests)
        self.fails = 0
        self.trouble = ""           # "", "key", "cert"
        self.last_ok = None
        self.started = None
        self.silent_since = None
        self.old_until = 0          # before this the parts are asked for one by one
        self.answers = {}           # language -> the last answer of /api/display and its ETag
        self.ssl = (aiohttp.Fingerprint(bytes.fromhex(cfg.fingerprint)) if cfg.fingerprint
                    else ssl.create_default_context(cafile=cfg.ca_bundle) if cfg.ca_bundle else True)

    def path(self, part, lang, now):
        if part == "overview":
            since = datetime.fromtimestamp(now - 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
            return "/api/overview", {"lang": lang, "since": since}
        if part == "agents":
            return "/api/agents/list", {}
        if part == "duty":
            return "/api/duty", {}
        if part == "history":
            return "/api/health/history", {"days": "1"}
        return f"/api/alert/view/{part}", {}

    async def fetch(self, session, path, params, tag=None, extra=None):
        """The JSON of an answer. `tag`: {"etag"} of the answer before; UNCHANGED when it still holds, else the new one is put in."""
        headers = {"X-API-Key": self.cfg.key, **(extra or {})}
        if tag and tag.get("etag"):
            headers["If-None-Match"] = tag["etag"]
        async with session.get(self.cfg.url + path, params=params, headers=headers,
                               allow_redirects=False, ssl=self.ssl,
                               timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as r:
            if r.status == 304 and "If-None-Match" in headers:
                return UNCHANGED
            if r.status == 401:
                raise Refused()
            if r.status in (400, 403, 404):
                raise Absent(r.status)
            if r.status == 429:
                after = r.headers.get("Retry-After", "")
                raise Busy(min(int(after), 3600) if after.isdigit() else 60)
            if r.status != 200:
                raise ValueError(f"HTTP {r.status}")
            body = bytearray()
            async for chunk in r.content.iter_chunked(65536):
                body += chunk
                if len(body) > MAX_ANSWER:
                    raise ValueError("the answer is too long")
            if tag is not None:
                tag["etag"] = r.headers.get("ETag", "")
        return json.loads(bytes(body))

    async def _duty(self, session, now):
        data = await self.fetch(session, *self.path("duty", "", now))
        duty = parse_duty(data)
        month = str(data.get("month", ""))
        if duty["tomorrow_day"][:7] != month:            # the last day of a month: tomorrow is in the next plan
            path, _ = self.path("duty", "", now)
            later = await self.fetch(session, path, {"month": duty["tomorrow_day"][:7]})
            duty["tomorrow"] = parse_duty({**obj(later), "today": data.get("today")})["tomorrow"]
        return duty

    def _read_ok(self, now):
        self.fails, self.trouble, self.last_ok, self.silent_since = 0, "", now, None

    def _take(self, parts, unread, lang, now):
        for part in INTERVALS:
            name = f"overview:{lang}" if part == "overview" else part
            if part in parts:
                self.data[name] = (now, parts[part])
            elif part not in unread:            # this Sentinel or this key does not have it
                self.data.pop(name, None)
        self._read_ok(now)

    async def _display(self, session, now):
        """The one answer with everything, for each language of a display. False when this Sentinel has no such address."""
        for lang in sorted(self.languages() or {"cs"}):
            name = f"display:{lang}"
            if self.due.get(name, 0) > now:
                continue
            self.due[name] = now + INTERVALS["overview"]
            last = self.answers.get(lang)
            tag = {"etag": last[0] if last else ""}
            try:
                # told to Sentinel so that its window can say whose settings count; it changes nothing here
                about = {"X-Dashboard-Version": VERSION, "X-Display-Controls": "1" if self.controls() else "0"}
                data = await self.fetch(session, "/api/display", {"lang": lang}, tag, about)
                if data is not UNCHANGED:
                    settings = parse_settings(obj(data).get("settings"))
                    if settings is not None:
                        self.keep(settings)
                    last = self.answers[lang] = (tag["etag"], *parse_display(data))
                _etag, parts, unread = last
                if not all(p in parts for p in REQUIRED):
                    self._stop("key", now)              # the account of the key may not see what a wall cannot be without
                    return True
                self._take(parts, unread, lang, now)
            except Refused:
                self._stop("key", now)
                return True
            except (aiohttp.ClientConnectorCertificateError, aiohttp.ServerFingerprintMismatch):
                self._stop("cert", now)
                return True
            except Absent:
                self.old_until = now + OLD_WAY_S
                self.answers.clear()
                return False
            except Busy as e:
                self.hold = self.due[name] = now + e.seconds
                return True
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, RecursionError) as e:
                log.warning("%s: the state was not read (%s)", self.cfg.id, type(e).__name__)
                self.answers.pop(lang, None)
                self.fails += 1
                return True
        return True

    def _drop_old(self, now):
        for name, (at, _) in list(self.data.items()):
            if now - at > DROP_S:
                del self.data[name]

    async def poll(self, session, now=None):
        """Asks for every part that is due. Never raises for what a Sentinel does."""
        now = now or time.time()
        self.started = self.started or now
        if now < self.hold:
            return
        if now >= self.old_until and await self._display(session, now):
            self._drop_old(now)
            return
        parts = [(p, lang) for p in INTERVALS
                 for lang in (sorted(self.languages() or {"cs"}) if p == "overview" else [""])]
        for part, lang in parts:
            name = f"{part}:{lang}" if lang else part
            if self.due.get(name, 0) > now:
                continue
            self.due[name] = now + INTERVALS[part]
            try:
                if part == "duty":
                    value = await self._duty(session, now)
                else:
                    value = PARSERS[part](await self.fetch(session, *self.path(part, lang, now)))
            except Refused:
                self._stop("key", now)
                break
            except (aiohttp.ClientConnectorCertificateError, aiohttp.ServerFingerprintMismatch):
                self._stop("cert", now)
                break
            except Absent as e:
                if part in REQUIRED:
                    if e.args[0] == 403:
                        self._stop("key", now)
                        break
                    self.fails += 1
                    continue
                self.data.pop(name, None)
                self.due[name] = now + max(INTERVALS[part], REFUSED_S)
                continue
            except Busy as e:              # the limit is of the key, not of one address
                self.hold = now + e.seconds
                self.due[name] = self.hold
                break
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, RecursionError) as e:
                log.warning("%s: %s was not read (%s)", self.cfg.id, part, type(e).__name__)
                if part in REQUIRED:
                    self.fails += 1
                    if part == "overview":
                        break                   # it does not answer: do not wait for seven more time limits
                continue
            self.data[name] = (now, value)
            if part == "overview":
                self._read_ok(now)
        self._drop_old(now)

    def _stop(self, trouble, now):
        if self.trouble != trouble:
            log.warning("%s: %s", self.cfg.id, "the key is refused" if trouble == "key" else "the certificate is wrong")
        self.trouble = trouble
        self.silent_since = self.silent_since or self.last_ok or now
        self.hold = now + REFUSED_S
        self.due.clear()             # then everything is asked again, the overview first

    def status(self, now):
        """"ok", "waiting" (just started), "silent", "key" or "cert"."""
        if self.trouble:
            return self.trouble
        since = self.last_ok or self.started or now
        if self.fails >= SILENT_FAILS or now - since > SILENT_S:
            self.silent_since = self.silent_since or since
            return "silent"
        return "ok" if self.last_ok else "waiting"

    def part(self, part, lang=""):
        """(value, read at) or (None, None)."""
        at, value = self.data.get(f"{part}:{lang}" if lang else part, (None, None))
        if value is None and part == "overview":            # a language nobody asked for yet
            at, value = next((v for k, v in self.data.items() if k.startswith("overview:")), (None, None))
        return value, at

    async def run(self):
        async with aiohttp.ClientSession(trust_env=False, cookie_jar=aiohttp.DummyCookieJar()) as session:
            while True:
                try:
                    await self.poll(session)
                except Exception as e:                      # noqa: BLE001 - a reader must not die
                    log.error("%s: reading failed (%s)", self.cfg.id, type(e).__name__)
                await asyncio.sleep(1)
