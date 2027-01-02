"""Handing a Sentinel to a dashboard: who may, once, and what nobody else in the network can do."""
import hashlib
import shutil
import ssl
import subprocess

import pytest
from aiohttp.test_utils import TestServer

from demo.fake_sentinel import demo_worlds, make_app
from sentinel_dashboard import app as dashboard
from sentinel_dashboard import claim, config, lan
from sentinel_dashboard.store import CODE_S, MAX_CODES, Store, StoreError, network
from tests.browser import CHROME, browser
from tests.conftest import cookie

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl makes the test certificate")
KEY, SECRET = "linked~key~000000", "s~" * 20


@pytest.fixture
async def sentinel(tmp_path):
    """A made-up Sentinel with a certificate of its own. -> (its address, the fingerprint)"""
    cert, key, pin = lan.certificate(str(tmp_path / "far"))
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(cert, key)
    server = TestServer(make_app(demo_worlds("normal", None)[0], KEY), host="127.0.0.1")
    await server.start_server(ssl=context)
    yield f"https://localhost:{server.port}", pin
    await server.close()


def secret_of(offer):
    return offer["qr"].split("#v=1&s=")[1].split("&")[0]


async def offer(setup, host="dashboard.example.org"):
    r = await setup.client.post("/v1/pair", headers={"Host": host})
    assert r.status == 200
    return await r.json()


def handover(url, pin, **more):
    return {"url": url, "key": KEY, "approval": SECRET, "fingerprint": pin, "name": "Home", "lang": "en", **more}


async def test_application_way(setup, sentinel):
    url, pin = sentinel
    await setup.start()
    other = await offer(setup)
    a = await offer(setup)
    assert a["claim"] and a["qr"].startswith("https://dashboard.example.org/p#v=1&s=") and a["code"].replace("-", "") in a["qr"]
    r = await setup.client.post("/v1/claim", json=handover(url, pin, secret=secret_of(a)))
    assert r.status == 200 and await r.json() == {"linked": "Home"}
    row = setup.store.linked()[0]
    assert (row["url"], row["key"], row["secret"], row["fingerprint"]) == (url, KEY, SECRET, pin)
    # the browser that showed the code is the display, the other one asks anew
    r = await setup.client.post("/v1/pair/poll", json={"poll": a["poll"]})
    assert r.status == 200 and "display=dev_" in r.headers["Set-Cookie"]
    assert (await setup.client.post("/v1/pair/poll", json={"poll": other["poll"]})).status == 410
    assert setup.store.displays()[0]["mode"] == "full" and setup.store.displays()[0]["lang"] == "en"
    # used up, and a claimed dashboard is not claimed again
    assert (await setup.client.post("/v1/claim", json=handover(url, pin, secret=secret_of(a)))).status == 403
    later = await offer(setup)
    assert later["claim"] is False
    assert (await setup.client.post("/v1/claim", json=handover(url, pin, code=later["code"]))).status == 403


async def test_one_more_only_from_the_paired_display(setup, sentinel, tmp_path):
    url, pin = sentinel
    await setup.start()
    a = await offer(setup)
    await setup.client.post("/v1/claim", json=handover(url, pin, secret=secret_of(a)))
    r = await setup.client.post("/v1/pair/poll", json={"poll": a["poll"]})
    key = r.headers["Set-Cookie"].split("display=")[1].split(";")[0]
    assert (await setup.client.post("/v1/add")).status == 401
    assert (await setup.client.post("/v1/add", headers={**cookie(key), "Sec-Fetch-Site": "cross-site"})).status == 403
    more = await (await setup.client.post("/v1/add", headers={**cookie(key), "Host": "dashboard.example.org"})).json()
    second = url.replace("localhost", "127.0.0.1")
    r = await setup.client.post("/v1/claim", json=handover(second, pin, code=more["code"], name="Work"))
    assert r.status == 200
    assert (await (await setup.client.post("/v1/pair/poll", json={"poll": more["poll"]})).json()) == {"added": True}
    assert setup.store.displays()[0]["sentinels"] == "linked-1,linked-2" and len(setup.store.displays()) == 1
    public, _ = setup.pair("public")
    assert (await setup.client.post("/v1/add", headers=cookie(public))).status == 403


async def test_what_is_refused(setup, sentinel):
    url, pin = sentinel
    await setup.start()
    a = await offer(setup)
    proof = {"secret": secret_of(a)}
    for body, problem in ((handover("http://localhost:1", pin), "address"), (handover(url, "00"), "fingerprint"),
                          (handover(url, ""), "certificate"), (handover(url, "0" * 64), "certificate"),
                          (handover(url, pin, key="x~" * 10), "refused_key"), (handover("https://localhost:9", pin), "unreachable")):
        r = await setup.client.post("/v1/claim", json={**body, **proof})
        assert (r.status, (await r.json())["error"]) == (502, problem), body
    assert not setup.store.linked()
    assert (await setup.client.post("/v1/claim", json=handover(url, pin, **proof))).status == 200      # still usable


async def test_guessing_blocks_only_the_guesser(setup, sentinel, monkeypatch):
    url, pin = sentinel
    monkeypatch.setattr(dashboard, "WRONG_S", 0)
    await setup.start()
    a = await offer(setup)
    for n in (1, 2, 3, 4):
        attacker = {"X-Forwarded-For": f"192.0.2.{n}"}
        codes = [(await setup.client.post("/v1/claim", json={"code": "AAAAAAAA"}, headers=attacker)).status for _ in range(12)]
        assert codes == [403] * 10 + [429] * 2
        for _ in range(3):
            assert (await setup.client.post("/v1/pair", headers=attacker)).status == 200
    assert (await setup.client.post("/v1/claim", json=handover(url, pin, secret=secret_of(a)))).status == 200


def test_nobody_is_refused_a_code(tmp_path):
    store = Store(str(tmp_path / "d.db"))
    for address in ("192.0.2.1", "192.0.2.1", "192.0.2.2", "192.0.2.2", "192.0.2.3"):
        store.open_code(address, now=1000)
    mine, poll = store.open_code("192.0.2.99", now=1001)
    adding, add_poll = store.open_code("192.0.2.99", now=1001, adds="d1")
    for n in range(300):                       # one machine with a whole IPv6 /64 is one asker
        store.open_code(f"2001:db8::{n:x}", now=1002)
    assert store.poll(poll, now=1003) == "" and len(store.open_codes(now=1003)) == 9
    for n in range(300):                       # very many addresses: the table stays bounded
        store.open_code(f"198.51.{n // 250}.{n % 250}", now=1004)
    assert len(store.open_codes(now=1005)) <= MAX_CODES + 1 and store.poll(add_poll, now=1005) == ""
    with pytest.raises(StoreError):
        store.approve("AAAAAAAA", name="x", mode="full", sentinels=["a"], now=1005)
    store.close()
    assert network("2001:db8:0:1:aaaa::1") == network("2001:db8:0:1:bbbb::2") != network("2001:db8:0:2::1")
    assert network("::ffff:192.0.2.1") == "192.0.2.1"


async def test_challenge_proves_the_code_and_the_certificate(tmp_path):
    cfg = config.Config(data_dir=str(tmp_path), tls=True, listen="127.0.0.1")
    app = dashboard.create(cfg, run_readers=False)
    pin = app[dashboard.FINGERPRINT]
    server = TestServer(app, host="127.0.0.1")
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(tmp_path / "tls-cert.pem", tmp_path / "tls-key.pem")
    await server.start_server(ssl=context)
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"https://localhost:{server.port}"
        fp = aiohttp.Fingerprint(bytes.fromhex(pin))
        a = await (await session.post(url + "/v1/pair", ssl=fp)).json()
        code = a["code"].replace("-", "")
        assert f"&fp={pin}" in a["qr"]
        nonce = "n" * 24
        r = await (await session.post(url + "/v1/claim/challenge", json={"nonce": nonce, "selector": code[:2]}, ssl=fp)).json()
        assert r == {"bound": "fp", "proofs": [claim.proof(claim.derive(code, f"fp:{pin}"), nonce)]}
        other = "AA" if code[:2] != "AA" else "BB"
        r = await (await session.post(url + "/v1/claim/challenge", json={"nonce": nonce, "selector": other}, ssl=fp)).json()
        assert r["proofs"] == []
    await server.close()


def test_certificate_is_kept_and_the_announcer_runs_one_process(tmp_path):
    cert, key, pin = lan.certificate(str(tmp_path))
    assert lan.certificate(str(tmp_path)) == (cert, key, pin)
    assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(open(cert).read())).hexdigest() == pin
    started = []

    class Fake:
        def __init__(self, command, **_):
            started.append(command)
            self.ended = False

        def poll(self):
            return 0 if self.ended else None

        def terminate(self):
            self.ended = True

        def wait(self):
            pass

    announcer = lan.Announcer(5059, Fake)
    for on in (True, True, False, False, True):
        announcer.set(on)
    assert len(started) == 2 and started[0][-2:] == ["_sentinel-dashboard._tcp", "5059"]
    missing = lan.Announcer(5059, lambda *a, **k: subprocess.Popen(["/nowhere"]))
    missing.set(True)
    missing.set(True)
    assert missing.missing
    missing.start = Fake                                # avahi-utils installed while the dashboard runs
    missing.set(True)
    assert missing.process is not None


def test_new_settings(tmp_path):
    (tmp_path / "c").write_text("[dashboard]\nlisten = 0.0.0.0\ntls = on\nlocal_port = 5159\n")
    cfg = config.load(str(tmp_path / "c"))
    assert cfg.tls and cfg.local_port == 5159
    assert config.Config().tls is False                 # a configuration from before stays behind its proxy


@pytest.mark.skipif(not CHROME, reason="needs Chrome or Chromium")
async def test_first_screen_in_a_browser(setup, sentinel, tmp_path):
    url, pin = sentinel
    await setup.start()
    async with browser(str(setup.client.make_url("/")).replace("127.0.0.1", "localhost"), tmp_path / "chrome", 1920, 1080) as page:
        await page.wait("!!document.querySelector('.pair canvas') || !!document.querySelector('.pair .code')")
        code = await page.evaluate("document.querySelector('.pair .code').textContent")
        r = await setup.client.post("/v1/claim", json=handover(url, pin, code=code))
        assert r.status == 200
        await page.wait("!!document.querySelector('.hd .add')")
        await page.evaluate("document.querySelector('.hd .add').click()")
        await page.wait("!!document.querySelector('.pair button.back') && !!document.querySelector('.pair .code')")
        await page.evaluate("document.querySelector('.pair button.back').click()")
        await page.wait("!!document.querySelector('.hd .add')")
        assert not page.errors


async def test_a_code_that_ends_while_the_sentinel_is_asked(setup, sentinel, monkeypatch):
    url, pin = sentinel
    await setup.start()
    a = await offer(setup)
    check = claim.check

    async def slow(*args):
        found = await check(*args)
        setup.store.db.execute("UPDATE codes SET expires = 0")
        return found
    monkeypatch.setattr(claim, "check", slow)
    assert (await setup.client.post("/v1/claim", json=handover(url, pin, secret=secret_of(a)))).status == 403
    assert not setup.store.linked() and not setup.store.displays() and not setup.app[dashboard.CFG].sentinels
    monkeypatch.setattr(claim, "check", check)
    later = await offer(setup)
    assert later["claim"] is True                            # it can be handed over again
    assert (await setup.client.post("/v1/claim", json=handover(url, pin, secret=secret_of(later)))).status == 200


def test_a_code_used_at_its_last_moment_is_still_collected(tmp_path):
    store = Store(str(tmp_path / "d.db"))
    code, poll = store.open_code("192.0.2.1", now=1000)
    store.approve(code, name="x", mode="full", sentinels=["a"], now=1000 + CODE_S - 1)
    assert store.poll(poll, now=1000 + CODE_S + 20).startswith("dev_")
    store.close()


async def test_console_code_hands_over_the_first_one(setup, sentinel):
    url, pin = sentinel
    await setup.start()
    setup.app[dashboard.CFG].claim_from_console = True
    screen = await offer(setup)
    code = setup.store.console_code()
    r = await setup.client.post("/v1/claim", json=handover(url, pin, code=code))
    assert r.status == 200, await r.text()
    assert setup.store.linked()[0]["url"] == url and not setup.store.displays()
    # the screen asks again and is then paired the usual way
    assert (await setup.client.post("/v1/pair/poll", json={"poll": screen["poll"]})).status == 410
    assert (await offer(setup))["claim"] is False
