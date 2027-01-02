"""What a display gets. Two builders: the public one is composed from a list of allowed fields, it is not the full one
with something removed, so a field added later is missing in public until somebody allows it."""
import hashlib
import secrets
import time

from .reader import INTERVALS, SEVERITIES

V = 1                            # version of the state, not of the program
NEW_S, ALARM_S, AGAIN_S = 900, 90, 1800
FINDINGS, TOP, SERVICES = 3, 3, 4
RANK = {"critical": 0, "high": 1}
STATE_RANK = {"critical": 0, "off": 1, "high": 2}


def apply(display, remote, controller=None):
    """The display with the settings of the Sentinel that controls it. `public` only ever makes it stricter.
    `controller` is that Sentinel: what it switches off does not silence the alarms of the others (Builder.build)."""
    out = {**display, **{k: v for k, v in remote.items() if k != "public"}, "controller": controller,
           "own_sound": bool(display.get("sound"))}
    if remote.get("public"):
        out["mode"] = "public"
    return out


class Alarms:
    """Which critical findings are new. The first reading of a Sentinel is the starting state, not news."""

    def __init__(self):
        self.seen = {}           # (sentinel, key) -> last time it was in an answer
        self.new = {}            # (sentinel, key) -> when it was first seen as new
        self.started = set()
        # pages remember the number of the alarm they showed: a restarted service must not begin with the same ones
        self.number = secrets.randbelow(10 ** 9)
        self.recent = []         # (number, when, (sentinel, key))

    def update(self, readers, now):
        for reader in readers:
            sid = reader.cfg.id
            read = [(at, v) for k, (at, v) in reader.data.items() if k.startswith("overview:")]
            if not read:
                continue
            # the overview of a language no display uses any more stays for a day: it says nothing about now
            newest = max(at for at, _ in read)
            values = [v for at, v in read if newest - at <= 3 * INTERVALS["overview"]]
            fresh = sid not in self.started
            self.started.add(sid)
            for value in values:
                for f in value["findings"]:
                    ident = (sid, f["key"])
                    # an old finding that only now got into the short list is not news
                    if f["sev"] == "critical" and ident not in self.seen and not fresh and now - (f["since"] or 0) < 3600:
                        self.number += 1
                        self.new[ident] = now
                        self.recent.append((self.number, now, ident))
                    self.seen[ident] = now
        self.seen = {k: t for k, t in self.seen.items() if now - t < AGAIN_S}
        self.new = {k: t for k, t in self.new.items() if now - t < NEW_S}
        self.recent = [r for r in self.recent if now - r[1] < ALARM_S]

    def current(self, sids):
        hits = [r for r in self.recent if r[2][0] in sids]
        return (hits[-1][0], len(hits), hits[-1][2]) if hits else None


class Builder:
    def __init__(self, readers, home=None, page=""):
        self.readers, self.home, self.page = readers, home, page
        self.alarms = Alarms()
        self.salt = secrets.token_bytes(16)         # the fixed random order of machines on a public display

    # ── collecting ─────────────────────────────────────────────────────────
    def _collect(self, sids, lang, now):
        """Everything a full display may show. Only full() and public() decide what leaves."""
        chosen = [r for r in self.readers if r.cfg.id in sids]
        c = {"sentinels": [], "counts": dict.fromkeys(SEVERITIES, 0), "findings": [], "machines": [], "services": [],
             "duty": [], "stale": {}, "have": set(), "blind": False}
        history, attacks, places, countries = [], [], {}, {}
        for i, r in enumerate(chosen):
            status = r.status(now)
            stale_from = r.last_ok if status != "ok" else None
            c["blind"] = c["blind"] or r.part("agents")[0] is None
            c["sentinels"].append({"i": i, "id": r.cfg.id, "status": status, "read": r.last_ok,
                                   "since": r.silent_since if status != "ok" else None})
            for part, interval in INTERVALS.items():
                value, at = r.part(part, lang if part == "overview" else "")
                if value is None:
                    continue
                c["have"].add(part)
                if now - at > max(3 * interval, 90):
                    c["stale"][part] = min(at, c["stale"].get(part, at))
                if part == "overview":
                    for sev in SEVERITIES:
                        c["counts"][sev] += value["counts"][sev]
                    for f in value["findings"]:
                        ident = (r.cfg.id, f["key"])
                        c["findings"].append({**f, "s": i, "ident": ident, "new": ident in self.alarms.new, "stale": stale_from})
                elif part == "agents":
                    c["machines"] += [{**m, "s": i, "stale": stale_from} for m in value]
                elif part == "duty":
                    c["duty"].append({"s": i, **value})
                elif part == "services":
                    c["services"] += [{**s, "s": i} for s in value]
                elif part == "history":
                    history.append(value)
                elif part == "summary":
                    attacks.append(value)
                elif part == "places":
                    for p in value:
                        places.setdefault(p["code"], {**p, "n": 0})["n"] += p["n"]
                elif part == "countries":
                    for p in value:
                        countries[p["country"]] = countries.get(p["country"], 0) + p["n"]
        c["findings"].sort(key=lambda f: (RANK[f["sev"]], not f["new"], -(f["since"] or 0)))
        c["online24"] = _online(history)
        c["attacks"] = None
        if attacks:
            sparks = [a["spark"] for a in attacks if a["spark"]]
            c["attacks"] = {k: sum(a[k] for a in attacks) for k in ("today", "yesterday_same", "last_hour")}
            c["attacks"]["spark"] = [sum(x) for x in zip(*sparks)]
        c["places"] = sorted(places.values(), key=lambda p: -p["n"])[:40]
        c["countries"] = sorted(countries.items(), key=lambda p: -p[1])[:6]
        return c

    @staticmethod
    def _headline(c):
        """The largest thing on the screen. "ok" only when all of the design's conditions hold."""
        states = [s["status"] for s in c["sentinels"]]
        for bad in ("key", "cert", "silent"):
            if bad in states:
                return {"type": bad, "s": states.index(bad), "n": states.count(bad)}
        if c["counts"]["critical"]:
            return {"type": "critical", "n": c["counts"]["critical"]}
        if "waiting" in states or not states:
            return {"type": "waiting", "n": 0}
        offline = sum(m["state"] == "off" for m in c["machines"])
        down = sum(not s["up"] for s in c["services"])
        for kind, n in (("high", c["counts"]["high"]), ("offline", offline), ("service", down)):
            if n:
                return {"type": kind, "n": n}
        # an unread list of machines or an old one must never look like "all is fine"
        if c["blind"] or "agents" in c["stale"] or "services" in c["stale"]:
            return {"type": "waiting", "n": 0}
        return {"type": "ok", "n": 0}

    def _common(self, c, display, now):
        extra = {k: display[k] for k in ("size", "globe", "pulses", "hide") if k in display}
        return {**extra, "v": V, "page": self.page, "mode": display["mode"], "lang": display["lang"], "layout": display["layout"],
                "night": display["night"], "sound": bool(display["sound"]), "weak": bool(display["weak"]),
                "headline": self._headline(c), "counts": c["counts"], "stale": c["stale"]}

    def build(self, display, now=None):
        now = now or time.time()
        self.alarms.update(self.readers, now)
        sids = display["sentinels"].split(",")
        c = self._collect(sids, display["lang"], now)
        others = [s for s in sids if s != display.get("controller")] if display.get("controller") else []
        display = self._others_stay(c, display, others)
        out = (self.full if display["mode"] == "full" else self.public)(c, display, now)
        alarm = self.alarms.current(sids)
        if alarm:
            number, how_many, ident = alarm
            found = next((f for f in c["findings"] if f["ident"] == ident), None)
            if found:
                one = self._full_finding(found) if display["mode"] == "full" else self._public_finding(found)
                out["alarm"] = {"id": number, "n": how_many, "finding": one}
                # the controller's "no sound" is about its own alarms; for the others the display's own setting holds
                if display.get("own_sound") and self.alarms.current(others):
                    out["alarm"]["sound"] = True
        return out

    @staticmethod
    def _others_stay(c, display, others):
        """A panel the controlling Sentinel switched off comes back when another one has trouble to show there,
        with what belongs to the others only. The counts and the headline always cover all of them."""
        c["listed_findings"], c["listed_machines"] = c["findings"], c["machines"]
        hide = list(display.get("hide", ()))
        theirs = {s["i"] for s in c["sentinels"] if s["id"] in others}
        for panel in ("findings", "machines"):
            if panel not in hide:
                continue
            listed = [x for x in c[panel] if x["s"] in theirs]
            if listed if panel == "findings" else any(m["state"] in STATE_RANK for m in listed):
                c[f"listed_{panel}"] = listed
                hide.remove(panel)
        return {**display, "hide": hide} if "hide" in display else display

    # ── full ───────────────────────────────────────────────────────────────
    @staticmethod
    def _full_finding(f):
        return {k: f[k] for k in ("s", "sev", "title", "host", "kind", "since", "new", "stale")}

    def full(self, c, display, now):
        names = {r.cfg.id: r.cfg.name for r in self.readers}
        out = self._common(c, display, now)
        out["home"] = list(self.home) if self.home else None
        out["sentinels"] = [{"name": names[s["id"]], "status": s["status"], "read": _int(s["read"]), "since": _int(s["since"])}
                            for s in c["sentinels"]]
        out["findings"] = [self._full_finding(f) for f in c["listed_findings"][:FINDINGS]]
        if "agents" in c["have"]:
            machines, listed = c["machines"], c["listed_machines"]
            out["machines"] = {
                "online": sum(m["state"] not in ("off", "mute") for m in listed), "total": len(listed),
                "list": [{"name": m["name"], "state": m["state"], "s": m["s"]} for m in listed]}
            out["disks"] = [{"name": f"{m['name']} {m['disk_path']}", "v": m["disk"], "s": m["s"]}
                            for m in _top(machines, "disk")]
            out["temps"] = [{"name": m["name"], "v": m["temp"], "s": m["s"]} for m in _top(machines, "temp")]
        if "services" in c["have"]:
            ordered = sorted(c["services"], key=lambda s: s["up"])
            out["services"] = {"up": sum(s["up"] for s in ordered), "total": len(ordered), "list": ordered[:SERVICES]}
        if c["duty"]:
            out["duty"] = [{k: d[k] for k in ("s", "today", "tomorrow", "nobody", "read")} for d in c["duty"]]
        if c["online24"]:
            out["online24"] = c["online24"]
        if c["attacks"]:
            out["attacks"] = c["attacks"]
        if "places" in c["have"]:
            out["places"] = c["places"]
        if c["countries"]:
            out["countries"] = [{"country": k, "n": n} for k, n in c["countries"]]
        return out

    # ── public: an allow-list ──────────────────────────────────────────────
    @staticmethod
    def _public_finding(f):
        return {"s": f["s"], "sev": f["sev"], "kind": f["kind"], "since": f["since"], "new": f["new"], "stale": _int(f["stale"])}

    def public(self, c, display, now):
        labels = {r.cfg.id: r.cfg.public_name for r in self.readers}
        out = self._common(c, display, now)
        out["sentinels"] = [{"name": labels[s["id"]], "status": s["status"], "read": _int(s["read"]), "since": _int(s["since"])}
                            for s in c["sentinels"]]
        out["findings"] = [self._public_finding(f) for f in c["listed_findings"][:FINDINGS]]
        if "agents" in c["have"]:
            machines = c["machines"]
            listed = sorted(c["listed_machines"], key=lambda m: hashlib.sha256(self.salt + f"{m['s']}/{m['name']}".encode()).digest())
            out["machines"] = {"online": sum(m["state"] not in ("off", "mute") for m in listed), "total": len(listed),
                               "list": [{"state": m["state"]} for m in listed]}
            out["disks"] = [{"v": m["disk"]} for m in _top(machines, "disk")]
            out["temps"] = [{"v": m["temp"]} for m in _top(machines, "temp")]
        if "services" in c["have"]:
            out["services"] = {"up": sum(s["up"] for s in c["services"]), "total": len(c["services"])}
        if c["duty"]:
            out["duty"] = [{"s": d["s"], "filled": bool(d["today"]["names"]) and not d["nobody"], "read": d["read"]}
                           for d in c["duty"]]
        if c["attacks"]:
            out["attacks"] = {k: c["attacks"][k] for k in ("today", "yesterday_same", "last_hour", "spark")}
        if "places" in c["have"]:
            out["places"] = [{k: p[k] for k in ("code", "lat", "lon", "n")} for p in c["places"]]
        return out


def _int(value):
    return None if value is None else int(value)


def _top(machines, what):
    return sorted((m for m in machines if m[what] is not None), key=lambda m: -m[what])[:TOP]


def _online(history):
    """Machines online over 24 h, all Sentinels together; only hours every one of them knows."""
    if not history or not all(history):
        return []
    hours = set.intersection(*(set(h) for h in history))
    return [sum(h[hour] for h in history) for hour in sorted(hours)[-24:]]
