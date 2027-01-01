import logging

import pytest

from demo.fake_sentinel import demo_worlds
from sentinel_dashboard.store import MAX_CODES, Store, StoreError, parse_night
from tests.conftest import cookie


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "d.db"))
    yield s
    s.close()


def approve(store, code, **options):
    return store.approve(code, **{"name": "tv", "mode": "full", "sentinels": ["a"], **options})


def test_code_is_used_once_and_expires(store):
    code, poll = store.open_code("192.0.2.1", now=1000)
    assert len(code) == 8 and not set(code) & set("0O1IL")
    assert store.poll(poll, now=1001) == ""                        # waiting
    approve(store, f"{code[:4].lower()}-{code[4:].lower()}", now=1002)
    with pytest.raises(StoreError):
        approve(store, code, now=1003)
    key = store.poll(poll, now=1004)
    assert store.check(key)["name"] == "tv"
    assert store.poll(poll, now=1005) is None                      # the key is given once
    late, late_poll = store.open_code("192.0.2.1", now=2000)
    with pytest.raises(StoreError):
        approve(store, late, now=2601)
    assert store.poll(late_poll, now=2601) is None


def test_keys(store):
    keys = []
    for n in range(2):
        code, poll = store.open_code(f"192.0.2.{n}")
        approve(store, code)
        keys.append(store.poll(poll))
    first, second = (k.split("_", 2) for k in keys)
    assert store.check(f"dev_{first[1]}_{second[2]}") is None      # the secret of another display
    for wrong in ("", None, "dev_x", keys[0] + "x", "key_" + keys[0][4:], f"dev_{first[1]}_"):
        assert store.check(wrong) is None
    assert all(k.split("_", 2)[2] not in str(store.displays()) for k in keys)       # only the hash is stored
    assert store.revoke(first[1]) and store.check(keys[0]) is None and store.check(keys[1])


def test_limits(store):
    codes = [store.open_code("192.0.2.1", now=100 + i)[0] for i in range(4)]        # reloaded: the old ones are replaced
    assert store.db.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 2
    with pytest.raises(StoreError):
        approve(store, codes[0], now=105)
    for n in range(2, 2 + MAX_CODES - 2):
        store.open_code(f"192.0.2.{n}", now=110)
    assert store.open_code("192.0.2.99", now=111)                   # full: nobody is refused, see test_claim
    assert store.db.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == MAX_CODES


@pytest.mark.parametrize("options", [{"mode": ""}, {"mode": "both"}, {"sentinels": []}, {"lang": "de"}, {"night": "22"}])
def test_approval_needs_every_choice(store, options):
    code, _ = store.open_code("192.0.2.1")
    with pytest.raises(StoreError):
        approve(store, code, **options)


def test_night_hours():
    assert parse_night("22-6") == (22, 6) and parse_night("off") == ()
    assert parse_night("25-6") is None and parse_night("6-6") is None and parse_night("x") is None


async def test_pairing_over_the_web(setup):
    await setup.start(*demo_worlds())
    opened = await (await setup.client.post("/v1/pair")).json()
    waiting = await setup.client.post("/v1/pair/poll", json={"poll": opened["poll"]})
    assert waiting.status == 202 and "display" not in waiting.cookies
    setup.store.approve(opened["code"], name="tv", mode="full", sentinels=["s0", "s1"])
    done = await setup.client.post("/v1/pair/poll", json={"poll": opened["poll"]})
    morsel = done.cookies["display"]
    assert morsel["httponly"] and morsel["secure"] and morsel["samesite"] == "Strict" and int(morsel["max-age"]) == 400 * 86400
    assert (await setup.client.post("/v1/pair/poll", json={"poll": opened["poll"]})).status == 410
    assert (await setup.client.get("/v1/state", headers=cookie(morsel.value))).status == 200
    assert (await setup.client.post("/v1/pair/poll", data="[1")).status == 400
    assert (await setup.client.post("/v1/pair", headers={"Sec-Fetch-Site": "cross-site"})).status == 403


async def test_no_key_no_state_and_revoking(setup):
    await setup.start(*demo_worlds())
    await setup.read()
    for headers in ({}, cookie("dev_00000000_nothing"), {"X-API-Key": "test~key~0000000"}):
        assert (await setup.client.get("/v1/state", headers=headers)).status == 401
    key, display = setup.pair()
    first = await setup.client.get("/v1/state", headers=cookie(key))
    assert first.status == 200 and first.headers["Content-Security-Policy"].startswith("default-src 'self'")
    again = await setup.client.get("/v1/state", headers={**cookie(key), "If-None-Match": first.headers["ETag"]})
    assert again.status == 304
    setup.store.revoke(display["id"])
    assert (await setup.client.get("/v1/state", headers=cookie(key))).status == 401


async def test_state_is_only_of_the_chosen_sentinels(setup):
    await setup.start(*demo_worlds())
    await setup.read()
    key, _ = setup.pair(sentinels=["s0"])
    body = await (await setup.client.get("/v1/state", headers=cookie(key))).text()
    assert "Domov" in body and "Práce" not in body and "build-03" not in body


async def test_two_addresses_are_marked(setup):
    await setup.start(*demo_worlds())
    key, display = setup.pair()
    for address in ("198.51.100.1", "198.51.100.2"):
        await setup.client.get("/v1/state", headers={**cookie(key), "X-Forwarded-For": address})
    row = setup.store.displays()[0]
    assert row["address"] == "198.51.100.2" and row["two_at"]


async def test_page_error_once_a_minute(setup, caplog):
    await setup.start(*demo_worlds())
    key, _ = setup.pair()
    caplog.set_level(logging.WARNING)
    for _ in range(3):
        assert (await setup.client.post("/v1/error", data="x is undefined\nFAKE line", headers=cookie(key))).status == 204
    assert caplog.text.count("error in the page") == 1 and "undefined?FAKE" in caplog.text
    assert (await setup.client.post("/v1/error", data="x")).status == 401


async def test_static_files_only_the_listed_ones(setup):
    await setup.start(*demo_worlds())
    assert (await setup.client.get("/")).status == 200
    assert (await setup.client.get("/static/app.js")).status == 200
    for path in ("/static/index.html", "/static/../store.py", "/static/%2e%2e/store.py"):
        assert (await setup.client.get(path)).status == 404
