import time

from demo.fake_sentinel import World, demo_worlds

DISPLAY = {"mode": "full", "lang": "cs", "layout": "auto", "night": "off", "sound": 0, "weak": 0, "sentinels": "s0,s1"}


async def built(setup, *worlds, **options):
    if not hasattr(setup, "builder"):
        await setup.start(*worlds)
    for reader in setup.readers:
        reader.due.clear()
    now = time.time()
    await setup.read(now)
    return setup.builder.build({**DISPLAY, **options}, now)


def quiet(**options):
    return World(["a", "b"], states=options.pop("states", {}), alert=False, duty=False, **options)


async def test_all_is_well_only_when_everything_holds(setup):
    one, two = quiet(), quiet(states={"b": "mute"})
    state = await built(setup, one, two)
    assert state["headline"]["type"] == "ok" and state["machines"]["total"] == 4 and state["machines"]["online"] == 3
    two.states = {"a": "off"}
    assert (await built(setup))["headline"] == {"type": "offline", "n": 1}
    two.findings = [("high", "t", "a", "disk", 1)]
    assert (await built(setup))["headline"]["type"] == "high"
    two.add("critical", "u", "a", "disk")
    assert (await built(setup))["headline"]["type"] == "critical"


async def test_never_well_before_every_sentinel_answered(setup):
    await setup.start(quiet(), quiet())
    assert setup.builder.build(DISPLAY)["headline"]["type"] == "waiting"
    await setup.readers[0].poll(setup.session)
    assert setup.builder.build(DISPLAY)["headline"]["type"] == "waiting"


async def test_never_well_without_the_machines_of_one_sentinel(setup):
    two = quiet()
    two.agents = lambda: {"nonsense": True}
    state = await built(setup, quiet(), two)
    assert state["headline"]["type"] == "waiting"


async def test_silent_takes_the_place_of_the_number(setup):
    home, work = demo_worlds()
    await built(setup, home, work)
    now = time.time() + 61
    await setup.readers[0].poll(setup.session, now)
    setup.readers[0].last_ok = now
    state = setup.builder.build(DISPLAY, now)
    assert state["headline"] == {"type": "silent", "s": 1, "n": 1}
    assert [f["stale"] is not None for f in state["findings"]].count(True) == 2


async def test_first_reading_is_not_news_and_a_new_one_is(setup):
    home, work = demo_worlds()
    state = await built(setup, home, work)
    assert "alarm" not in state and not any(f["new"] for f in state["findings"])
    work.add("critical", "fresh", "web1", "attack")
    state = await built(setup)
    assert state["alarm"]["n"] == 1 and state["alarm"]["finding"]["title"] == "fresh" and state["findings"][0]["new"]
    # gone and back within 30 minutes: no second band
    number = setup.builder.alarms.number
    fresh = work.findings.pop()
    await built(setup)
    work.findings.append(fresh)
    await built(setup)
    assert setup.builder.alarms.number == number


async def test_an_old_finding_that_moves_into_the_list_is_not_news(setup):
    home, work = demo_worlds()
    await built(setup, home, work)
    work.findings.append(("critical", "old one", "web1", "disk", 600))
    assert "alarm" not in await built(setup)


async def test_online_history_adds_up(setup):
    home, work = demo_worlds()
    state = await built(setup, home, work)
    assert len(state["online24"]) == 24 and state["online24"][0] == len(home.hosts) + len(work.hosts)
    assert state["attacks"]["today"] == 412 and len(state["attacks"]["spark"]) == 24
    assert state["places"][0] == {"code": "NL", "lat": 52, "lon": 5, "n": 96}


async def test_the_controlling_sentinel_does_not_silence_the_others(setup):
    one, two = quiet(), quiet()
    two.findings = [("high", "theirs", "a", "disk", 1)]
    one.findings = [("high", "mine", "a", "disk", 1)]
    two.states = {"b": "off"}
    # what app._effective gives: the first Sentinel switched the panels and the sound off, the display itself has sound
    muted = {"controller": "s0", "own_sound": True, "hide": ["findings", "machines", "duty"]}
    state = await built(setup, one, two, **muted)
    assert state["hide"] == ["duty"]
    assert [f["title"] for f in state["findings"]] == ["theirs"]
    assert state["machines"]["total"] == 2 and {m["s"] for m in state["machines"]["list"]} == {1}
    assert state["counts"]["high"] == 2 and "alarm" not in state
    one.add("critical", "my new", "a", "disk")
    state = await built(setup, **muted)
    assert "sound" not in state["alarm"]                     # its own alarm stays quiet
    two.add("critical", "their new", "a", "disk")
    state = await built(setup, **muted)
    assert state["alarm"]["sound"] is True
    assert "sound" not in (await built(setup, **{**muted, "own_sound": False}))["alarm"]
    # nothing to show of the others: the panels stay switched off
    two.findings, two.states = [], {}
    assert (await built(setup, **muted))["hide"] == ["findings", "machines", "duty"]
