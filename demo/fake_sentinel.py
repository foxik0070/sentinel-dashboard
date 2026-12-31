"""A made-up Sentinel for the demo and the tests: the few addresses the dashboard reads, with invented data."""
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

from aiohttp import web


def iso(minutes_ago=0):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")


HOME_HOSTS = ["web-a", "web-b", "db-01", "db-02", "backup-01", "mail-01", "dns-1", "dns-2", "proxy-1", "git-01", "media",
              "nas-1", "nas-2", "cam-01", "iot-hub", "print", "lab-1", "lab-2", "lab-3", "pve-1", "pve-2", "pve-3", "note-1"]
WORK_HOSTS = (["web1", "web2", "app-01", "app-02", "app-03", "ci-1", "ci-2", "db-10", "db-11", "ldap-1", "ldap-2", "log-1",
               "log-2", "mgmt-1", "mgmt-2", "login-1", "login-2", "login-3", "repo", "mon-1", "mon-2", "gw-1", "gw-2"]
              + [f"build-0{i}" for i in range(1, 5)] + [f"node-0{i}" for i in range(1, 9)] + ["stor-1", "stor-2", "test-1"])
PLACES = [("NL", 52, 5, 96), ("US", 39, -98, 81), ("CN", 33, 104, 62), ("BR", -11, -50, 44), ("VN", 15, 106, 31),
          ("IN", 21, 78, 27), ("RU", 56, 45, 24), ("ID", -7, 110, 19)]
ATTACKS = [14, 9, 11, 8, 6, 10, 12, 17, 21, 19, 24, 31, 27, 18, 16, 22, 29, 35, 26, 20, 17, 15, 23, 21]


class World:
    """What one fake Sentinel says. `old`: only what a real Sentinel of today offers (no places, services, kinds, temps)."""

    def __init__(self, hosts, findings=(), states=None, *, duty=True, alert=True, old=False):
        self.hosts, self.states = list(hosts), dict(states or {})
        self.findings = list(findings)           # (severity, title, host, kind, minutes old)
        self.duty, self.alert, self.old = duty, alert, old
        self.medium, self.low = 6, 11
        self.down = False
        self.settings, self.asked = None, {}       # made in the Displays window; what the display said of itself

    def add(self, severity, title, host, kind):
        self.findings.append((severity, title, host, kind, 0))

    def overview(self):
        items = [{"key": f"{host}|{title}", "host": host, "severity": sev, "text": title, "first_seen": iso(minutes),
                  **({} if self.old else {"kind": kind})} for sev, title, host, kind, minutes in self.findings]
        counts = {s: sum(i["severity"] == s for i in items) for s in ("critical", "high")}
        return {"issues": {"podle_sev": {**counts, "medium": self.medium, "low": self.low}},
                "todo": {"items": items}, "od_posledne": {"polozky": []}}

    def agents(self):
        out = []
        for n, host in enumerate(self.hosts):
            state = self.states.get(host, "ok")
            load = {"disk": 30 + n * 7 % 45, "disk_path": "/"}
            if host in ("db-01", "nas-2", "log-1"):
                load = {"disk": {"db-01": 93, "nas-2": 84, "log-1": 78}[host], "disk_path": {"db-01": "/var", "nas-2": "/data", "log-1": "/srv"}[host]}
            if not self.old:
                load["temp_cpu"] = {"pve-2": 61, "stor-1": 52, "nas-1": 46}.get(host, 38)
            out.append({"hostname": host, "status": "OFFLINE" if state in ("off", "mute") else "ONLINE",
                        "ignore_offline": state == "mute", "category": "server", "load": load,
                        "issues": {"worst": state if state in ("critical", "high") else None}})
        return {"status": "ok", "agents": out}

    def plan(self, month):
        today = date.today()
        month = month or today.isoformat()[:7]

        def one(day, l1, l2):
            return {"day": day.isoformat(), "l1": {"name": l1}, "l2": {"name": l2}, "note": ""}
        days = [one(d, "M. Vzor", "J. Priklad") for d in (today + timedelta(days=1),) if d.isoformat()[:7] == month]
        return {"today": today.isoformat(), "current": one(today, "J. Priklad", "P. Ukazka"), "next": None, "nobody": False,
                "state": "ok", "month": month, "days": days}


def make_app(world, key):
    def guarded(make):
        async def handler(request):
            if world.down:
                return web.Response(status=502)
            if request.headers.get("X-API-Key") != key:
                return web.Response(status=401)
            return make(request)
        return handler

    def view(data):
        def make(request):
            value = data() if callable(data) else data
            if not world.alert or value is None:
                return web.json_response({"code": "unknown_view"}, status=404)
            return web.json_response({"name": "x", "data": value})
        return make

    def duty(request):
        if not world.duty:
            return web.json_response({"error": "not configured"}, status=404)
        return web.json_response(world.plan(request.query.get("month", "")))

    def history(request):
        total = len(world.hosts)
        return web.json_response({"history": [{"ts": iso((23 - i) * 60), "online": total - (2 if i in (6, 7) else 1 if i > 16 else 0),
                                               "total": total} for i in range(24)]})

    views = {
        "summary": {"attacks_today": 412, "attacks_yesterday_same_time": 390, "attacks_last_hour": 21, "spark_24h": ATTACKS},
        "countries": {"days": 7, "rows": [{"country": c, "n": n * 6} for c, _, _, n in PLACES]},
        "places": lambda: None if world.old else {"rows": [{"code": c, "lat": a, "lon": o, "n": n} for c, a, o, n in PLACES]},
        "services": lambda: None if world.old else {"rows": [
            {"name": name, "state": "down" if name == "Zálohování" else "up", "since": datetime.now().timestamp() - 1560,
             "uptime_30d": up} for name, up in [("Web", 99.98), ("Pošta", 99.95), ("Git", 99.99), ("Přihlašování", 100),
                                                ("Zálohování", 99.2), ("DNS", 100)]]},
    }

    def display(request):
        """A Sentinel that has it: the same data in one answer with an ETag."""
        if world.old:
            return web.json_response({"error": "Not found"}, status=404)
        world.asked = dict(request.headers)
        out = {"v": 1, "overview": world.overview(), "agents": world.agents()["agents"],
               "history": json.loads(history(request).text)["history"]}
        for item in out["overview"].get("todo", {}).get("items", []) if isinstance(out["overview"], dict) else []:
            item["id"] = item.pop("key", "")
        if world.duty:
            plan = world.plan("")
            tomorrow = (date.today() + timedelta(days=1)).isoformat()
            days = plan["days"] or world.plan(tomorrow[:7])["days"]
            out["duty"] = {**{k: plan[k] for k in ("today", "current", "nobody", "state")},
                           "tomorrow": next((d for d in days if d["day"] == tomorrow), None)}
        if world.alert:
            for name in ("summary", "countries", "places", "services"):
                data = views[name]
                data = data() if callable(data) else data
                if data is not None:
                    out[name] = data if name == "summary" else data["rows"]
        if world.settings is not None:
            out["settings"] = world.settings
        body = json.dumps(out, sort_keys=True)
        etag = '"%s"' % hashlib.sha256(body.encode()).hexdigest()[:32]
        if request.headers.get("If-None-Match") == etag:
            return web.Response(status=304, headers={"ETag": etag})
        return web.Response(text=body, content_type="application/json", headers={"ETag": etag})

    routes = {
        "/api/overview": lambda r: web.json_response(world.overview()),
        "/api/agents/list": lambda r: web.json_response(world.agents()),
        "/api/duty": duty,
        "/api/health/history": history,
        "/api/display": display,
        **{f"/api/alert/view/{name}": view(data) for name, data in views.items()},
    }
    app = web.Application()
    for path, make in routes.items():
        app.router.add_get(path, guarded(make))
    return app


def demo_worlds(state="normal", old=False):
    """Two Sentinels for the demo: "home" without Alert and "work" with it (or the other way round is as good)."""
    if state == "ok":
        return (World(HOME_HOSTS, states={"note-1": "mute"}, duty=False, old=old),
                World(WORK_HOSTS, alert=False, old=old))
    home = World(HOME_HOSTS, [("critical", "Disk /var je plný na 93 %", "db-01", "disk", 42),
                              ("high", "Záloha je starší než 2 dny", "backup-01", "backup", 300)],
                 {"db-01": "critical", "backup-01": "high", "note-1": "mute"}, duty=False, old=old)
    work = World(WORK_HOSTS, [("critical", "Stroj build-03 neodpovídá", "build-03", "offline", 420),
                              ("high", "Změněné systémové soubory", "app-01", "files", 240),
                              ("high", "Služba nginx se třikrát restartovala", "web2", "service", 360)],
                 {"build-03": "off", "app-01": "high", "web2": "high"}, alert=False, old=old)
    return home, work
