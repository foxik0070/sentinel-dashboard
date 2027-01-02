"""Sentinels that fail in every way, and the time that passes."""
import asyncio
import logging
import time

from aiohttp import web
from aiohttp.test_utils import TestServer

from demo.fake_sentinel import demo_worlds
from sentinel_dashboard import reader as reading
from sentinel_dashboard.config import SentinelConfig
from sentinel_dashboard.reader import DROP_S, REFUSED_S, Sentinel
from tests.conftest import KEY

NOW = 1_900_000_000


class Fake:
    """A Sentinel that answers what the test says."""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    async def __aenter__(self):
        async def handle(request):
            self.asked.append(request.path_qs)
            return await self.answer(request)
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", handle)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()
        import aiohttp
        self.session = aiohttp.ClientSession()
        self.reader = Sentinel(SentinelConfig("s", "S", "P", f"http://127.0.0.1:{self.server.port}", KEY))
        return self

    async def __aexit__(self, *exc):
        await self.session.close()
        await self.server.close()

    async def poll(self, now):
        await self.reader.poll(self.session, now)


GOOD = {"/api/overview": {"issues": {"podle_sev": {"critical": 1}}}, "/api/agents/list": {"agents": []}}


async def good(request):
    if request.path in GOOD:
        return web.json_response(GOOD[request.path])
    return web.json_response({}, status=404)


async def test_one_round_and_the_key_only_in_the_header():
    async with Fake(good) as fake:
        await fake.poll(NOW)
        await fake.poll(NOW + 1)                                        # nothing is due yet
        assert len(fake.asked) == 1 + len(reading.INTERVALS)         # /api/display first: this one has none
        assert not any(KEY in path for path in fake.asked)
        assert fake.reader.status(NOW + 1) == "ok" and set(fake.reader.data) == {"overview:cs", "agents"}


async def test_silent_and_back():
    mode = {"down": False}

    async def answer(request):
        return web.Response(status=503) if mode["down"] else await good(request)
    async with Fake(answer) as fake:
        await fake.poll(NOW)
        mode["down"] = True
        for n in range(1, 4):
            await fake.poll(NOW + 20 * n)
        assert fake.reader.status(NOW + 61) == "silent" and fake.reader.silent_since == NOW
        assert fake.reader.part("overview", "cs")[0]["counts"]["critical"] == 1      # the last data stay
        mode["down"] = False
        await fake.poll(NOW + 200)
        assert fake.reader.status(NOW + 200) == "ok" and fake.reader.silent_since is None


async def test_slow(monkeypatch):
    monkeypatch.setattr(reading, "TIMEOUT_S", 0.2)

    async def answer(request):
        await asyncio.sleep(1)
        return await good(request)
    async with Fake(answer) as fake:
        for n in range(3):
            await fake.poll(NOW + 20 * n)
        assert fake.reader.status(NOW + 40) == "silent"
        assert all("/api/display" in path for path in fake.asked)       # one time limit a round, not eight


async def test_refused_key_is_asked_again_much_later():
    async def answer(request):
        return web.Response(status=401)
    async with Fake(answer) as fake:
        await fake.poll(NOW)
        assert fake.reader.status(NOW) == "key" and len(fake.asked) == 1
        await fake.poll(NOW + REFUSED_S - 1)
        assert len(fake.asked) == 1
        await fake.poll(NOW + REFUSED_S + 1)
        assert len(fake.asked) == 2


async def test_429_waits():
    async def answer(request):
        return web.Response(status=429, headers={"Retry-After": "120"})
    async with Fake(answer) as fake:
        await fake.poll(NOW)
        count = len(fake.asked)
        await fake.poll(NOW + 100)
        assert len(fake.asked) == count
        await fake.poll(NOW + 121)
        assert len(fake.asked) > count


async def test_broken_huge_and_redirect(caplog, monkeypatch):
    monkeypatch.setattr(reading, "MAX_ANSWER", 1000)
    caplog.set_level(logging.WARNING)
    for response in (lambda: web.Response(text="{broken"), lambda: web.Response(text="[" * 100000),
                     lambda: web.json_response({"agents": [], "issues": "x" * 5000}),
                     lambda: web.Response(status=302, headers={"Location": "http://192.0.2.1/"})):
        async def answer(request, response=response):
            return response()
        async with Fake(answer) as fake:
            await fake.poll(NOW)
            assert not fake.reader.data and fake.reader.fails


async def test_old_data_are_dropped():
    async with Fake(good) as fake:
        await fake.poll(NOW)
        fake.reader.due = {k: NOW + 10 * DROP_S for k in fake.reader.due}
        await fake.poll(NOW + DROP_S + 1)
        assert not fake.reader.data and fake.reader.status(NOW + DROP_S + 1) == "silent"


async def test_older_sentinel_has_no_such_parts(setup):
    home, work = demo_worlds(old=True)
    await setup.start(home, work)
    await setup.read()
    assert not {"places", "services"} & {k for r in setup.readers for k in r.data}
    assert all(r.status(r.last_ok) == "ok" for r in setup.readers)


async def test_tomorrow_on_the_last_day_of_a_month():
    async def answer(request):
        if request.path != "/api/duty":
            return await good(request)
        month = request.query.get("month", "2026-12")
        days = [{"day": "2027-01-01", "l1": {"name": "N. Next"}, "l2": None}] if month == "2027-01" else []
        return web.json_response({"today": "2026-12-31", "month": month, "days": days, "current": None,
                                  "nobody": True, "state": "ok"})
    async with Fake(answer) as fake:
        await fake.poll(NOW)
        duty = fake.reader.part("duty")[0]
        assert duty["tomorrow"]["names"] == [("L1", "N. Next")] and duty["nobody"]
        assert any("month=2027-01" in path for path in fake.asked)


async def test_one_reader_whatever_the_number_of_displays(setup):
    home, work = demo_worlds()
    await setup.start(home, work)
    for _ in range(3):
        setup.pair()
    setup.pair(lang="en")
    await setup.read(NOW)
    assert sorted(k for k in setup.readers[0].data if k.startswith("overview")) == ["overview:cs", "overview:en"]


async def test_display_is_one_question_and_an_unchanged_one_keeps_the_data_fresh():
    tags = []

    async def answer(request):
        tags.append(request.headers.get("If-None-Match"))
        if request.headers.get("If-None-Match") == '"a"':
            return web.Response(status=304)
        return web.json_response({"v": 1, "overview": GOOD["/api/overview"], "agents": [], "countries": [], "unread": ["summary"]},
                                 headers={"ETag": '"a"'})
    async with Fake(answer) as fake:
        fake.reader.data["summary"] = (NOW - 5, {"today": 1})           # could not be read now: the last one stays
        fake.reader.data["duty"] = (NOW - 5, {})                        # not in the answer: this Sentinel has none
        await fake.poll(NOW)
        await fake.poll(NOW + 20)
        assert [p.split("?")[0] for p in fake.asked] == ["/api/display"] * 2 and tags == [None, '"a"']
        assert fake.reader.status(NOW + 20) == "ok" and fake.reader.part("overview", "cs")[1] == NOW + 20
        assert fake.reader.part("summary") == ({"today": 1}, NOW - 5)
        assert set(fake.reader.data) == {"overview:cs", "agents", "countries", "summary"}


async def test_an_upgraded_sentinel_is_found(setup):
    home, work = demo_worlds(old=True)
    await setup.start(home, work)
    now = time.time()
    await setup.read(now)
    assert setup.readers[0].old_until == now + reading.OLD_WAY_S and not setup.readers[0].answers
    home.old = False
    await setup.read(now + reading.OLD_WAY_S)
    assert setup.readers[0].answers and "places" not in setup.readers[1].data and "places" in setup.readers[0].data


async def test_display_without_the_machines_is_a_refused_key():
    async def answer(request):
        return web.json_response({"v": 1, "overview": GOOD["/api/overview"]})
    async with Fake(answer) as fake:
        await fake.poll(NOW)
        assert fake.reader.status(NOW) == "key" and not fake.reader.data
