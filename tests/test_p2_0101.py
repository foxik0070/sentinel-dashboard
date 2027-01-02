"""Findings of the audit of 2027.01.001."""
import asyncio
import json
import os
import time
from pathlib import Path

import aiohttp
import pytest

from demo.fake_sentinel import demo_worlds
from sentinel_dashboard import app as dashboard
from sentinel_dashboard import claim, config
from sentinel_dashboard.reader import Sentinel
from sentinel_dashboard.state import Alarms
from tests.browser import CHROME
from tests.conftest import KEY
from tests.test_claim import offer, sentinel  # noqa: F401 - the fixture with a made-up Sentinel
from tests.test_page import READY, TV, UP, show, shown
from tests.test_state import built, quiet


# ── alarms ─────────────────────────────────────────────────────────────────
async def test_the_number_of_an_alarm_is_not_repeated_after_a_restart(setup):
    """A page shows an alarm when its number differs from the last one it has shown."""
    home, work = demo_worlds()
    await built(setup, home, work)
    work.add("critical", "first", "web1", "attack")
    before = (await built(setup))["alarm"]["id"]
    setup.builder.alarms = Alarms()                 # what a new process has
    await built(setup)
    work.add("critical", "second", "web1", "attack")
    assert (await built(setup))["alarm"]["id"] != before


async def test_a_language_no_display_uses_does_not_keep_findings_seen(setup):
    await setup.start(quiet())
    world_reader, alarms = setup.readers[0], setup.builder.alarms
    finding = {"key": "k", "sev": "critical", "since": None}
    start = time.time()

    def read(lang, now, *findings):
        world_reader.data[f"overview:{lang}"] = (now, {"findings": list(findings)})
        alarms.update(setup.readers, now)

    read("en", start, finding)                      # the display is English and the finding is open
    for minute in range(1, 61):                     # then it is Czech, and the finding is solved
        read("cs", start + 60 * minute)
    finding["since"] = int(start) + 3600
    read("cs", start + 3660, finding)
    assert alarms.current(["s0"])


async def test_a_silent_sentinel_keeps_its_findings_seen(setup):
    await setup.start(quiet())
    alarms, start = setup.builder.alarms, time.time()
    setup.readers[0].data["overview:cs"] = (start, {"findings": [{"key": "k", "sev": "critical", "since": int(start)}]})
    for minute in range(0, 61):
        alarms.update(setup.readers, start + 60 * minute)
    assert ("s0", "k") in alarms.seen and alarms.current(["s0"]) is None


# ── the limit of wrong attempts ────────────────────────────────────────────
async def test_wrong_claims_at_once_are_limited_and_block_nobody(setup, sentinel, monkeypatch):  # noqa: F811
    url, pin = sentinel
    monkeypatch.setattr(dashboard, "WRONG_S", 0.5)
    await setup.start()
    a = await offer(setup)
    started = time.monotonic()
    attack = [setup.client.post("/v1/claim", json={"code": "AAAAAAAA"}, headers={"X-Forwarded-For": "192.0.2.1"})
              for _ in range(25)]
    statuses = sorted(r.status for r in await asyncio.gather(*attack))
    assert statuses == [403] * 10 + [429] * 15
    assert time.monotonic() - started < 3               # the slow answers do not wait for one another
    body = {"url": url, "key": "linked~key~000000", "fingerprint": pin, "code": a["code"]}
    assert (await setup.client.post("/v1/claim", json=body)).status == 200


@pytest.mark.parametrize("path,body", [("/v1/claim/challenge", {"nonce": "n" * 24, "selector": "AA"}),
                                       ("/v1/approve", {"assertion": "sdp1.x.y"})])
async def test_attempts_at_once_are_counted_before_the_body_is_read(setup, path, body):
    await setup.start()

    async def slowly():                     # every request is past its start before the first body is there
        await asyncio.sleep(0.3)
        yield json.dumps(body).encode()
    answers = await asyncio.gather(*(setup.client.post(path, data=slowly(), headers={"Content-Type": "application/json"})
                                     for _ in range(25)))
    assert [r.status for r in answers].count(429) == 15


async def test_what_succeeds_is_not_counted(setup, sentinel):  # noqa: F811
    url, pin = sentinel
    await setup.start()
    a = await offer(setup)
    body = {"url": url, "key": "linked~key~000000", "fingerprint": pin, "code": a["code"]}
    assert (await setup.client.post("/v1/claim", json=body)).status == 200
    assert not setup.app[dashboard.REFUSED]


# ── small things ───────────────────────────────────────────────────────────
async def test_another_certificate_than_the_pinned_one_is_said_so(sentinel, tmp_path):  # noqa: F811
    url, _ = sentinel
    for old_way in (False, True):
        reader = Sentinel(config.SentinelConfig("s0", "x", "y", url, KEY, fingerprint="0" * 64))
        reader.old_until = time.time() + 1000 if old_way else 0
        async with aiohttp.ClientSession() as session:
            await reader.poll(session)
        assert reader.status(time.time()) == "cert"


def test_labels_of_a_public_display_stay_different():
    row = {"id": "linked-1", "name": "a", "url": "https://one.example.org", "key": "k" * 8, "ca_bundle": "", "secret": "",
           "fingerprint": ""}
    cfg = config.Config()
    rows = [row, {**row, "id": "linked-2"}]
    config.add_linked(cfg, rows)
    cfg.sentinels[:] = cfg.sentinels[1:]                  # the first one is handed over again
    config.add_linked(cfg, rows[:1])
    assert sorted(s.public_name for s in cfg.sentinels) == ["Sentinel 1", "Sentinel 2"]


def test_one_sentinel_written_in_two_ways_is_one_address():
    assert claim.address("HTTPS://Sentinel.Example.org:443/") == claim.address("https://sentinel.example.org")
    assert claim.address("https://sentinel.example.org:8443/Path") == "https://sentinel.example.org:8443/Path"
    assert claim.address("https://[2001:DB8::1]:443") == "https://[2001:db8::1]"


SURROGATE = b'"\\ud800"'


@pytest.mark.parametrize("path,body,headers", [
    ("/v1/pair/poll", b'{"poll": ' + SURROGATE + b'}', {}),
    ("/v1/claim", b'{"code": ' + SURROGATE + b'}', {}),
    ("/v1/claim", b'{"secret": ' + SURROGATE + b'}', {}),
    ("/v1/pair/poll", b"{}", {"Content-Type": "application/json; charset=nonsense"}),
    ("/v1/claim", b"{}", {"Content-Type": "application/json; charset=nonsense"}),
    ("/v1/claim/challenge", b"{}", {"Content-Type": "application/json; charset=nonsense"}),
    ("/v1/approve", b"{}", {"Content-Type": "application/json; charset=nonsense"}),
])
async def test_nonsense_is_a_bad_request_not_an_error(setup, monkeypatch, path, body, headers):
    monkeypatch.setattr(dashboard, "WRONG_S", 0)
    await setup.start()
    await offer(setup)
    r = await setup.client.post(path, data=body, headers={"Content-Type": "application/json", **headers})
    assert r.status in (400, 403, 410) and "Content-Security-Policy" in r.headers


@pytest.mark.parametrize("request_of", [
    b"POST /v1/pair HTTP/1.1\r\nHost: x\r\nUser-Agent: \xff\r\nContent-Length: 0\r\n",
    b"GET /v1/state HTTP/1.1\r\nHost: x\r\nCookie: display=\xff\r\n",
    b"POST /v1/claim/challenge HTTP/1.1\r\nHost: \xff\r\nContent-Type: application/json\r\nContent-Length: 53\r\n",
])
async def test_headers_that_are_no_text_are_no_error(setup, request_of):
    await setup.start()
    reader, writer = await asyncio.open_connection("127.0.0.1", setup.client.server.port)
    body = b'{"nonce":"nnnnnnnnnnnnnnnnnnnnnnnn","selector":"AA"}'.ljust(53) if b"challenge" in request_of else b""
    writer.write(request_of + b"Connection: close\r\n\r\n" + body)
    status = (await reader.readline()).split()[1]
    writer.close()
    assert status in (b"200", b"400", b"401")


async def test_the_language_follows_the_sentinel_that_still_exists(setup):
    await setup.start(*demo_worlds())
    _, display = setup.pair()
    setup.store.db.execute("UPDATE displays SET sentinels = 'gone,s0' WHERE id = ?", (display["id"],))
    setup.store.keep_remote("s0", {"lang": "en"})
    assert setup.readers[0].languages() == {"en"}


# ── the page ───────────────────────────────────────────────────────────────
@pytest.mark.skipif(not CHROME, reason="no Chrome")
@pytest.mark.parametrize("size", [TV, UP], ids=["wide", "upright"])
async def test_while_a_sentinel_is_added_an_alarm_is_said_over_that_screen(setup, size):
    home, work = demo_worlds()
    chrome, options = await show(setup, size, (home, work), sound=True)
    async with chrome as page:
        await shown(setup, page, options)
        await page.evaluate("window.tones = 0; window.AudioContext = class { constructor() { window.tones++; throw new Error(); } }; 1")
        await page.evaluate("addSentinel(); 1")
        await page.wait("!!document.querySelector('.pair button.back') && !!document.querySelector('.pair .code')")
        await page.evaluate("answered = 0; ask(); 1")
        await page.wait("Date.now() - answered < 5000", 10)
        assert not await page.evaluate("!!document.querySelector('.alarm')")
        work.add("critical", "Fresh", "web1", "attack")
        for reader in setup.readers:
            reader.due.clear()
        await setup.read()
        await page.evaluate("ask(); 1")
        await page.wait("!!document.querySelector('.alarm') && window.tones === 1", 15)
        assert await page.evaluate("document.querySelectorAll('.pair .code, .pair button.back, .alarm').length") == 3
        # nothing of the adding screen that has to be read or pressed is under the banner
        assert await page.evaluate("[...document.querySelectorAll('.pair .code, .pair .qr, .pair button.back')].every("
                                   "e => e.getBoundingClientRect().top >= document.querySelector('.alarm').getBoundingClientRect().bottom)")
        # the tallest form of the adding screen, with the QR code of a dashboard on a network address
        await page.evaluate("offerScreen(tr('addSentinel'), ...claimContent({ qr: 'https://192.0.2.5:5059/p#v=1&s=' + 'a'.repeat(32) "
                            "+ '&c=ABCDEFGH', code: 'ABCD-EFGH' }), document.querySelector('.pair button.back')); 1")
        await asyncio.sleep(1.5)
        await page.screenshot(Path(os.environ.get("SHOTS", setup.tmp_path)) / f"add-qr-{size[0]}.png")
        top, bottom, edge, height = await page.evaluate(
            "[document.querySelector('.pair h2').getBoundingClientRect().top, document.querySelector('.pair button').getBoundingClientRect().bottom, "
            "document.querySelector('.alarm').getBoundingClientRect().bottom, innerHeight]")
        assert top >= edge and bottom <= height
        # drawn again by the next answer: still one banner, still the adding screen
        await page.evaluate("render(); render(); 1")
        assert await page.evaluate("document.querySelectorAll('.alarm').length === 1 && !!document.querySelector('.pair')")
        await page.evaluate("document.querySelector('.pair button.back').click()")
        await page.wait("!document.querySelector('.pair') && document.body.innerText.includes('Fresh')", 15)
        assert page.errors == []


@pytest.mark.skipif(not CHROME, reason="no Chrome")
async def test_the_page_is_loaded_again_only_when_the_service_answers(setup):
    chrome, options = await show(setup, TV)
    async with chrome as page:
        await shown(setup, page, options)
        await page.wait(READY)
        # the service behind a proxy is away: the page that works stays
        await page.evaluate("window.mark = 1; window.real = window.fetch; window.fetch = async () => ({ ok: false, status: 502 }); "
                            "failed('x'); reload(); 1")
        await asyncio.sleep(1)
        assert await page.evaluate("window.mark") == 1
        await page.evaluate("window.fetch = window.real; reloading = false; reload(); 1")
        await page.wait("window.mark === undefined && !!document.querySelector('.hd')", 20)
