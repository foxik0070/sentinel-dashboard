"""Editing a display, a forgotten Sentinel, an answer in pieces and the code from the console."""
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from sentinel_dashboard import __main__ as program
from sentinel_dashboard import claim, config
from sentinel_dashboard.store import CONSOLE, Store, StoreError


def _store(tmp_path):
    return Store(str(tmp_path / "dashboard.db"))


def _paired(store, sentinels, mode="public"):
    code, poll = store.open_code("192.0.2.1")
    display = store.approve(code, name="tv", mode=mode, sentinels=sentinels)
    store.poll(poll)
    return display


def test_edit_keeps_what_is_not_given(tmp_path):
    store = _store(tmp_path)
    display = _paired(store, ["linked-1"])
    assert store.edit(display, name="hall", night="off", sound=True, sentinels=["linked-1", "linked-2"])
    d = store.displays()[0]
    assert (d["name"], d["night"], d["sound"], d["sentinels"], d["lang"], d["mode"]) == \
        ("hall", "off", 1, "linked-1,linked-2", "cs", "public")
    assert not store.edit("nothing", name="x")
    for wrong in ({}, {"night": "25-1"}, {"lang": "de"}, {"sentinels": []}, {"mode": "full"}):
        with pytest.raises(StoreError):
            store.edit(display, **wrong)


def test_edit_from_the_command_line(tmp_path, capsys):
    store = _store(tmp_path)
    store.link("linked-1", "Home", "https://sentinel.example.org", "", "k~y" * 4, "")
    display = _paired(store, ["linked-1"])
    (tmp_path / "d.conf").write_text(f"[dashboard]\ndata_dir = {tmp_path}\n")
    run = ["--config", str(tmp_path / "d.conf"), "edit", display]
    assert program.main([*run, "--lang", "en", "--no-weak"]) == 0
    assert store.displays()[0]["lang"] == "en"
    assert program.main([*run, "--sentinels", "linked-9"]) == 1


def test_a_forgotten_sentinel_leaves_the_displays_and_keeps_its_id(tmp_path):
    store = _store(tmp_path)
    store.link("linked-1", "Home", "https://sentinel.example.org", "", "k~y" * 4, "")
    _paired(store, ["linked-1", "linked-2"])
    assert store.forget("linked-1") and not store.forget("linked-1")
    assert store.displays()[0]["sentinels"] == "linked-2"
    assert {"linked-1", "linked-2"} <= store.used_ids()


async def test_an_answer_in_pieces_is_read_whole():
    body = json.dumps({"findings": ["x" * 1000] * 500}).encode()

    async def display(request):
        response = web.StreamResponse()
        await response.prepare(request)
        for i in range(0, len(body), 10000):
            await response.write(body[i:i + 10000])
        return response
    app = web.Application()
    app.router.add_get("/api/display", display)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        assert await claim.check(f"http://127.0.0.1:{server.port}", "k~y" * 4, "") == ""
    finally:
        await server.close()


async def test_the_first_sentinel_only_with_the_console_code(setup):
    await setup.start()
    setup.app[__import__("sentinel_dashboard.app").app.CFG].claim_from_console = True
    offer = await (await setup.client.post("/v1/pair", headers={"Host": "dashboard.example.org"})).json()
    assert offer["claim"] and offer["console"] and not offer["qr"]
    body = {"url": "https://sentinel.example.org", "key": "k~y" * 4, "code": offer["code"]}
    assert (await setup.client.post("/v1/claim", json=body)).status == 403
    assert setup.store.claimable(code=setup.store.console_code())["address"] == CONSOLE
    assert len([c for c in setup.store.open_codes() if c[2] == CONSOLE]) == 1
    setup.store.console_code()
    assert len([c for c in setup.store.open_codes() if c[2] == CONSOLE]) == 1


def test_the_setting(tmp_path):
    (tmp_path / "d.conf").write_text("[dashboard]\nclaim_from_console = yes\n")
    assert config.load(tmp_path / "d.conf").claim_from_console
