"""An approval signed by a Sentinel: what it may pair, and everything it is refused for."""
import base64
import hashlib
import hmac
import json
import time

import pytest

from demo.fake_sentinel import demo_worlds
from sentinel_dashboard import app as dashboard
from sentinel_dashboard import config

from .browser import CHROME, browser
from .conftest import cookie

SECRETS = ("a~" * 20, "b~" * 20)


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def sign(code, secret=SECRETS[0], **change):
    payload = {"code": code.replace("-", ""), "name": "Office TV", "mode": "full", "lang": "en", "layout": "auto",
               "night": "off", "sound": False, "weak": False, "by": "boss", "exp": int(time.time()) + 180, **change}
    body = "sdp1." + b64(json.dumps(payload).encode())
    return body + "." + b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())


async def start(setup, secrets_of=SECRETS):
    await setup.start(*demo_worlds()[:2])
    cfg = setup.app[dashboard.CFG]
    for sentinel, secret in zip(cfg.sentinels, secrets_of):
        sentinel.secret = secret


async def ask(setup):
    r = await setup.client.post("/v1/pair", headers={"User-Agent": "TestTV/1"})
    return await r.json()


async def post(setup, path, assertion, **headers):
    return await setup.client.post(path, json={"assertion": assertion}, headers=headers)


async def test_shows_who_asks_and_pairs_only_that_sentinel(setup):
    await start(setup)
    asked = await ask(setup)
    assert asked["sentinel"] is True
    token = sign(asked["code"], SECRETS[1])
    shown = await (await post(setup, "/v1/approve", token)).json()
    assert shown["sentinel"] == "Práce" and shown["mode"] == "full" and shown["by"] == "boss"
    assert shown["display"]["browser"] == "TestTV/1" and shown["display"]["address"] == "127.0.0.1"
    assert setup.store.displays() == []                      # looking pairs nothing
    assert (await post(setup, "/v1/approve/confirm", token)).status == 200
    r = await setup.client.post("/v1/pair/poll", json={"poll": asked["poll"]})
    key = r.cookies["display"].value
    [row] = setup.store.displays()
    assert row["sentinels"] == "s1" and row["approved_by"] == "boss@s1"
    await setup.read()
    state = await (await setup.client.get("/v1/state", headers=cookie(key))).json()
    assert [s["name"] for s in state["sentinels"]] == ["Práce"]
    # the same approval again, before and after the display took its key
    assert (await post(setup, "/v1/approve/confirm", token)).status == 403
    assert len(setup.store.displays()) == 1


async def test_replay_before_the_display_took_its_key(setup):
    await start(setup)
    token = sign((await ask(setup))["code"])
    assert (await post(setup, "/v1/approve/confirm", token)).status == 200
    assert (await post(setup, "/v1/approve/confirm", token)).status == 403


@pytest.mark.parametrize("make", [
    lambda code: sign(code, "c~" * 20),                          # another secret
    lambda code: sign(code, exp=int(time.time()) - 1),           # expired
    lambda code: sign(code, exp=int(time.time()) + 3600),        # signed for too long
    lambda code: sign("ZZZZZZZZ"),                               # no display waits with it
    lambda code: sign(code, mode="root"),
    lambda code: sign(code, sound="yes"),
    lambda code: sign(code)[:-2],
    lambda code: "sdp1." + sign(code, mode="public").split(".")[1] + "." + sign(code).split(".")[2],      # changed after signing
    lambda code: "sdp1.x.y",
    lambda code: 5,
])
async def test_refused(setup, make):
    await start(setup)
    token = make((await ask(setup))["code"])
    for path in ("/v1/approve", "/v1/approve/confirm"):
        assert (await post(setup, path, token)).status in (403, 409)
    assert setup.store.displays() == []


async def test_without_a_secret_nothing_is_approved(setup):
    await start(setup, ("", ""))
    asked = await ask(setup)
    assert asked["sentinel"] is False
    assert (await post(setup, "/v1/approve/confirm", sign(asked["code"], ""))).status == 403


async def test_another_site_and_too_many_attempts(setup):
    await start(setup)
    token = sign((await ask(setup))["code"])
    assert (await post(setup, "/v1/approve/confirm", token, **{"Sec-Fetch-Site": "cross-site"})).status == 403
    assert setup.store.displays() == []
    for _ in range(10):
        assert (await post(setup, "/v1/approve", "sdp1.x.y")).status == 403
    assert (await post(setup, "/v1/approve/confirm", token)).status == 429


def test_secrets_in_the_configuration(tmp_path):
    (tmp_path / "key").write_text("test~key~0000000\n")
    (tmp_path / "secret").write_text(SECRETS[0] + "\n")
    (tmp_path / "short").write_text("short~secret\n")

    def load(*secret_files):
        text = f"[dashboard]\ndata_dir = {tmp_path}\n"
        for n, name in enumerate(secret_files):
            text += (f"[sentinel:s{n}]\nname = S\nurl = https://sentinel.example.org\nkey_file = {tmp_path}/key\n"
                     f"secret_file = {tmp_path}/{name}\n")
        (tmp_path / "c.conf").write_text(text)
        return config.load(tmp_path / "c.conf")

    assert load("secret").sentinels[0].secret == SECRETS[0]
    for wrong in (("short",), ("missing",), ("secret", "secret")):
        with pytest.raises(config.ConfigError):
            load(*wrong)


@pytest.mark.skipif(not CHROME, reason="no Chrome")
async def test_page_shows_the_qr_code_and_the_confirmation_pairs(setup):
    await start(setup)
    url = str(setup.client.make_url("/")).replace("127.0.0.1", "localhost")          # the cookie is Secure
    async with browser(url, setup.tmp_path / "chrome", 1920, 1080) as page:
        await page.wait("!!document.querySelector('canvas.qr')")
        assert page.errors == []
        code = await page.evaluate("document.querySelector('.code').textContent")
        await page.evaluate(f"location.href = '/approve#{sign(code)}'")
        await page.wait("!!document.querySelector('#box button')")
        assert code in await page.text()
        assert await page.evaluate("location.hash") == "" and setup.store.displays() == []
        await page.evaluate("document.querySelector('#box button').click()")
        await page.wait("!document.querySelector('#box button')")
        assert [d["approved_by"] for d in setup.store.displays()] == ["boss@s0"]
        assert page.errors == []
