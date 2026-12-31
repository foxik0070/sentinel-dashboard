"""Settings made in Sentinel: what of them a display takes, whose count, and that public only gets stricter."""
import json

from demo.fake_sentinel import demo_worlds
from sentinel_dashboard import VERSION
from sentinel_dashboard.reader import parse_settings
from sentinel_dashboard.state import apply
from sentinel_dashboard.store import Store
from tests.conftest import cookie


async def state_of(setup, key):
    for reader in setup.readers:
        reader.due.clear()
    await setup.read()
    return json.loads(await (await setup.client.get("/v1/state", headers=cookie(key))).text())


def test_only_known_well_formed_settings_are_taken():
    assert parse_settings(None) is None and parse_settings([]) is None
    assert parse_settings({"lang": "de", "size": "huge", "globe": "no", "night": "1-1", "mode": "full", "hide": "all"}) == {}
    assert parse_settings({"lang": "en", "night": "23-7", "hide": ["duty", "x"], "public": True, "sound": False}) == {
        "lang": "en", "night": "23-7", "hide": ["duty"], "public": True, "sound": False}
    assert parse_settings({"public": "false"}) == {"public": True}          # in doubt the names are hidden


def test_public_only_gets_stricter():
    assert apply({"mode": "public"}, {"public": False})["mode"] == "public"
    assert apply({"mode": "full"}, {"public": True})["mode"] == "public"


async def test_a_change_shows_with_the_next_question_and_stays_over_a_restart(setup):
    home, work = demo_worlds()
    await setup.start(home, work)
    await setup.read()
    key, row = setup.pair("full", lang="cs", night="off")
    before = await state_of(setup, key)
    assert before["mode"] == "full" and before["lang"] == "cs" and "size" not in before
    assert home.asked["X-Dashboard-Version"] == VERSION and home.asked["X-Display-Controls"] == "1"
    assert work.asked["X-Display-Controls"] == "0"

    home.settings = {"lang": "en", "size": "larger", "globe": False, "hide": ["duty"], "public": True, "night": "22-6"}
    work.settings = {"lang": "cs", "hide": ["clock"]}                       # not the first: it says nothing
    await state_of(setup, key)                                              # the settings arrive
    after = await state_of(setup, key)
    assert (after["mode"], after["lang"], after["size"], after["globe"], after["hide"], after["night"]) == (
        "public", "en", "larger", False, ["duty"], "22-6")
    assert "db-01" not in json.dumps(after) and "home" not in after
    assert setup.store.languages() == {"en"}
    assert (await setup.client.post("/v1/add", headers=cookie(key))).status == 403      # as any public display

    again = Store(str(setup.tmp_path / "dashboard.db"))
    assert again.remote("s0")["public"] is True
    again.close()
    home.settings = None                                                    # an older Sentinel, or not readable
    assert (await state_of(setup, key))["mode"] == "public"
    home.settings = {}                                                      # taken back in the window
    await state_of(setup, key)
    assert (await state_of(setup, key))["mode"] == "full"


async def test_an_older_sentinel_changes_nothing(setup):
    await setup.start(*demo_worlds(old=True))
    await setup.read()
    key, _ = setup.pair("full", night="off")
    out = await state_of(setup, key)
    assert out["mode"] == "full" and not {"size", "globe", "pulses", "hide"} & set(out)


def test_forgetting_a_sentinel_forgets_its_settings(tmp_path):
    store = Store(str(tmp_path / "d.db"))
    store.link("linked-1", "a", "https://192.0.2.1", "", "key~0000000", "")
    store.keep_remote("linked-1", {"public": True})
    store.forget("linked-1")
    assert store.remote("linked-1") == {}
    store.close()
